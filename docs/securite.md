# Sécurité d'un service d'inférence : modèle de menaces

Écrit au départ pour une version GPU avec vLLM, avant que le lab passe sur CPU (30/11 : pas de GPU pendant l'usage des
crédits gratuits). Le moteur est aujourd'hui llama.cpp ; le raisonnement ne change pas. Les contrôles réellement en place et
leurs preuves sont dans [exposition-publique.md](exposition-publique.md).

Règle : chaque contrôle a un test qui le prouve. Un contrôle qu'on n'a pas essayé de contourner reste une hypothèse.

## 1. Ce qu'on protège, contre qui

| Actif | Menace | Conséquence |
|-------|--------|-------------|
| Capacité de calcul (la ressource chère) | appels non authentifiés, boucles, requêtes géantes, générations sans fin | déni de service, crédits brûlés (OWASP LLM10 *Unbounded Consumption*) |
| Clés API et secrets (clé maître de la passerelle, jeton HF, `clouds.yaml`, kubeconfig) | fuite dans git, les journaux, le state OpenTofu | usurpation, accès à l'infra |
| Données des utilisateurs (prompts, historique) | journalisation excessive, accès non autorisé | fuite de données personnelles |
| Intégrité du modèle et des images | image ou poids altérés, dépendance compromise | exécution de code, réponses falsifiées (LLM03 *Supply Chain*) |
| Cluster | API Kubernetes exposée, pod compromis qui rebondit | prise de contrôle |
| Comportement du modèle | injection de prompt, fuite du prompt système | contenu indésirable, règles contournées (LLM01, LLM07) |

Référence : OWASP Top 10 for LLM Applications (édition 2025). Ce document couvre l'infrastructure et la mise à disposition ;
la sécurité du contenu n'est qu'esquissée au §6.

## 2. Faits qui ont orienté le design

