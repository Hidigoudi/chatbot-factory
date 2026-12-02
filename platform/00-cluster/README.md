# K0 · Le cluster et ses nœuds, en code

Un cluster Kubernetes managé Infomaniak et deux pools de nœuds CPU, créés avec OpenTofu.

| Choix | Pourquoi |
|-------|----------|
| Tout en OpenTofu | reproductible, relu au `plan`, détruit en une commande |
| Deux pools, `system` et `inference` | la plateforme et les modèles ne se gênent pas et changent de taille séparément |
| Étiquette `custom.kaas.infomaniak.cloud/workload=…` | les pods choisissent leur pool par `nodeSelector` ; l'API refuse une clé sans préfixe |
| Garde-fou de quota | un plan qui dépasserait 20 vCPU / 64 Go / 10 nœuds échoue avant d'agir |
| API Kubernetes filtrée par IP | seul le poste d'administration pilote le cluster (étape D) |
| State chiffré | il contient le kubeconfig, donc l'accès administrateur au cluster |
| Kubeconfig dans `~/.kube`, droits 600 | hors du dépôt, jamais affiché |

## Mise en place

### 0. Un projet Public Cloud dédié

Un projet par environnement : ressources, coûts et accès isolés, et un nettoyage d'un coup à la fin. Les limites (niveau 1 :
20 vCPU, 64 Go, 10 instances) valent pour toute l'organisation, un second projet ne donne pas plus de quota.

Manager → Public Cloud → organisation → New project (par exemple `tuto-inference`), puis relever sur la page du projet
« ID Public Cloud » et « ID Project ».

### A. Une seule fois

1. Jeton d'API : Manager → profil → gestion des jetons (`https://manager.infomaniak.com/v3/ng/profile/user/token/list`) →
   Create a token, produit Public Cloud (ou Kubernetes s'il est proposé, la portée exacte n'est pas documentée), 45 jours.
   Il n'est affiché qu'une fois.
2. Le passer au terminal sans qu'il reste dans l'historique :
   ```bash
   read -rsp "Jeton Infomaniak : " INFOMANIAK_TOKEN; echo; export INFOMANIAK_TOKEN
   ```
3. Variables et chiffrement du state :
   ```bash
   cd platform/00-cluster
   cp terraform.tfvars.example terraform.tfvars   # y mettre les deux ID du projet
   cp encryption.env.example encryption.env       # changer la phrase de passe (16 caractères minimum)
   source encryption.env
   ```

### B. Déployer

```bash
bash scripts/k0.sh      # depuis la racine : init, contrôles en lecture seule, plan, puis apply (taper yes)
```

À la main, depuis `platform/00-cluster` : `tofu init`, `tofu validate`, `tofu plan` (1 cluster, 2 pools, 1 kubeconfig),
`bash ../../scripts/verifier-avant-apply.sh` (jeton, projet, offre, version, state), puis `tofu apply`.

Le contrôle vérifie aussi qu'un state laissé par un essai précédent est vide et lisible avec la phrase chargée. Ne pas
régénérer `encryption.env` tant qu'un `terraform.tfstate` existe : il deviendrait illisible.

### C. Vérifier (3 à 15 minutes)

```bash
export KUBECONFIG=~/.kube/tuto-inference.yaml
kubectl get nodes -o wide        # 3 nœuds Ready : 2 system, 1 inference
kubectl get nodes -L custom.kaas.infomaniak.cloud/workload
kubectl get pods -A              # Cilium, CoreDNS, stockage : Running
bash scripts/k0.sh identite      # le kubeconfig est bien celui du cluster créé par ce code
```

### D. Fermer l'API Kubernetes (deuxième apply)

```bash
curl -4 -s https://ifconfig.me                       # IPv4 du poste
# IPv4 de SORTIE du cluster : un pod jetable dans un namespace sans NetworkPolicy, qui affiche son adresse publique
kubectl create ns verif-ip && kubectl -n verif-ip run sortie --image=curlimages/curl --restart=Never --command -- curl -4 -s https://api.ipify.org
kubectl -n verif-ip logs sortie; kubectl delete ns verif-ip
echo 'api_allowed_cidrs = ["IP.DU.POSTE/32", "IP.DE.SORTIE.DU.CLUSTER/32"]' >> terraform.tfvars
tofu plan                                            # attendu : « updated in-place » sur le cluster, rien de remplacé
tofu apply
kubectl get nodes                                    # les nœuds doivent rester Ready (surveiller quelques minutes)
```

