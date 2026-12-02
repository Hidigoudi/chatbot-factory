# Budget et garde-fous

300 € de crédits Infomaniak, valables jusqu'au 31/12/2026. Consommé au 30/11 : 0,73 €.
Après le 31/12, rien ne s'arrête tout seul et la facturation démarre : tout détruire avant.

Écrit le 30/11, quand le plan était de détruire le cluster à chaque fin de séance. Depuis le 02/12 le lien est public et le
cluster reste allumé jusqu'au 31/12 au matin (profil 3 ci-dessous) ; le chiffrage à jour est dans
[exposition-publique.md](exposition-publique.md) §1 (≈ 63 €, ≈ 81 € au plafond).

## Prix retenus (hors TVA)

| Élément | Prix | Source |
|---------|------|--------|
| Nœud `a4-ram8-disk50-perf1` (4 vCPU, 8 Go, disque 50 Go inclus) | 0,0199 €/h (14,50 €/mois) | comparateur tiers (28/11), confirmé sur le compte depuis |
| Nœud `a4-ram16-disk50-perf1` (4 vCPU, 16 Go, disque 50 Go inclus) | 0,0255 €/h (18,64 €/mois) | idem |
| Load balancer | ~0,0137 CHF/h | page officielle des prix |
| IPv4 publique | ~0,00457 CHF/h chacune, le load balancer en utilise 2 | page officielle, avis tiers |
| Volume (bloc, palier perf1) | ~0,00012 CHF/Go/h | page officielle (libellé du palier à confirmer) |
| Plan de contrôle « shared » | gratuit | annonce Infomaniak |
| Facturation | à la seconde (clusters) | annonce Infomaniak |
| Trafic sortant | 10 To gratuits par mois | comparateur tiers |

Hypothèses : load balancer et ses IP ≈ 0,025 €/h, 20 Go de volumes ≈ 0,003 €/h, CHF ≈ €. La TVA suisse (8,1 %) s'ajoute
peut-être, je ne sais pas si elle est prise sur les crédits. Avant de se fier à ces chiffres, les recouper avec le Calculateur
d'Infomaniak.

## Coût horaire selon l'état du cluster

| Situation | €/heure | €/jour |
|-----------|--------:|-------:|
| A. nœuds seuls, au minimum (2 `system` + 1 `inference`) | 0,065 | 1,57 |
| B. nœuds seuls, autoscaling au maximum (2 + 2) | 0,091 | 2,18 |
| C. pile complète au minimum (load balancer et volumes), à partir de K2 | 0,093 | 2,24 |
| D. pile complète au maximum | 0,119 | 2,85 |
| E. nœuds supprimés, load balancer et volumes gardés | 0,028 | 0,67 |
| Tout détruit | 0 | 0 |

## Coût selon la durée

| Durée allumée | A | C | D |
|---------------|--:|--:|--:|
| 10 minutes | 0,01 € | 0,02 € | 0,02 € |
| 1 heure | 0,07 € | 0,09 € | 0,12 € |
| 4 heures | 0,26 € | 0,37 € | 0,48 € |
| 8 heures | 0,52 € | 0,75 € | 0,95 € |
| 24 heures | 1,57 € | 2,24 € | 2,85 € |
| 48 heures | 3,13 € | 4,48 € | 5,70 € |
| 1 semaine | 10,97 € | 15,67 € | 19,96 € |
| 31 jours | 48,58 € | 69,42 € | 88,39 € |

## Trois façons de travailler

| Profil | Total estimé |
|--------|-------------:|
| 1. Tout détruire en fin de séance (20 séances de 6 h, 20 min de remontage chacune) | ~12 € |
| 2. Allumé en semaine 24 h/24, détruit le week-end (15 jours) | ~34 € |
| 3. Toujours allumé jusqu'au 31/12 | ~70 à 88 € (~130 € si les vrais prix dépassent les miens de 50 %) |

Même le profil 3 reste loin des 300 €. Pendant la construction j'ai suivi le profil 1 : le remontage coûte quelques
centimes et oblige à garder tout reconstructible.

## L'interrupteur

| Position | Commande | Ce qui reste | Coût | Reprise |
|----------|----------|--------------|------|---------|
| Actif | `tofu apply` | cluster, nœuds, tout | A à D | |
| Pause | `tofu apply -var nodes_on=false` (ou `bash scripts/k0.sh pause`) | le cluster seul, plan de contrôle gratuit | 0 € sans load balancer ni volume, sinon ~0,67 €/jour (E) | `tofu apply`, nœuds prêts en quelques minutes |
| Zéro | `bash scripts/zero-conso.sh` | rien | 0 € | `tofu apply` puis les scripts `k2` à `k5`, 15 à 30 minutes |

- Zéro détruit via OpenTofu puis vérifie auprès de l'API qu'il ne reste aucun cluster.
- Pause ne suffit plus dès qu'il y a un load balancer ou des volumes : ils restent facturés sans nœud.
- Ce qui n'est que dans le cluster (clés LiteLLM, comptes et historique du chat) est perdu avec Zéro. Acceptable pour un lab.

## Règles

1. En fin de séance de travail : `bash scripts/zero-conso.sh`, puis un œil sur « Current costs ».
2. Plafond personnel : 100 € consommés, on arrête et on détruit tout. Cible : 15 à 35 € hors période publique.
3. Tout détruit le 31/12 au matin au plus tard, console vérifiée vide, jeton d'API révoqué.
4. Le code refuse de dépasser le quota du projet (20 vCPU, 64 Go, 10 nœuds).
5. Une fois par semaine, comparer « Current costs » à ces tableaux : plus de 30 % d'écart veut dire un prix mal estimé.

## Ce que je ne sais pas

- Les prix exacts du load balancer, des IP et des volumes : ils viennent de la page officielle lue par un résumé automatique.
- Si la TVA est prise sur les crédits, et ce qui se passe quand ils sont épuisés (suspension ou carte bancaire).
- Si l'autoscaler monte vraiment un nœud de plus, et en combien de temps (K6).
- Réglé le 02/12 : les nœuds n'ont pas d'IPv4 publique facturée en plus, Horizon n'affiche qu'une adresse privée par nœud.

## Relevés

| Date | Élément | Valeur | Remarque |
|------|---------|-------:|----------|
| 30/11 | crédits consommés depuis le début | 0,73 € sur 300 € | |
