#!/usr/bin/env bash
# tofu destroy, puis vérification auprès de l'API qu'il ne reste aucun cluster.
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

echo "── Ressources suivies par OpenTofu (elles seront détruites) :"
tofu state list 2>&1 | sed 's/^/   /'
echo
tofu destroy || { echo "La destruction a échoué ou a été annulée : rien n'est garanti."; exit 1; }
echo
echo "── Vérification auprès de l'API Infomaniak"
verifier_clusters "$CLOUD" "$PROJ"; RC=$?
echo
echo "Regardez aussi « Current costs » dans le Manager (la facturation se met à jour avec un peu de retard)."
exit $RC
