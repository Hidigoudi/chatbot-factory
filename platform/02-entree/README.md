# K2 · Entrée : passerelle, HTTPS automatique, Pod Security

Une seule entrée publique : une Gateway Envoy qui termine le HTTPS, un certificat Let's Encrypt obtenu et renouvelé par
cert-manager, et Pod Security pour refuser les pods mal configurés.

```
 Internet ─▶ load balancer Infomaniak ─▶ Envoy (2 pods, pool system) ─▶ HTTPRoute ─▶ service
 cert-manager ─▶ Let's Encrypt (HTTP-01)
```

- Gateway API (`GatewayClass`, `Gateway`, `HTTPRoute`), mise en œuvre par Envoy Gateway.
- Le Service `LoadBalancer` des proxys fait créer un load balancer Infomaniak par le contrôleur cloud OpenStack.
- Le nom public vient de `sslip.io` : `203-0-113-7.sslip.io` résout vers `203.0.113.7`, pas de domaine à acheter.
- `edge` est en Pod Security `restricted` (non-root, aucune capacité, seccomp).

Let's Encrypt limite les vrais certificats : `staging` pour répéter (refusé par les navigateurs), `prod` pour de bon.

## Déployer

Depuis la racine du dépôt :

```bash
bash scripts/k2.sh controleurs        # Envoy Gateway et cert-manager (3 à 5 min)
bash scripts/k2.sh passerelle         # passerelle, load balancer, nom, certificat de test (~5 min)
bash scripts/k2.sh etat
```

Coût : un load balancer (~0,025 €/h, environ 0,60 € par jour) tant que la passerelle existe. `bash scripts/k2.sh retirer` le
libère en ~40 s.

## Vérifier

| # | Attendu | Commande |
|---|---------|----------|
| 1 | contrôleurs sur le pool `system` | `kubectl get pods -n envoy-gateway-system -o wide` et `-n cert-manager` |
| 2 | adresse publique en ~2 min | affichée par le script |
| 3 | certificat émis | `kubectl -n edge get certificate` : `READY True` |
| 4 | HTTPS répond | fin du script : `HTTP 200` |
| 5 | Pod Security refuse un pod non conforme | `kubectl -n edge run test-root --image=nginx:1.29-alpine --restart=Never` doit être refusé (« violates PodSecurity "restricted" ») |

## Dépannage

| Symptôme | Cause probable | Que faire |
|----------|---------------|-----------|
| certificat jamais prêt | le défi HTTP-01 n'aboutit pas | `kubectl get challenges -A` puis `kubectl describe challenge -n edge …` |
| `too many certificates` | limite Let's Encrypt (`prod` répété) | répéter en `staging` |
| écouteur `https` non résolu | certificat pas encore émis | attendre |
| nom différent après `retirer` puis `passerelle` | nouvelle adresse du load balancer | nouveau nom, nouveau certificat : normal |

## Sécurité

- Une seule porte publique, tout le reste est interne.
- Le certificat est dans le Secret `tls-public` du namespace `edge` : ne pas l'afficher (`kubectl get secret tls-public -o yaml`).
- Pod Security : `restricted` dans `edge`, `baseline` avec avertissement `restricted` pour les contrôleurs.
- Images épinglées (Envoy Gateway v1.10.0, cert-manager v1.21.3, nginx 1.29), aucune en `latest`.
- Les NetworkPolicy « tout refusé » arrivent avec K4.

## Mesuré le 02/12, premier déploiement

| Mesure | Résultat |
|--------|----------|
| `controleurs` | 10 définitions Gateway API, 4 pods sur le pool `system` |
| adresse publique du load balancer | 103 s |
| certificat de test | émis en moins de 2 min |
| écouteurs `http` et `https` | `Programmed=True Accepted=True ResolvedRefs=True` |
| proxys Envoy | 2 pods, un par nœud `system` ; Service `LoadBalancer` sur 80 et 443 |
| depuis Internet | `https://…` : HTTP 200 ; `http://…` : 404 ; seuls 80 et 443 ouverts |
| Pod Security | pod non conforme refusé : *violates PodSecurity "restricted:latest": allowPrivilegeEscalation != false, unrestricted capabilities, runAsNonRoot…* |

Le test final du premier lancement a échoué (`TLS connect error … unexpected eof`) : il partait 10 s après l'émission du
certificat, avant qu'Envoy l'ait chargé. Le script réessaie maintenant pendant 2 minutes.

À durcir après K2 : la redirection `http` vers `https` (404 à ce stade) et HSTS, faits dans les routes de K4. L'en-tête
`server: nginx/1.29.8` du serveur de test traverse Envoy et donne logiciel et version.

Pas vérifié : le certificat `prod` et la limite Let's Encrypt sur `sslip.io`, domaine partagé.
