#!/usr/bin/env bash
# L'article, servi par le cluster sous https://<hôte>/article/ (rien de facturé en plus).
#   bash scripts/site.sh deployer   espace « site », nginx durci, refus réseau par défaut, route
#   bash scripts/site.sh publier    réassemble l'article et le pousse dans le ConfigMap
#   bash scripts/site.sh etat       pods, route, réponse HTTPS
#   bash scripts/site.sh retirer
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR="$HERE/../platform/05-site"
PAGE="$HERE/../article/index.html"
export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/tuto-inference.yaml}
kubectl get nodes >/dev/null 2>&1 || { echo "Le cluster ne répond pas (KUBECONFIG=$KUBECONFIG)."; exit 2; }

hote() {
  if [ -n "${K4_HOTE:-}" ]; then echo "$K4_HOTE"; return; fi
  local ip; ip=$(kubectl -n edge get gateway public -o jsonpath='{.status.addresses[0].value}' 2>/dev/null)
  [ -n "$ip" ] && echo "${ip//./-}.sslip.io"
}

# Empreinte du script (csp-script.txt) dans la CSP de nginx ; si la configuration change, redémarrage progressif.
appliquer_nginx() {
  local empreinte; empreinte=$(cat "$(dirname "$PAGE")/csp-script.txt" 2>/dev/null) || { echo "❌ empreinte du script absente (assembler l'article d'abord)"; return 1; }
  # L'empreinte en ligne reste acceptée jusqu'à la publication suivante : pendant la transition, une page servie par un pod
  # pas encore à jour (ou gardée par le navigateur) exécute encore son script.
  local en_ligne; en_ligne=$(kubectl -n site get configmap nginx-conf -o jsonpath='{.data.default\.conf}' 2>/dev/null \
    | grep -o "script-src [^;]*" | grep -o "'sha256-[A-Za-z0-9+/=]*'" | head -1)
  [ -n "$en_ligne" ] && [ "$en_ligne" != "$empreinte" ] && empreinte="$empreinte $en_ligne"
  local sortie; sortie=$(sed "s|__SCRIPT_CSP__|$empreinte|" "$DIR/00-site.yaml" | kubectl apply -f - 2>&1) || { echo "$sortie"; return 1; }
  if echo "$sortie" | grep -q "configmap/nginx-conf configured"; then
    kubectl -n site rollout restart deploy/article >/dev/null && kubectl -n site rollout status deploy/article --timeout=180s >/dev/null \
      && echo "✅ configuration nginx mise à jour (empreinte du script), 2 répliques redémarrées sans coupure"
  fi
}

publier() {
  local d; d="$(dirname "$PAGE")"
  python3 -I "$d/build.py" --hote "$(hote)" >/dev/null || { echo "❌ l'assemblage de l'article a échoué"; return 1; }
  appliquer_nginx || return 1      # d'abord la CSP qui accepte le nouveau script, ensuite seulement la page qui le contient
  local fichiers=(index.html index-en.html chat.css apercu-fr.png apercu-en.png favicon.svg sitemap.xml robots.txt) args=() taille=0
  for f in "${fichiers[@]}"; do args+=(--from-file="$f=$d/$f"); taille=$(( taille + $(wc -c < "$d/$f") )); done
  [ "$taille" -lt 900000 ] || { echo "❌ $taille octets : un ConfigMap est limité à 1 Mo."; return 1; }
  # --server-side : l'annotation last-applied de l'apply classique est limitée à 256 Ko
  kubectl -n site create configmap article "${args[@]}" --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f - >/dev/null \
    && echo "✅ article publié (FR + EN, $taille octets). Les pods le voient en ~1 minute (volume ConfigMap), sans redémarrage."
}

case "${1:-aide}" in
deployer)
  H=$(hote)
  # assembler d'abord : la configuration nginx a besoin de l'empreinte du script
  python3 -I "$(dirname "$PAGE")/build.py" --hote "$H" >/dev/null || { echo "❌ l'assemblage de l'article a échoué"; exit 1; }
  appliquer_nginx || exit 1
  publier || exit 1
  kubectl -n site rollout restart deploy/article >/dev/null   # nginx ne lit sa configuration qu'au démarrage
  kubectl -n site rollout status deploy/article --timeout=180s >/dev/null && echo "✅ article prêt (2 répliques)" || { kubectl -n site get pods; exit 1; }
  if [ -n "$H" ]; then sed "s|__HOTE__|$H|g" "$DIR/10-route.yaml.tpl" | kubectl apply -f - && echo "✅ https://$H/article/"
  else echo "⚠ pas de passerelle : route non créée"; fi
  ;;
publier) publier ;;
etat)
  H=$(hote)
  kubectl -n site get pods,httproute --no-headers 2>&1 | sed 's/^/  /'
  [ -n "$H" ] && echo "  HTTPS : $(curl -sk -m 10 -o /dev/null -w '%{http_code}' "https://$H/article/")  https://$H/article/"
  ;;
retirer)
  kubectl delete ns site --wait=false && echo "Site supprimé."
  ;;
*) echo "Commandes : deployer | publier | etat | retirer"; exit 2 ;;
esac
