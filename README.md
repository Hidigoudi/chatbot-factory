# chatbot-factory

Un petit service de chat LLM monté comme on le ferait en production, sur un Kubernetes géré chez Infomaniak, sans GPU.
Deux modèles Qwen3 quantifiés tournent sur CPU, derrière une passerelle d'API avec quotas, un routeur de modèles, un chat
public sans compte et une page de statut publique en lecture seule.

J'ai écrit l'article qui raconte tout, choix, mesures et erreurs comprises :
<https://83-228-234-70.sslip.io/article/> (en anglais : `/article/en/`). Le lab tourne jusqu'au 31 décembre 2026, puis
je détruis tout.

*In English: a small, production-style LLM chat service on managed Kubernetes, CPU only. The write-up is linked above.*

## Ce qu'il y a dedans

```
platform/
  00-cluster/       le cluster et ses deux groupes de machines (OpenTofu, état chiffré)
  02-entree/        Envoy Gateway, cert-manager, le certificat
  03-modele/        llama.cpp, et le téléchargement vérifié des modèles
  04-api/           LiteLLM, Open WebUI, PostgreSQL, Redis, le service invité, les règles réseau, les routes
  05-site/          le nginx qui sert l'article
  06-supervision/   Prometheus, les sondes, Grafana
  quotas.yaml       un quota par espace de noms
scripts/            un script par étape, et les tests qui vont avec
article/            le texte (fr.html, en.html) et le générateur de la page (build.py)
docs/               trois notes : sécurité, exposition publique, budget
```

## Le faire tourner

Il faut un projet Public Cloud Infomaniak avec Kubernetes, OpenTofu 1.11, `kubectl`, `helm`, Python 3 (et Pillow pour
les images de l'article). Copiez `platform/00-cluster/terraform.tfvars.example` et `encryption.env.example`, remplissez-les ;
le jeton d'API est demandé en saisie, il n'est jamais écrit dans un fichier du dépôt.

```bash
bash scripts/k0.sh                                   # le cluster
bash scripts/k2.sh controleurs && bash scripts/k2.sh passerelle prod
bash scripts/k3.sh deployer 4b && bash scripts/k3.sh deployer 0.6b
kubectl apply -f platform/quotas.yaml
bash scripts/k4.sh deployer && bash scripts/k4.sh public
bash scripts/site.sh deployer && bash scripts/k5.sh deployer
```

Et pour vérifier que ça tient :

```bash
bash scripts/k4.sh tester        # de bout en bout, comme un visiteur
bash scripts/k4.sh reseau        # les règles réseau, une par une
bash scripts/k5.sh tester        # la supervision : lecture seule, aucune donnée personnelle
K4_PUBLIC=https://<votre-hôte> python3 -I scripts/k10-charge.py   # test de charge
```

Les scripts et leurs messages sont en français. Ils s'arrêtent au premier problème plutôt que de continuer à l'aveugle.

## Ce que ça coûte

Environ 0,12 € de l'heure tel que décrit ici : deux machines pour la plateforme, deux pour les modèles (une copie du
modèle principal sur chacune), un load balancer. 0,09 € avec une seule copie (`K3_REPLICAS=1 bash scripts/k3.sh deployer 4b`).
Prix catalogue hors taxes de décembre 2026 : vérifiez la grille de l'hébergeur. `bash scripts/k0.sh pause` coupe les machines, `bash scripts/k0.sh zero` détruit tout et
vérifie qu'il ne reste rien.

## Ce que ça ne fait pas

Les modèles sont petits et lents. La base n'a pas de volume persistant ni de sauvegarde. Il n'y a ni CDN ni protection
contre une attaque par saturation, ni limite par adresse IP (le load balancer cache celle des visiteurs). Le détail, et ce que
j'ajouterais en entreprise, est dans l'article.

## Sécurité

Aucun secret n'est dans ce dépôt : les clés et mots de passe sont générés au déploiement et restent dans le cluster.
Le `.gitignore` exclut le jeton, les paramètres réels, l'état OpenTofu et sa clé de chiffrement. Si vous trouvez un
problème, ouvrez une issue sans détail exploitable.

## Licence

MIT, voir [LICENSE](LICENSE).
