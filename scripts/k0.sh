#!/usr/bin/env bash
# K0, le cluster. Se lance de n'importe où.
#   bash scripts/k0.sh             vérifie puis déploie (jeton demandé en saisie invisible)
#   bash scripts/k0.sh etat        nœuds et pools
#   bash scripts/k0.sh identite    le kubeconfig est-il celui du cluster créé ici ?
#   bash scripts/k0.sh pause       supprime les nœuds, garde le cluster
#   bash scripts/k0.sh reprendre   remet les nœuds
#   bash scripts/k0.sh zero        détruit tout et vérifie qu'il ne reste rien
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE/../platform/00-cluster" || { echo "Dossier platform/00-cluster introuvable."; exit 2; }
CMD=${1:-deployer}

charger_environnement() {
  [ -f encryption.env ] || { echo "encryption.env absent dans platform/00-cluster : voir le guide K0, étape A.3."; exit 2; }
  # shellcheck disable=SC1091
  source ./encryption.env
  [ -n "${TF_ENCRYPTION:-}" ] || { echo "encryption.env ne définit pas TF_ENCRYPTION."; exit 2; }
  if [ -z "${INFOMANIAK_TOKEN:-}" ]; then
    read -rsp "Jeton Infomaniak (saisie invisible) : " INFOMANIAK_TOKEN; echo
    export INFOMANIAK_TOKEN
  fi
  [ -n "$INFOMANIAK_TOKEN" ] || { echo "Jeton vide."; exit 2; }
}

case "$CMD" in
  deployer)
    charger_environnement
    tofu init -input=false || exit 1
    echo
    bash "$HERE/verifier-avant-apply.sh" || { echo; echo "Corrigez les ❌ ci-dessus, puis relancez : bash scripts/k0.sh"; exit 1; }
    echo
    tofu plan -input=false || exit 1
    echo
    echo "Relisez le plan ci-dessus. L'apply va vous demander de taper « yes »."
    if tofu apply; then
      echo
      echo "Étape suivante :"
      echo "  export KUBECONFIG=~/.kube/tuto-inference.yaml"
      echo "  bash scripts/k0.sh etat        # 3 nœuds Ready attendus (3 à 15 minutes)"
    fi
    ;;
  etat)
    export KUBECONFIG=~/.kube/tuto-inference.yaml
    kubectl get nodes -o wide -L custom.kaas.infomaniak.cloud/workload
    ;;
  identite)
    charger_environnement
    KC=$(tofu output -raw kubeconfig_fichier 2>/dev/null) || { echo "Pas de sortie « kubeconfig_fichier » : l'apply est-il terminé ?"; exit 1; }
    [ -f "$KC" ] || { echo "❌ Le fichier $KC n'existe pas (l'apply n'a pas abouti ?)."; exit 1; }
    export KUBECONFIG="$KC"
    echo "Fichier              : $KC (droits $(stat -c %a "$KC"), attendu 600)"
    echo "Contexte actif       : $(kubectl config current-context)"
    echo "Adresse de l'API     : $(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')"
    echo "ID du cluster (code) : $(tofu output -raw cluster_id 2>/dev/null)   <- à comparer avec « ID Service » de la page du cluster dans le Manager"
    echo
    LABEL=$(tofu output -raw cle_etiquette 2>/dev/null || echo custom.kaas.infomaniak.cloud/workload)
    kubectl get nodes -L "$LABEL" || exit 1
    N=$(kubectl get nodes -l "$LABEL" -o name 2>/dev/null | wc -l)
    echo
    if [ "$N" -gt 0 ]; then
      echo "✅ $N nœud(s) portent l'étiquette « $LABEL » posée par OpenTofu : c'est bien le cluster créé par ce code."
    else
      echo "⚠️  Aucun nœud n'a l'étiquette « $LABEL » (nœuds pas encore prêts, ou autre cluster) : ne concluez rien, relancez dans quelques minutes."
    fi
    ;;
  pause)     charger_environnement; tofu apply -var nodes_on=false ;;
  reprendre) charger_environnement; tofu apply ;;
  zero)      charger_environnement; bash "$HERE/zero-conso.sh" ;;
  *) echo "Commandes : deployer (par défaut) | etat | identite | pause | reprendre | zero"; exit 2 ;;
esac
