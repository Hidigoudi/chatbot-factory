# Exposition publique : ce qui est garanti, ce qui ne l'est pas

Le lien est partagé publiquement. Question de ce document : que peut-il arriver de pire, et qu'est-ce qui l'empêche ?
Chaque garantie a un mécanisme, une preuve qu'on peut rejouer (une commande) et une limite connue.

Le chatbot est un petit modèle (Qwen3-4B, ≈ 5 bits par paramètre) sur CPU : lent (≈ 14 jetons/s pour une réponse seule, soit
≈ 9 mots/s en français, mesuré le 02/12) et souvent approximatif. C'est un lab, et le bandeau affiché aux visiteurs le dit.

## 1. Budget : impossible de dépasser 300 €

Rien ne se facture à la requête : pas d'API tierce, pas de jetons achetés. Le coût est celui des machines et du load
balancer, donc proportionnel au temps et pas au trafic. Beaucoup de visiteurs, c'est plus de réponses « occupé », pas plus
de dépense.

| Poste | Prix (relevé sur le compte) | Quantité | €/heure |
|---|---|---|---:|
| nœuds `system` (a4-ram8) | 0,0199 €/h | 2 (fixes) | 0,0398 |
| nœuds d'inférence (a4-ram16) | 0,0255 €/h | 2 (le maximum du pool) | 0,0510 |
| load balancer et adresses | ≈ 0,025 €/h | 1 | 0,0250 |
| volumes | ≈ 0,003 €/h | 0 (voir §5) | 0 |
| Total | | | ≈ 0,12 €/h (c'est aussi le plafond) |

Du 02/12 au 31/12 (29 jours, 696 h) : ≈ 80 à 85 € au plus (le load balancer est facturé en CHF, converti ici à peu près), pour 300 € de crédit. Depuis le passage à deux copies du modèle, le
lab tourne en permanence à ce plafond : il ne peut pas coûter plus.

| Garantie | Mécanisme | Preuve | Limite |
|---|---|---|---|
| Nombre de machines borné | pools à taille fixe (`system` 2/2, inférence 1 à 2) ; garde-fou OpenTofu (20 vCPU, 64 Go, 10 nœuds) qui refuse un plan plus grand | `bash scripts/zero-conso.sh --verifier-seulement` ; `kubectl get nodes` | les deux nœuds d'inférence tournent en permanence (une copie du 4B chacun) ; l'autoscaler de l'hébergeur ne peut pas en ajouter un troisième |
| Aucun coût à la requête | modèle auto-hébergé | architecture | |
| Interrupteur d'urgence | `bash scripts/k4.sh fermer` coupe le lien en 2 s ; `bash scripts/k0.sh pause` éteint les nœuds | à tester | le load balancer reste facturé tant que la passerelle existe |
| Arrêt avant facturation | destruction le 31/12 au matin | | manuel : rien ne s'arrête tout seul |

Non garanti :
- Je n'ai pas trouvé de plafond de dépense côté hébergeur (alerte ou coupure automatique). La garantie vient de
  l'architecture, pas du contrat.
- L'API ne donne pas le solde de crédits : il se lit à la main dans « Current costs ».
- Le trafic réseau est annoncé gratuit par la [page des tarifs](https://www.infomaniak.com/en/hosting/public-cloud/prices),
  mais ma lecture de la page était tronquée. À reconfirmer.

## 2. Quotas : trois étages

Le lab a 10 places de calcul : 2 copies du 4B × 4, plus 2 pour le 0,6B. Même principe que chez les fournisseurs d'API :
refuser vite et clairement plutôt que faire la queue.

| Étage | Réglage | Preuve |
|---|---|---|
| 1. Passerelle (Envoy) | plafonds par instance d'Envoy (il y en a 2, donc jusqu'au double) : 30 messages/min, 30 connexions/min, 3 000 requêtes/min ; disjoncteur ; 256 Kio par requête | `bash scripts/k4.sh public` applique `platform/04-api/70-protection-globale.yaml` |
| 2. LiteLLM (clé virtuelle) | clé d'Open WebUI : 240 req/min, 400 000 jetons/min, 10 requêtes simultanées (autant que de places), compteurs partagés entre les 2 instances par Redis | clés déclarées dans `30-litellm.yaml`, réappliquées toutes les 30 s |
| 3. Chat (filtre) et llama.cpp | pour un visiteur : 1 024 jetons par réponse, 2 générations lancées au plus sur 3 s, paramètres hors liste blanche retirés ; 4 096 jetons de contexte par place | `k4.sh tester`, section 11 |

Pas de limite par visiteur : mesuré le 02/12, Envoy voit l'adresse privée du load balancer, pas celle du visiteur. Une
limite par adresse traiterait tous les visiteurs comme un seul, et un abuseur bloquerait tout le monde. La règle est écrite
(`71-protection-par-ip.yaml`) mais pas appliquée tant que l'adresse réelle n'arrive pas (PROXY protocol sur le load
balancer : décision en attente, risque de coupure brève).

Conséquence : quelques visiteurs malveillants (les comptes invités sont gratuits) peuvent occuper les 10 places et rendre le
service « occupé » pour les autres. Ils ne peuvent ni faire dépasser le budget, ni sortir des quotas.

## 3. Sécurité

| Garantie | Mécanisme | Preuve | Limite |
|---|---|---|---|
| Seuls `/` (chat), `/v1` (API avec clé) et `/article/` sont publics | routes explicites ; le reste (admin LiteLLM, `/key/…`, `/metrics`, base) n'est pas routé | essai 2 : `/key/generate`, `/user/new`, `/model/info`, `/ui`, `/metrics` répondent 404 | l'en-tête `server: envoy` / `nginx` donne le logiciel (sans version) |
| HTTPS partout, redirection, HSTS | cert-manager et Let's Encrypt, route de redirection | essai 1 | certificat « staging » tant que `bash scripts/k2.sh passerelle prod` n'a pas été lancé |
| Révocation immédiate d'une clé API | clés virtuelles LiteLLM | essai 7 : clé supprimée, 401 | |
| Isolation réseau | refus par défaut et une règle par flux (Cilium) | `bash scripts/k4.sh reseau` : 20 contrôles (un pod d'un autre namespace n'atteint ni le modèle, ni LiteLLM, ni la base ; LiteLLM et Open WebUI ne sortent pas sur Internet) | le DNS reste ouvert : un code malveillant pourrait en théorie exfiltrer par requêtes DNS |
| Pods durcis | Pod Security « restricted » imposé par le serveur, non-root, racine en lecture seule, capacités retirées, seccomp, pas de jeton d'API Kubernetes monté | le serveur refuse les pods non conformes (K2) | |
| Inscriptions fermées par défaut | `ENABLE_SIGNUP=false` ; `bash scripts/k4.sh public` ne les ouvre qu'après contrôles (vrai certificat, route, adresse, protection) | essai 8 | en mode public, n'importe qui peut créer un compte « utilisateur », jamais administrateur |
| État voulu imposé en continu | un conteneur réconciliateur compare toutes les 30 s la configuration d'Open WebUI à celle du dépôt et corrige l'écart (inscription, automatisations, calendrier, clés d'API utilisateur, partage) | voir le piège ci-dessous | inscription fermée pendant environ une minute après un redémarrage du pod |
| Vie privée | l'administrateur ne peut ni lire ni exporter les conversations des autres ; conversations temporaires | configuration | un visiteur peut saisir des données personnelles malgré l'avertissement |
| Pas de « réflexion » imposée par le client | l'effort est fixé par modèle dans LiteLLM ; ce que le client envoie à ce sujet (`chat_template_kwargs`, budget) est retiré (`additional_drop_params`) | `k4.sh routage`, section 3 : un client qui impose la réflexion n'obtient rien | |
| Chaîne d'approvisionnement | images épinglées par empreinte ; modèles à un commit précis, sha256 vérifié avant démarrage | `kubectl -n llm get pods -o jsonpath='{..image}'` | voir §4 |

Piège du 02/12 : Open WebUI referme lui-même l'inscription quand il crée l'administrateur, donc sur chaque base neuve.
`k4.sh public` affichait « ouvert » alors que les visiteurs recevaient 403 ; seul l'essai de bout en bout l'a montré. D'où
le réconciliateur, et `public` / `prive` vérifient maintenant l'état vu d'Internet.

## 4. LiteLLM a été compromis deux fois en 2026

Sources : [avis officiel](https://docs.litellm.ai/blog/security-incident-oct-21-2026),
[Datadog](https://securitylabs.datadoghq.com/articles/litellm-compromised-pypi-teampcp-supply-chain-campaign/),
[Wiz](https://www.wiz.io/blog/threes-a-crowd-teampcp-trojanizes-litellm-in-continuation-of-campaign).
- 24 mars 2026 : versions 1.82.7 et 1.82.8 sur PyPI.
- 21 octobre 2026 : version 1.107.0, images Docker comprises (`latest`, `main-stable`…), via le pipeline de publication détourné.

Ce que ça change ici :
1. Épingler par empreinte ne suffit pas : une empreinte prise après la compromission est tout aussi mauvaise. Il faut
   vérifier la signature. Depuis novembre, les versions sont signées sans clé (identité GitHub) :
   ```bash
   cosign verify \
     --certificate-identity https://github.com/BerriAI/project-releaser/.github/workflows/release.yml@refs/heads/main \
     --certificate-oidc-issuer https://token.actions.githubusercontent.com \
     ghcr.io/berriai/litellm@sha256:7e26f198655a9c3f5e920a3de3f99cb6a12d8e9ace2fa6259a95909f1f208dcd
   ```
   Vérifié le 02/12/2026 : signature valide, pipeline officiel de BerriAI. Une signature ne protège pas d'un pipeline
   lui-même compromis.
2. La version déployée (1.112.0) avait un jour (publiée le 01/12 à 22 h 24 UTC). L'incident d'octobre a été détecté en
   quelques heures : une règle de maturation (ne pas déployer une version de moins de N jours) l'aurait évité. Je ne l'ai pas
   appliquée ; rétrograder vers une version plus ancienne et signée reste possible.
3. Le confinement limite les dégâts : même compromis, LiteLLM n'a pas de sortie Internet (essai réseau) et ne détient que ses
   propres secrets (clé maître, mot de passe de sa base), aucun identifiant cloud. Reste la sortie par le DNS.

## 5. Ce qui n'est pas garanti

- Pas de volume persistant : PostgreSQL (LiteLLM et Open WebUI) garde ses données en `emptyDir`. Elles survivent aux
  redéploiements des applications, pas à la recréation du pod PostgreSQL. Le lab est conçu pour se réparer seul (les clés
  d'API sont déclarées et réappliquées toutes les 30 s, les sondes de vivacité redémarrent ce qui ne lit plus sa base) ;
  les comptes des visiteurs sont perdus. **Cette réparation n'a pas été testée en production.** Un volume coûterait
  ≈ 0,003 €/h (≈ 2 € jusqu'au 31/12) : pas décidé.
- En deux instances, réparties sur les deux nœuds : Open WebUI, LiteLLM, le service invité, l'article, le 4B. En une seule
  (coupure pendant leur redémarrage) : PostgreSQL, les deux Redis, le 0,6B, les embeddings, Prometheus, Grafana.
- Pas de modération de contenu : un petit modèle peut produire des réponses inappropriées (K8 pas fait).
- Supervision en place (K5), mais les alertes ne sont envoyées nulle part : personne n'est prévenu si le service tombe.
- Le nom public est dérivé de l'adresse du load balancer (sslip.io) : si la passerelle est recréée, il change. Un vrai nom
  de domaine règle ça.
- Réglementation (information, pas un avis juridique) : un chatbot public en Europe doit dire qu'on parle à une IA (article 50
  du règlement européen sur l'IA, dates d'application à vérifier) ; le bandeau le fait. La création de comptes (adresse
  e-mail) relève du RGPD.

## 6. Revue de sécurité indépendante (02/12/2026)

Faite par un regard indépendant, sans connaître mes conclusions : en boîte noire (~150 requêtes, comme un attaquant) puis
sur la configuration. Chaque constat a été revérifié avant correction, et chaque correction est rejouée par
`bash scripts/k4.sh tester` (section 11) ou `bash scripts/k5.sh tester`.

| Gravité | Constat | Correction | Preuve |
|---|---|---|---|
| élevée | CORS : l'API du chat renvoyait l'origine de n'importe quel site avec `allow-credentials: true`. `sslip.io` n'étant pas un suffixe public, tout `*.sslip.io` est « le même site » pour le navigateur : une page piégée pouvait lire la session et les conversations d'un visiteur | `CORS_ALLOW_ORIGIN` = l'adresse exacte du site | origine étrangère : pas d'en-tête `access-control-allow-origin` |
| moyenne | un invité pouvait lister les comptes (dont l'administrateur, son e-mail et l'activité des visiteurs) | refus à la passerelle (`HTTPRouteFilter`) de `/api/v1/users/search` et de la liste | 403 |
| moyenne | redirection ouverte : l'image de profil acceptait une URL externe, servie ensuite en 302 depuis notre domaine | refus de `/api/v1/auths/update/profile` | 403 |
| moyenne | contournement du plafond de messages par `/openai/chat/completions` et `/api/v1/chat/completions` | refus de ces deux chemins | 403 |
| moyenne | transcription audio joignable (calcul lourd sur CPU) | refus de `/api/v1/audio`, permission coupée | 403 |
| moyenne | longueur de réponse non plafonnée (3 000 jetons demandés, 2 272 obtenus ; ni `--n-predict` ni les paramètres par défaut ne plafonnent) | le filtre « garde-fou » d'Open WebUI ramène toute demande de visiteur à 1 024 jetons | section 11 |
| faible | Grafana anonyme exposait ses métriques internes (version comprise), le relais brut vers Prometheus (configuration, cibles, requêtes libres), les liens courts et playlists | ces chemins répondent 404 ; le tableau de bord passe par `/api/ds/query` | `k5.sh tester` |
| faible | pas de CSP sur le chat | CSP minimale (`frame-ancestors`, `base-uri`, `object-src`) : une CSP stricte casse l'interface | en-tête présent |
| faible | image d'initialisation `curl` épinglée par étiquette seulement | épinglée par empreinte | manifestes |
| gêne | l'administrateur se reconnectait trop souvent (le réconciliateur épuisait le quota de connexion : 429) | jeton gardé 7 jours | plus de 429 |

Restent ouverts :
- La création de comptes invités est plafonnée globalement (~40/min) : un script peut épuiser ce plafond, et les nouveaux
  visiteurs verraient « beaucoup de monde ». Parade : la vraie adresse des visiteurs (PROXY protocol) pour plafonner par
  adresse. Touche à `edge`, décision en attente.
- Délai d'inactivité du load balancer (~50 s, défaut d'Octavia) : une requête d'API sans streaming dont la réponse dépasse
  50 s est coupée (le chat diffuse, il n'est pas concerné). Parade : annotations de délai sur le Service d'Envoy. Touche à
  `edge`, décision en attente.
- Les pods de modèles gardent une sortie Internet (443) pour le téléchargement initial ; la sortie DNS est possible partout.
- Pas testés par la revue : XSS via la sortie du modèle, déni de service.

## 7. Seconde passe sur les abus (02/12/2026, avant le partage)

| Gravité | Constat | Correction | Preuve |
|---|---|---|---|
| haute | Sur une base neuve, Open WebUI fait administrateur le premier compte créé : pendant un redéploiement, un compte invité l'est devenu (jamais utilisé, rétrogradé). Le vrai administrateur et le filtre de plafond n'existaient plus | trois verrous : le service invité ne crée rien tant qu'il n'y a pas d'administrateur (`/api/config`, « onboarding ») et ne rend jamais une session autre que « user » ; le réconciliateur rétrograde tout administrateur inattendu ; `k4.sh deployer` suspend le service invité sur base neuve. Plus `k4.sh reinitialiser-chat` pour repartir dans le bon ordre | `k4.sh tester` : « un seul administrateur » |
| haute | LiteLLM se connectait avec le super-utilisateur PostgreSQL : compromis, il lisait la base du chat | un compte sans privilège par application, CONNECT retiré à PUBLIC ; super-utilisateur réservé à l'administration | essai local et redéploiement |
| haute | Écritures publiques sans limite : réglages de plusieurs Mo stockés, `/api/embeddings` ouvert à tous, `/api/message` et `/api/v1/messages` = chat sans plafond | liste blanche : la route générale n'accepte que GET/HEAD ; seules 4 écritures nommées passent (message, fin de réponse, arrêt, fuseau horaire), relevées en pilotant un vrai navigateur ; 256 Kio max (413) | section 11 |
| moyenne | conversations des visiteurs stockées (fuite possible, base qui se remplit) | conversations temporaires imposées côté serveur ; dossiers et notes de réponse coupés | « conversations non enregistrées » |
| moyenne | disjoncteur trop serré (100 requêtes) : un seul navigateur faisait échouer ~20 fichiers de l'interface en 503 | 2 048 ; le modèle est protégé plus loin (30 messages/min, 10 requêtes simultanées par clé) | « charger l'interface : 0 refus » |
| moyenne | Redis recevait son mot de passe en argument de commande | fichier de configuration privé (600) et `REDISCLI_AUTH` | essai local |

Piège à retenir : pendant une partie de cette passe, Envoy rejetait la nouvelle configuration de routes (« duplicate
descriptor in the local rate descriptor », une règle de limitation à quatre méthodes) et gardait l'ancienne sans rien dire,
alors que l'HTTPRoute restait « Accepted / Programmed ». Après chaque changement de la passerelle :
`kubectl -n envoy-gateway-system logs <pod envoy> -c envoy | grep rejected` (lecture seule), et un test qui rejoue l'effet
attendu.

## 8. Troisième passe (02/12/2026, en production)

Le lien était public : chaque changement est appliqué seul, sans coupure, puis vérifié en ligne (et dans un vrai navigateur
pour les routes). Sonde pendant chaque redémarrage progressif : un message toutes les 5 s par l'adresse publique.

| Gravité | Constat | Correction | Preuve |
|---|---|---|---|
| haute | plafonds du chat contournables : `n_predict` (llama.cpp le préfère à `max_tokens`), `n` (plusieurs réponses, donc plusieurs places), une requête avec plusieurs `message_ids` (une génération chacun) | filtre du chat v3 : liste blanche du corps pour les visiteurs, `max_tokens` ≤ 1 024, au plus 2 générations lancées par compte sur 3 s (compteur dans le Redis du chat, commun aux 2 instances) ; seconde couche dans LiteLLM (`additional_drop_params`) | `max_tokens` 1 + `n_predict` 12 : 1 jeton ; `n` 3 : 1 réponse ; 4 demandes d'un coup : 2 servies, 2 refusées |
| moyenne | `/api/v1/users/<id>/info` donnait à tout invité l'e-mail, le rôle et l'activité de l'administrateur (identifiant lisible dans `/api/v1/functions/`) | refus à la passerelle (expression régulière), variantes encodées comprises | 403, y compris `%69nfo`, `//`, `/./`, `x/../` |
| moyenne | le fuseau horaire acceptait 256 Kio, stockés sur le compte | route à part, 1 Kio au plus | 4 Kio : 413 |
| moyenne | mémoire déclarée sous l'usage réel : une instance de LiteLLM évincée par manque de mémoire | requêtes mesurées (`memory.stat` du cgroup) : LiteLLM ≈ 1 Gio → 1 280 Mi, Open WebUI ≈ 690 Mio + cache → 1 Gi | plus d'éviction |
| faible | en-têtes internes renvoyés au visiteur sur les appels directs : version de LiteLLM, adresse interne du moteur, dépenses de la clé, score du routeur | `include_litellm_headers: false` dans LiteLLM ; `llm_provider-*` et `x-process-time` retirés à la passerelle | section 11 : aucun en-tête interne |
| faible | websocket sans limite propre | 600 ouvertures/min et 512 connexions par instance d'Envoy | 101 conservé |
| faible | la sonde de supervision créait un compte invité toutes les 10 s (1 179 en 4 h) : son pod n'avait pas relu sa configuration | en-tête explicite, `k5.sh` redémarre la sonde quand sa configuration change | nombre de comptes stable |
| gêne | les scripts Python lancés en PID 1 ignoraient SIGTERM : chaque arrêt de pod attendait toute la période de grâce (90 s) et finissait en « Error » | gestionnaire de SIGTERM | l'ancien pod s'arrête aussitôt ; redémarrage progressif complet de LiteLLM en 66 à 76 s |
| gêne | LiteLLM cherchait sa table de prix sur GitHub à chaque démarrage (refusé par la NetworkPolicy, ~26 s perdues) | table de l'image (`LITELLM_LOCAL_MODEL_COST_MAP`) | démarrage plus court, aucune tentative de sortie |

Incident pendant cette passe : refuser aussi `GET /api/v1/functions/` cassait l'envoi des messages dans l'interface (le test
par l'API passait, la visite dans un navigateur non). Environ 5 minutes en production, annulé ; l'identifiant de
l'administrateur reste lisible mais ne donne plus accès à rien. Leçon : une visite dans un vrai navigateur après chaque
changement de route, pas seulement des requêtes.