- `--api-key` de vLLM ne protège que certains préfixes (`/v1`…) : `/metrics`, `/health`, `/tokenize` et d'autres restent
  ouverts. La doc vLLM conseille elle-même un reverse proxy qui n'autorise que les chemins voulus
  ([vLLM Security](https://docs.vllm.ai/en/v0.14.0/usage/security/)). La liste dépend de la version. Même logique ici : seule
  la passerelle est exposée, avec des routes explicites.
- `VLLM_SERVER_DEV_MODE=1` ouvre des routes d'administration non protégées : à ne pas activer.
- ingress-nginx est retiré (annoncé le 11/11/2025, dernières versions le 19/03/2026, dépôt archivé), donc plus de correctifs
  de sécurité. Entrée par la Gateway API à la place ; retenu : Envoy Gateway (K2).
  Source : [HeroDevs](https://www.herodevs.com/blog-posts/ingress-nginx-end-of-life-2026-migration-and-support).
- Infomaniak facture une instance GPU arrêtée (GPU, disque, IPv4) : détruire, pas arrêter
  ([FAQ](https://www.infomaniak.com/en/support/faq/admin2/public-cloud)).
- Le certificat de l'API Kubernetes est renouvelé chaque année : le kubeconfig peut devoir être retéléchargé (même FAQ).
- L'API Kubernetes est joignable depuis Internet ; le module K0 sait la filtrer par IP (`ip_filters`, étape D de son guide).
  Le kubeconfig reste un identifiant à très haut privilège, à traiter comme un mot de passe root. Le CNI est Cilium et applique bien les
  NetworkPolicy (testé, §3.3).

## 3. Contrôles par couche

### 3.1 Périmètre

| Contrôle | Preuve |
|----------|--------|
| Un seul point d'entrée public, la passerelle HTTPS ; moteur, base et Prometheus en `ClusterIP` | depuis Internet, rien d'autre ne répond |
| Rien d'ouvert hors 443 (et 80 pour le défi ACME et la redirection) | scan des ports de l'IP publique |
| Pas de SSH exposé sur les nœuds | idem |

### 3.2 Identité et accès

| Contrôle | Preuve |
|----------|--------|
| Une clé virtuelle par client (LiteLLM), jamais la clé maître distribuée | sans clé : 401 ; clé révoquée : 401 |
| La passerelle n'expose que les chemins d'API voulus | `/metrics`, `/key/generate`… via le nom public : 404 |
| Chat : inscription ouverte désactivée par défaut, compte admin explicite | tentative d'inscription refusée |
| `automountServiceAccountToken: false` sur les pods qui n'appellent pas l'API Kubernetes | `kubectl auth can-i` depuis le ServiceAccount du pod |
| Identifiants cloud : un jeton d'API Infomaniak saisi à chaque session (saisie invisible), que les scripts ne stockent pas | |

### 3.3 Isolation dans le cluster

| Contrôle | Preuve |
|----------|--------|
| NetworkPolicy « tout refusé » par défaut, puis un flux autorisé par règle | `bash scripts/k4.sh reseau` : un pod jetable d'un autre namespace n'atteint pas le modèle. À exécuter pour de vrai : une NetworkPolicy que le CNI n'applique pas ne fait rien, sans erreur |
| Pod Security « restricted » sur les namespaces applicatifs : non-root, `capabilities: drop ALL`, `seccompProfile: RuntimeDefault`, racine en lecture seule (`emptyDir` pour `/tmp` et le cache modèle) | un pod sans ces réglages est refusé |
| Avec GPU : device plugin / GPU Operator dans leur propre namespace exempté (ils exigent des privilèges), l'application reste « restricted » | `kubectl get ns --show-labels` |

### 3.4 Abus, le risque propre à l'inférence

Une requête peut coûter des secondes, voire des minutes, de calcul.

| Contrôle | Où | Preuve |
|----------|----|--------|
| Débit par clé : requêtes/min et jetons/min | LiteLLM | rafale : 429 avec `Retry-After` |
| Budget par clé | LiteLLM | pas configuré : ici rien ne se facture à la requête |
| `max_tokens` plafonné côté application, contexte borné côté moteur | Open WebUI, llama.cpp | `max_tokens=100000` : écrêté |
| Taille maximale du corps de requête | Envoy | corps trop gros : 413 |
| Délais et connexions simultanées | Envoy | client lent coupé |
| Refus rapide plutôt que file infinie au-delà de la capacité | Envoy, LiteLLM, llama.cpp | sous charge, la latence reste bornée et des 429/503 apparaissent |

### 3.5 Chiffrement et secrets

- TLS côté public (cert-manager et Let's Encrypt, HSTS). Le trafic interne reste en clair dans le cluster : assumé pour un
  lab, mTLS en production.
- Un Secret Kubernetes, c'est du base64, pas du chiffrement. Ici les secrets sont générés par les scripts au déploiement
  (`openssl rand`) et poussés directement dans le cluster : ils ne passent pas par git. Avec du GitOps, il faudra SOPS + age
  ou Sealed Secrets.
- Le state OpenTofu contient des secrets : il est chiffré (chiffrement natif d'OpenTofu, `encryption.env`) et ignoré par git.
- `clouds.yaml`, kubeconfig, `.env`, `terraform.tfvars` sont dans `.gitignore`. Un scan (gitleaks) en pré-commit serait la
  vraie garantie.
- Clé maître de la passerelle et jeton Hugging Face doivent pouvoir tourner sans tout redéployer.

### 3.6 Chaîne d'approvisionnement

| Risque | Contrôle |
|--------|----------|
| Une image `:latest` qui change sous vos pieds | épingler la version et l'empreinte (`@sha256:`) |
| Poids de modèle altérés ou piégés | commit Hugging Face précis et sha256 vérifié avant démarrage ; pas de pickle ; pas de `--trust-remote-code` |
| Charts Helm et dépendances | versions épinglées, relire `helm template` avant `install` |
| Vulnérabilités connues dans les images | scan (Trivy) au déploiement : pas encore fait |

## 4. Données personnelles

- Journaux : métadonnées seulement (clé, modèle, nombre de jetons, latence, statut), pas le contenu des prompts ni des
  réponses. Si on les journalise pour déboguer : rétention courte, accès restreint, utilisateurs informés.
- L'historique de chat est une donnée personnelle. Sur la démo publique, les conversations sont temporaires, imposé côté
  serveur.
- Hébergement : calcul et données restent chez Infomaniak (Suisse). Les poids sont téléchargés depuis Hugging Face, flux
  entrant ; aucun prompt ne sort de l'infra. Argument réel face à une API tierce, mais ça ne remplace pas une analyse de
  conformité.
- Transparence : un chatbot doit dire qu'on parle à une IA. Les obligations précises (RGPD, nLPD suisse, règlement européen
  sur l'IA) dépendent de l'usage et du calendrier : à vérifier avec une source juridique, je ne les tranche pas ici. Pour une
  démo publique : mention claire, et ne pas inviter à saisir de vraies données personnelles.

## 5. Détection et réponse

- Journaux d'accès à la passerelle : identifiant de clé (jamais la clé), route, statut, durée, jetons. Conservation courte.
- Alertes utiles : pic de 401 (scan, force brute), pic de 429 (abus ou client cassé), dépense anormale d'une clé, moteur
  saturé en dehors des tests. Les règles existent (K5), leur acheminement pas encore.
- Compromission d'une clé : la révoquer, regarder ce qu'elle a consommé, tourner la clé maître si besoin, relire les journaux.

## 6. Sécurité du contenu

- Le prompt système n'est pas une frontière de sécurité : il se contourne et s'extrait (LLM01, LLM07). Aucun secret dedans,
  aucune décision d'accès.
- Pas d'outils privilégiés branchés au modèle (LLM06 *Excessive Agency*). Si on en branche : sans effet de bord.
- La sortie du modèle est une entrée non fiable pour tout ce qui est en aval (LLM05) : l'interface doit l'échapper.
- En production : modèle de garde-fou (classification d'entrée et de sortie), évaluation adversariale régulière. Hors
  périmètre ici (K8), et je préfère le dire que le simuler.

## 7. Tests à rejouer

- `bash scripts/k4.sh tester` : 401, 404, 413, 429, CORS, plafonds, administrateur unique.
- `bash scripts/k4.sh reseau` : NetworkPolicy depuis un pod jetable.
- `bash scripts/k5.sh tester` : supervision en lecture seule, rien de personnel interrogeable.
