# K3 · Serveur d'inférence : un modèle dans un pod

Faire tourner un modèle dans Kubernetes avec le bon fichier (vérifié), un état observable et un déploiement reproductible.
Le pod démarre en trois temps :

1. un conteneur d'init télécharge le modèle à une révision fixe et vérifie son sha256 ; un mauvais fichier bloque le pod ;
2. llama.cpp charge le modèle, la sonde de démarrage patiente jusqu'à 5 minutes ;
3. `/health` répond 200, le pod entre dans le Service.

| Choix | Pourquoi |
|-------|----------|
| image épinglée par empreinte (`@sha256:…`, tag lisible `server-v1.1.0`) | on exécute ce qu'on a vérifié |
| modèle à un commit précis, sha256 complet | chaîne d'approvisionnement |
| utilisateur 10001, seccomp, sans capacités, racine en lecture seule | exigé par `restricted` ; l'image tourne en root par défaut |
| `nodeSelector` sur le pool `inference` | les modèles restent sur leurs nœuds |
| sondes de démarrage, de préparation, de vivacité | la vivacité est tolérante : un serveur qui calcule n'est pas mort |
| `--metrics` | pour Prometheus (K5) |
| `--no-webui` | une surface d'attaque en moins |
| `--reasoning off` et `--reasoning-budget 0` | pas de réflexion Qwen3 : réponses courtes, mesures comparables ; le budget à 0 seul ne suffisait pas |

Réglages qui comptent :

- `--ctx-size 8192` et `--parallel 2` : deux slots de 4 096 tokens, deux requêtes avancent en même temps (batching continu).
- Mémoire : modèle 4B (2,5 Go) + cache KV (≈ 1,2 Go pour 8 192 tokens, estimé d'après l'architecture de Qwen3-4B : 36 couches,
  8 têtes KV, dimension 128) + marge, d'où `requests: 5Gi`. Un nœud `a4-ram16` offre 12,5 Gio allouables.
- `--threads 3` et `requests.cpu: 3` : le 4ᵉ cœur reste au système. Pas de limite CPU, le throttling ruinerait la latence.

## Déployer

Depuis la racine du dépôt :

```bash
bash scripts/k3.sh deployer 4b      # Qwen3-4B en 4 bits (2,5 Go)
bash scripts/k3.sh suivre           # démarrage et chronologie
bash scripts/k3.sh tester           # deux questions : TTFT, tokens/s, puis les métriques
```

Pas de coût en plus : le pod tourne sur un nœud déjà payé.

## 4B en 4 bits (2,50 Go) contre 1,7B en 8 bits (1,83 Go)

Sur CPU, la génération est limitée par les octets lus à chaque token : le 1,7B devrait être plus rapide, le 4B plus pertinent.

```bash
bash scripts/k3.sh retirer && bash scripts/k3.sh deployer 1.7b   # un seul modèle à la fois : le nœud n'a pas la place pour deux
bash scripts/k3.sh suivre && bash scripts/k3.sh tester
```

Mesuré le 02/12/2026 (un seul flux, 3 cœurs, un nœud `a4-ram16`) :

| Mesure | 4B Q4 (2,50 Go) | 1,7B Q8 (1,83 Go) |
|--------|----------------:|------------------:|
| Téléchargement + sha256 | 33 s | 23 s |
| Chargement (jusqu'à `/health`) | 15 s | 11 s |
| Pod planifié à prêt | 70 s (dont 19 s pour tirer l'image) | 35 s |
| Premier token (TTFT) | 0,65 à 0,79 s | 0,35 à 0,49 s |
| Génération | 14,7 à 15,7 tokens/s | 19,8 à 21,2 tokens/s |
| Prefill | 34 tokens/s | 72 tokens/s |
| Vitesse × taille | 14,7 × 2,50 = 36,8 Go/s | 19,9 × 1,83 = 36,4 Go/s |
| Qualité (2 questions, lecture rapide) | plus juste sur le fond, accents manquants dans la 1ʳᵉ réponse (« grapheique ») | français propre, plusieurs approximations (« mise en page de graphiques », « Kubeadm… sur un système d'ordinateur ») |

Le produit vitesse × taille est le même pour les deux (≈ 36,5 Go/s) : à chaque token le CPU relit tout le modèle, la vitesse
suit donc l'inverse de la taille. Le petit va 1,35 fois plus vite, le rapport des tailles est 1,37. C'est la loi bande passante
mémoire ÷ taille du modèle qu'on applique aux GPU, ici environ 36 Go/s effectifs pour 3 cœurs.

Deux questions ne sont pas une évaluation de qualité.

## Vérifier

| # | Attendu | Commande |
|---|---------|----------|
| 1 | téléchargement vérifié | `kubectl -n llm logs <pod> -c telecharger-modele` finit par `model.gguf: OK` |
| 2 | pod `Ready` | `bash scripts/k3.sh suivre` |
| 3 | réponse en streaming | `bash scripts/k3.sh tester` |
| 4 | Pod Security accepte le pod | aucun avertissement à l'`apply` |
| 5 | un mauvais sha256 est refusé | changer un caractère de l'empreinte dans `scripts/k3.sh` et redéployer : l'init échoue (`FAILED`), le serveur ne démarre pas |

## Dépannage

| Symptôme | Cause probable | Que faire |
|----------|---------------|-----------|
| pod `Pending` | pas assez de CPU sur le nœud (un autre modèle tourne) | `bash scripts/k3.sh retirer` |
| `Init:Error` | téléchargement impossible ou empreinte différente | `kubectl -n llm logs <pod> -c telecharger-modele` |
| `CrashLoopBackOff` | OOM ou option inconnue | `kubectl -n llm logs <pod> --previous` |
| `READY 0/1` longtemps | le modèle charge encore | la sonde de démarrage attend jusqu'à 5 min |
| `Forbidden … violates PodSecurity` | réglage de sécurité manquant | le message dit lequel |

## Sécurité

- Service `ClusterIP`, rien d'exposé. Seul LiteLLM (K4) y accède, NetworkPolicy à l'appui.
- Pas de clé API sur le serveur : clé et quotas sont portés par LiteLLM.
- Le téléchargement depuis Hugging Face est le risque ; l'empreinte vérifiée le neutralise.

## État des vérifications

Vérifié le 02/12 : options présentes dans cette version de l'image, dry-run serveur, commits et sha256 relevés sur Hugging
Face ; en réel, l'utilisateur 10001 lit `/app`, démarrage racine en lecture seule, pod accepté sans avertissement,
`model.gguf: OK`, 0 redémarrage.

Pas vérifié : le refus d'un mauvais sha256 (preuve 5), plusieurs requêtes simultanées (K6), une vraie mesure de qualité.
