#!/usr/bin/env bash
# Retire le load balancer et les volumes créés par le cluster, puis tofu destroy, puis vérifie auprès de l'API qu'il ne reste aucun cluster.
#   source encryption.env                        # dans platform/00-cluster
#   read -rsp "Jeton Infomaniak : " INFOMANIAK_TOKEN; echo; export INFOMANIAK_TOKEN
#   bash scripts/zero-conso.sh
#   bash scripts/zero-conso.sh --verifier-seulement <public_cloud_id> <project_id>   # sans rien détruire
# Le jeton passe à curl par un descripteur de fichier, donc pas dans ps.
set -u
BASE=${API_BASE:-https://api.infomaniak.com}

verifier_clusters() { # CLOUD PROJ ; liste les clusters restants, code 0 si aucun
  local out code body n
  out=$(curl -s -m 25 --config <(printf 'header = "Authorization: Bearer %s"\n' "$INFOMANIAK_TOKEN") \
        -w '\n%{http_code}' "$BASE/1/public_clouds/$1/projects/$2/kaas" 2>/dev/null) || out=$'\n000'
  code=${out##*$'\n'}; body=${out%$'\n'*}
  if [ "$code" != 200 ]; then echo "⚠️  Impossible de lister les clusters (HTTP $code) : vérifiez dans le Manager, rubrique Kubernetes."; return 2; fi
  n=$(echo "$body" | grep -o '"name": *"[^"]*"' | grep -vc '^$' || true)
  if [ "$n" -eq 0 ]; then echo "✅ Aucun cluster Kubernetes dans le projet : plus aucune consommation de ce côté."; return 0
  else echo "❌ $n cluster(s) encore présent(s) : $(echo "$body" | grep -o '"name": *"[^"]*"' | sed 's/"name": *//' | tr '\n' ' ')"; return 1; fi
}

if [ "${1:-}" = "--verifier-seulement" ]; then
  verifier_clusters "${2:?public_cloud_id}" "${3:?public_cloud_project_id}"; exit $?
fi

cd "$(dirname "$0")/../platform/00-cluster" || exit 2
[ -n "${INFOMANIAK_TOKEN:-}" ] || { echo "Exportez d'abord INFOMANIAK_TOKEN."; exit 2; }
[ -n "${TF_ENCRYPTION:-}" ]    || { echo "Chargez d'abord la phrase de passe : source encryption.env"; exit 2; }
CLOUD=$(sed -n 's/^public_cloud_id *= *\([0-9]*\).*/\1/p' terraform.tfvars | head -1)
PROJ=$(sed -n 's/^public_cloud_project_id *= *\([0-9]*\).*/\1/p' terraform.tfvars | head -1)

# Ce que le CLUSTER a créé chez l'hébergeur n'est pas dans l'état d'OpenTofu : le load balancer (créé par le Service de la
# passerelle) et d'éventuels volumes (créés par des PVC). Détruire le cluster d'abord pourrait les laisser orphelins, donc
# facturés. On les fait retirer par le cluster lui-même, tant qu'il existe.
export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/tuto-inference.yaml}
lb() { kubectl get svc -A --no-headers 2>/dev/null | awk '$3=="LoadBalancer"' | wc -l; }
echo "── Avant la destruction : load balancer et volumes créés par le cluster"
if kubectl get nodes >/dev/null 2>&1; then
  kubectl delete pvc --all -A --wait=true --timeout=180s 2>&1 | sed 's/^/   /'
  kubectl delete gateways.gateway.networking.k8s.io --all -A --wait=true --timeout=120s 2>&1 | sed 's/^/   /'
  for _ in $(seq 36); do [ "$(lb)" = 0 ] && break; sleep 5; done
  if [ "$(lb)" != 0 ]; then   # un Service LoadBalancer qui ne dépend d'aucune passerelle
    kubectl get svc -A --no-headers | awk '$3=="LoadBalancer"{print $1, $2}' | while read -r ns nom; do kubectl -n "$ns" delete svc "$nom" --timeout=120s 2>&1 | sed 's/^/   /'; done
  fi
  for _ in $(seq 36); do [ "$(kubectl get pv --no-headers 2>/dev/null | wc -l)" = 0 ] && break; sleep 5; done
  RESTE_LB=$(lb); RESTE_PV=$(kubectl get pv --no-headers 2>/dev/null | wc -l)
  if [ "$RESTE_LB" = 0 ] && [ "$RESTE_PV" = 0 ]; then
    echo "✅ Plus de Service LoadBalancer ni de volume dans le cluster. Attente de 60 s, le temps que l'hébergeur libère le load balancer."; sleep 60
  else
    echo "❌ Il reste $RESTE_LB Service(s) LoadBalancer et $RESTE_PV volume(s). Détruire maintenant risquerait de les laisser facturés."
    read -rp "Continuer quand même ? (oui/non) " REP; [ "$REP" = oui ] || { echo "Arrêt. Rien n'a été détruit côté OpenTofu."; exit 1; }
  fi
else
  echo "⚠️  Le cluster ne répond pas à kubectl (adresse non autorisée par le filtre de l'API ? kubeconfig absent ?)."
  echo "   Sans lui, le load balancer et les volumes ne peuvent pas être retirés proprement avant la destruction."
  read -rp "Continuer quand même ? (oui/non) " REP; [ "$REP" = oui ] || { echo "Arrêt. Rien n'a été détruit."; exit 1; }
fi
echo

echo "── Ressources suivies par OpenTofu (elles seront détruites) :"
tofu state list 2>&1 | sed 's/^/   /'
echo
tofu destroy || { echo "La destruction a échoué ou a été annulée : rien n'est garanti."; exit 1; }
echo
echo "── Vérification auprès de l'API Infomaniak"
verifier_clusters "$CLOUD" "$PROJ"; RC=$?
echo
echo "À vérifier de vos yeux dans le Manager Infomaniak (Public Cloud, votre projet) : plus AUCUN load balancer, AUCUNE adresse IP"
echo "flottante, AUCUN volume. Ce sont les trois choses qui peuvent survivre à un cluster et rester facturées."
echo "Regardez aussi « Current costs » (la facturation se met à jour avec un peu de retard)."
exit $RC
