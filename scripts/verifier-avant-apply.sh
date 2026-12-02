#!/usr/bin/env bash
# Contrôles en lecture seule avant le tofu apply du cluster (K0), depuis platform/00-cluster :
#   read -rsp "Jeton Infomaniak : " INFOMANIAK_TOKEN; echo; export INFOMANIAK_TOKEN
#   source encryption.env
#   bash ../../scripts/verifier-avant-apply.sh
# Le jeton passe à curl par un descripteur de fichier, donc pas dans ps.
set -u
BASE=${API_BASE:-https://api.infomaniak.com}
FAIL=0
ok()   { printf '✅ %s\n' "$1"; }
ko()   { printf '❌ %s\n' "$1"; FAIL=1; }
warn() { printf '⚠️  %s\n' "$1"; }

[ -f terraform.tfvars ] || { echo "Lancez ce script depuis platform/00-cluster (terraform.tfvars introuvable)."; exit 2; }
[ -n "${INFOMANIAK_TOKEN:-}" ] || { echo "Exportez d'abord INFOMANIAK_TOKEN (voir l'en-tête de ce script)."; exit 2; }

# terraform.tfvars d'abord, sinon le default de variables.tf
getvar() { # nom
  local v
  v=$(sed -n "s/^$1 *= *\"\(.*\)\".*/\1/p" terraform.tfvars | head -1)
  [ -z "$v" ] && v=$(awk -v n="$1" '$0 ~ "variable \"" n "\"" {f=1} f && /default/ {sub(/.*default *= *"/,""); sub(/".*/,""); print; exit}' variables.tf)
  echo "$v"
}
CLOUD=$(sed -n 's/^public_cloud_id *= *\([0-9]*\).*/\1/p' terraform.tfvars | head -1)
PROJ=$(sed -n 's/^public_cloud_project_id *= *\([0-9]*\).*/\1/p' terraform.tfvars | head -1)
PACK=$(getvar pack_name); VER=$(getvar kubernetes_version); REGION=$(getvar region)

get() { # chemin ; remplit BODY et CODE
  local out
  out=$(curl -s -m 25 --config <(printf 'header = "Authorization: Bearer %s"\n' "$INFOMANIAK_TOKEN") -w '\n%{http_code}' "$BASE$1" 2>/dev/null) || out=$'\n000'
  CODE=${out##*$'\n'}; BODY=${out%$'\n'*}
}

echo "── Réglages lus : Public Cloud $CLOUD · projet $PROJ · offre « $PACK » · Kubernetes $VER · région $REGION"
echo
echo "── Local ───────────────────────────────────────────────"
[ -n "$CLOUD" ] && [ -n "$PROJ" ] && ok "terraform.tfvars contient les deux numéros" || ko "terraform.tfvars : public_cloud_id ou public_cloud_project_id manquant"
PL=$(echo "${TF_ENCRYPTION:-}" | sed -n 's/.*passphrase *= *"\(.*\)".*/\1/p' | tr -d '\n' | wc -c)
if [ "$PL" -ge 16 ]; then ok "chiffrement du state chargé (phrase de $PL caractères)"
else ko "chiffrement du state absent ou phrase trop courte ($PL caractères) : lancez « source encryption.env »"; fi
if command -v tofu >/dev/null && tofu validate -no-color >/dev/null 2>&1; then ok "tofu validate"; else ko "tofu validate échoue (relancez tofu init ?)"; fi
# Un state d'un essai précédent peut contenir d'anciennes ressources, ou être chiffré avec une autre phrase de passe.
if [ -f terraform.tfstate ]; then
  RES=$(tofu state list 2>&1); RC=$?
  if [ "$RC" -ne 0 ]; then
    ko "le fichier d'état existe mais est illisible avec la phrase de passe chargée (autre phrase ?). S'il date d'un essai échoué sans rien créer, supprimez terraform.tfstate*"
  elif [ -z "$RES" ]; then
    ok "état OpenTofu vide (rien d'ancien à nettoyer)"
  else
    warn "reprise d'un déploiement en cours : l'état contient déjà $(echo "$RES" | tr '\n' ' '). Normal après un apply interrompu ; si ces ressources viennent d'un ancien projet supprimé, le plan échouera : détruisez-les d'abord (bash scripts/k0.sh zero)"
  fi
fi

echo
echo "── API Infomaniak (lecture seule) ──────────────────────"
get "/1/public_clouds/$CLOUD/projects"
case "$CODE" in
  200) ok "jeton accepté pour le Public Cloud $CLOUD"
       if echo "$BODY" | grep -q "$PROJ"; then ok "le projet $PROJ existe"
       else ko "le projet $PROJ est introuvable dans la liste : supprimé ? numéro faux ? (c'est l'erreur « Invalid project »)"; fi ;;
  401|403) ko "jeton refusé (HTTP $CODE) : portée insuffisante, jeton expiré ou mal saisi" ;;
  404) warn "liste des projets indisponible à cette adresse (HTTP 404) : non bloquant, le projet n'est pas vérifié" ;;
  *)   ko "réponse inattendue de l'API (HTTP $CODE)" ;;
esac
get "/1/public_clouds/kaas/packs"
if [ "$CODE" = 200 ]; then
  if echo "$BODY" | grep -qi "\"$PACK\""; then ok "offre « $PACK » existe"
  else ko "offre « $PACK » inconnue. Offres vues : $(echo "$BODY" | grep -o '"name": *"[^"]*"' | sed 's/"name": *//' | tr '\n' ' ')"; fi
else warn "liste des offres indisponible (HTTP $CODE)"; fi
get "/1/public_clouds/kaas/versions"
if [ "$CODE" = 200 ]; then
  if echo "$BODY" | grep -q "\"$VER"; then ok "Kubernetes $VER proposé"
  else ko "Kubernetes $VER non proposé. Versions vues : $(echo "$BODY" | grep -o '"[0-9]\+\.[0-9]\+[0-9.]*"' | tr '\n' ' ')"; fi
else warn "liste des versions indisponible (HTTP $CODE)"; fi

echo
if [ "$FAIL" = 0 ]; then
  echo "Tout est prêt. Lancez :  tofu apply"
  echo "(Non vérifiable ici : la région « $REGION » et la zone. En cas de refus, relancez avec -var region=dc3-a ou -var availability_zone=az-2.)"
else
  echo "À corriger avant « tofu apply » : voir les ❌ ci-dessus."
fi
exit "$FAIL"