Les deux adresses sont nécessaires. Ici, les composants du cluster (kubelet, Cilium, contrôleurs) joignent l'API par la même
adresse PUBLIQUE que le poste (vérifié : le service `kubernetes` du namespace `default` pointe dessus) : sans l'adresse de
sortie du cluster dans la liste, ils seraient coupés de leur propre plan de contrôle. Posé le 02/12 avec les deux adresses :
nœuds restés Ready, aucune erreur des contrôleurs, accès refusé depuis une autre adresse.
Seulement une fois les nœuds prêts. S'ils passent `NotReady`, retirer la ligne et refaire `tofu apply`. Si l'adresse du poste change (box), l'accès est perdu jusqu'à la
mise à jour de la liste.

## Pause et zéro consommation

Depuis `platform/00-cluster`, `encryption.env` chargé :

| Objectif | Commande | Coût ensuite |
|----------|----------|--------------|
| Plus rien ne consomme | `bash ../../scripts/zero-conso.sh` (détruit, puis vérifie auprès de l'API) | 0 € |
| Supprimer les nœuds, garder le cluster | `tofu apply -var nodes_on=false` | 0 € tant qu'il n'y a ni load balancer ni volume |
| Tout relancer | `tofu apply` | nœuds prêts en quelques minutes |

À partir de K2, un load balancer et des volumes existent : la pause ne suffit plus, il faut le zéro. Vérifier ensuite
« Current costs » dans le Manager (mis à jour avec du retard). Estimations : [../../docs/budget-et-garde-fous.md](../../docs/budget-et-garde-fous.md).

## Plan B : cluster créé à la main

Si le jeton est refusé (401/403) sans portée qui convienne, créer le cluster dans le Manager avec les mêmes réglages :
`tuto-inference`, offre shared, Kubernetes 1.37, pools `system` (`a4-ram8-disk50-perf1`, 2 nœuds fixes) et `inference`
(`a4-ram16-disk50-perf1`, 1 à 2 nœuds). Kubeconfig dans `~/.kube/tuto-inference.yaml` (`chmod 600`). Le Manager ne pose pas
l'étiquette, donc :

```bash
kubectl get nodes -L node.kubernetes.io/instance-type
kubectl label node <nœud-a4-ram8>  custom.kaas.infomaniak.cloud/workload=system
kubectl label node <nœud-a4-ram16> custom.kaas.infomaniak.cloud/workload=inference
```

On perd le garde-fou de quota et la reproductibilité : c'est un repli.

## Dépannage

| Symptôme | Cause probable | Correction |
|----------|----------------|------------|
| `Error when creating KaaS … Invalid project` | projet supprimé ou ID faux | vérifier le projet dans le Manager, corriger `terraform.tfvars` |
| `Missing required argument … "token"` à `validate` | le fournisseur veut le jeton même pour valider | exporter `INFOMANIAK_TOKEN` |
| `401` ou `403` | portée du jeton insuffisante | recréer le jeton avec un autre produit |
| région refusée | `region` | `-var region=dc3-a` |
| zone refusée | `availability_zone` | `az-2` ou `az-3` |
| flavor refusé | nom inconnu | comparer avec les flavors proposés à la création d'un pool dans le Manager |
| `precondition failed … quota` | le garde-fou | réduire `max` |
| pool bloqué plus de 20 minutes | délai de provisionnement | supprimer le pool et le recréer |

## Sécurité

- Le jeton d'API est un secret : saisie invisible, jamais dans un fichier, utilisé seulement par OpenTofu.
- Le kubeconfig donne l'accès administrateur : jamais dans un ticket, une conversation ou un dépôt. En cas de fuite, la
  seule révocation sûre est de supprimer le cluster.
- Le fournisseur Infomaniak n'est pas signé dans le registre OpenTofu (« Signature validation was skipped »).
  `.terraform.lock.hcl` fixe son empreinte : le versionner et relire chaque mise à jour.
- L'API du cluster est publique tant que le filtre IP (étape D) n'est pas posé.

## Non vérifié

Guide écrit avant le premier apply. Le déploiement du 02/12 (3 nœuds) a validé la région, la portée du jeton, les flavors
et l'étiquette préfixée. Pas vérifié : la prise en compte des nœuds dans les quotas du projet, et leur comportement une fois
le filtre IP posé.
