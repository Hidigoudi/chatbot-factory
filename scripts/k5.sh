#!/usr/bin/env bash
# K5 : supervision isolée dans l'espace « monitoring » (Prometheus privé, sondes, Grafana public en lecture seule).
#   bash scripts/k5.sh deployer    génère le tableau de bord, déploie tout, publie https://<hôte>/status/
#   bash scripts/k5.sh etat        pods, cibles, alertes
#   bash scripts/k5.sh tester      cibles, lecture seule, aucune donnée personnelle, requêtes du tableau
#   bash scripts/k5.sh reseau      isolation réseau, dans les deux sens
#   bash scripts/k5.sh retirer
# Pas de volume : 48 h de mesures dans un dossier temporaire du pod.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR="$HERE/../platform/06-supervision"
export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/tuto-inference.yaml}
kubectl get nodes >/dev/null 2>&1 || { echo "Le cluster ne répond pas (KUBECONFIG=$KUBECONFIG)."; exit 2; }
NS=monitoring
PROM_URL=http://127.0.0.1:19090
PFP=""
hote() {
  if [ -n "${K4_HOTE:-}" ]; then echo "$K4_HOTE"; return; fi
  local ip; ip=$(kubectl -n edge get gateway public -o jsonpath='{.status.addresses[0].value}' 2>/dev/null)
  [ -n "$ip" ] && echo "${ip//./-}.sslip.io"
}
hote_chat() { # l'hôte public, ou chat.<hôte> si un portail occupe « / »
  local h; h=$(kubectl -n llm get httproute chatbot -o jsonpath='{.spec.hostnames[0]}' 2>/dev/null); echo "${h:-$(hote)}"
}
attendre() { kubectl -n $NS rollout status "deploy/$1" --timeout="${2:-240s}" >/dev/null 2>&1 && echo "  ✅ $1 prêt" || { echo "  ❌ $1 pas prêt :"; kubectl -n $NS get pods -l "app=$1" --no-headers | sed 's/^/     /'; kubectl -n $NS logs "deploy/$1" --tail=15 2>&1 | sed 's/^/     /'; return 1; }; }
ouvrir_prom() { kubectl -n $NS port-forward svc/prometheus 19090:9090 >/dev/null 2>&1 & PFP=$!; trap '[ -n "$PFP" ] && kill $PFP 2>/dev/null' EXIT
  for _ in $(seq 1 20); do curl -s -m 2 -o /dev/null "$PROM_URL/-/ready" && return 0; sleep 1; done; echo "❌ tunnel vers Prometheus impossible"; return 1; }

CMD=${1:-aide}
case "$CMD" in

deployer)
  H=$(hote); [ -n "$H" ] || { echo "Pas de passerelle (bash scripts/k2.sh passerelle prod)."; exit 1; }
  HC=$(hote_chat)
  echo "── 1/6 Tableau de bord (généré, versionné) et espace isolé"
  python3 -I "$HERE/k5-dashboard.py" || exit 1
  kubectl apply -f "$DIR/00-namespace-reseau.yaml" >/dev/null || exit 1
  kubectl apply -f "$HERE/../platform/04-api/00-reseau.yaml" >/dev/null || exit 1     # autorise Prometheus à lire /metrics dans « llm »
  echo "  ✅ espace « monitoring » (Pod Security restricted, refus réseau par défaut) ; règles de « llm » complétées"
  echo "── 2/6 Secret de Grafana (mot de passe administrateur aléatoire, connu de PERSONNE : tout se change par le code)"
  if kubectl -n $NS get secret grafana >/dev/null 2>&1; then echo "  ↺ déjà présent"
  else echo "admin-password=$(openssl rand -hex 24)" | kubectl -n $NS create secret generic grafana --from-env-file=/dev/stdin >/dev/null && echo "  ✅ créé (non affiché)"; fi
  echo "── 3/6 Prometheus et sondes"
  CONFSHA=$( { cat "$DIR/10-prometheus.yaml.tpl"; echo "$H $HC"; } | sha256sum | cut -c1-16)
  sed -e "s|__HOTE_CHAT__|$HC|g" -e "s|__HOTE__|$H|g" -e "s|__CONFIG_SHA__|$CONFSHA|" "$DIR/10-prometheus.yaml.tpl" | kubectl apply -f - >/dev/null || exit 1
  # blackbox ne relit pas sa configuration : si elle change, on redémarre ses pods (sinon l'ancienne reste en service, vu en prod)
  sortie_bb=$(kubectl apply -f "$DIR/20-blackbox.yaml") || exit 1
  if echo "$sortie_bb" | grep -q "configmap/[a-z-]* configured"; then kubectl -n monitoring rollout restart deploy/blackbox >/dev/null; fi
  attendre prometheus 240s || exit 1
  attendre blackbox 180s || exit 1
  echo "── 4/6 Grafana (anonyme en lecture seule)"
  TMP=$(mktemp -d); sed -e "s|__CHAT__|https://$HC/|g" -e "s|__BASE__|https://$H|g" "$DIR/dashboards/statut.json" > "$TMP/statut.json"
  kubectl -n $NS create configmap grafana-dashboards --from-file=statut.json="$TMP/statut.json" --dry-run=client -o yaml | kubectl apply -f - >/dev/null || exit 1
  TABSHA=$(sha256sum "$TMP/statut.json" | cut -c1-16); rm -rf "$TMP"
  sed -e "s|__HOTE__|$H|g" -e "s|__DASHBOARD_SHA__|$TABSHA|" "$DIR/30-grafana.yaml.tpl" | kubectl apply -f - >/dev/null || exit 1
  attendre grafana 300s || exit 1
  echo "── 5/6 Route publique /status/ et plafonds"
  sed "s|__HOTE__|$H|g" "$DIR/40-route.yaml.tpl" | kubectl apply -f - || exit 1
  echo "── 6/6 Les mesures arrivent-elles ? (les premières sondes prennent ~30 s)"
  ouvrir_prom || exit 1
  for _ in $(seq 1 24); do
    N=$(curl -s -m 5 "$PROM_URL/api/v1/targets" | python3 -I -c 'import json,sys; t=json.load(sys.stdin)["data"]["activeTargets"]; print(sum(1 for x in t if x["health"]=="up"), len(t))' 2>/dev/null)
    [ -n "$N" ] && [ "${N% *}" = "${N#* }" ] && break; sleep 5
  done
  echo "  cibles en ligne / total : ${N:-?}"
  echo; echo "✅ https://$H/status/   (suite :  bash scripts/k5.sh tester   puis   bash scripts/k5.sh reseau)"
  ;;

etat)
  kubectl -n $NS get pods --no-headers | awk '{printf "  %-34s %-6s %-9s redémarrages=%s\n",$1,$2,$3,$4}'
  ouvrir_prom || exit 1
  echo "── Cibles"; curl -s -m 10 "$PROM_URL/api/v1/targets" | python3 -I -c '
import json,sys
for t in sorted(json.load(sys.stdin)["data"]["activeTargets"], key=lambda x: (x["labels"]["job"], x["scrapeUrl"])):
    print("  %-4s %-14s %s%s" % (t["health"].upper(), t["labels"]["job"], t["labels"].get("sonde", ""), (" ← " + t["lastError"][:80]) if t["lastError"] else ""))'
  echo "── Alertes en cours"; curl -s -m 10 "$PROM_URL/api/v1/query" --data-urlencode 'query=ALERTS' | python3 -I -c '
import json,sys
r = json.load(sys.stdin)["data"]["result"]
print("  aucune" if not r else "\n".join("  %s (%s)" % (x["metric"]["alertname"], x["metric"]["alertstate"]) for x in r))'
  ;;

tester)
  H=$(hote); [ -n "$H" ] || { echo "Pas de passerelle."; exit 1; }
  ISS=$(kubectl -n edge get certificate tls-public -o jsonpath='{.spec.issuerRef.name}' 2>/dev/null); INSEC=1; [ "$ISS" = letsencrypt-prod ] && INSEC=0
  ouvrir_prom || exit 1
  K5_PUBLIC="https://$H" K5_PROM="$PROM_URL" K5_INSECURE=$INSEC python3 -I "$HERE/k5-tests.py"
  ;;

reseau)
  kubectl wait --for=delete ns/np-test --timeout=180s >/dev/null 2>&1   # un essai précédent peut encore être en train de le supprimer
  kubectl apply -f "$HERE/../platform/04-api/60-test-reseau.yaml" >/dev/null || exit 1
  kubectl -n np-test wait --for=condition=Ready pod/intrus pod/temoin --timeout=240s >/dev/null || { echo "❌ pods de test non prêts"; exit 1; }
  OK=0; KO=0
  verdict() { if [ "$2" = "$3" ]; then OK=$((OK+1)); printf '  ✅ %-68s %s\n' "$1" "$3"; else KO=$((KO+1)); printf '  ❌ %-68s attendu=%s obtenu=%s\n' "$1" "$2" "$3"; fi; }
  curl_intrus() { kubectl -n np-test exec intrus -- curl -s -m 5 -o /dev/null "$1" >/dev/null 2>&1; case $? in 28) echo bloqué ;; 6) echo dns ;; *) echo ouvert ;; esac; }
  nc_depuis() { # $1 espace, $2 déploiement, $3 hôte, $4 port (nc de busybox)
    local sortie rc; sortie=$(kubectl -n "$1" exec "deploy/$2" -- sh -c "nc -z -w 5 $3 $4" 2>&1); rc=$?
    if [ $rc = 0 ]; then echo ouvert; elif echo "$sortie" | grep -qiE "bad address|not found|resolve"; then echo dns; else echo bloqué; fi; }
  py_depuis() { kubectl -n "$1" exec "deploy/$2" -- python3 -c "import socket,sys
s=socket.socket(); s.settimeout(5)
try: s.connect((sys.argv[1], int(sys.argv[2]))); print('ouvert')
except socket.gaierror: print('dns')
except Exception: print('bloqué')" "$3" "$4" 2>/dev/null | tail -1; }
  echo "── Un pod ordinaire d'un AUTRE espace (aucune règle de son côté) :"
  verdict "contrôle : intrus → temoin"                                   ouvert "$(curl_intrus http://temoin.np-test.svc.cluster.local:8080/)"
  verdict "intrus → Prometheus (:9090)"                                  bloqué "$(curl_intrus http://prometheus.monitoring.svc.cluster.local:9090/-/ready)"
  verdict "intrus → Grafana (:3000)"                                     bloqué "$(curl_intrus http://grafana.monitoring.svc.cluster.local:3000/status/api/health)"
  verdict "intrus → sondes (:9115)"                                      bloqué "$(curl_intrus http://blackbox.monitoring.svc.cluster.local:9115/-/healthy)"
  echo "── Le chatbot et ses composants n'ont AUCUN accès à la supervision :"
  verdict "Open WebUI → Prometheus"                                      bloqué "$(py_depuis llm open-webui prometheus.monitoring.svc.cluster.local 9090)"
  verdict "LiteLLM → Prometheus"                                         bloqué "$(py_depuis llm litellm prometheus.monitoring.svc.cluster.local 9090)"
  verdict "LiteLLM → Grafana"                                            bloqué "$(py_depuis llm litellm grafana.monitoring.svc.cluster.local 3000)"
  echo "── Et la supervision n'a que les accès utiles :"
  verdict "Grafana → Prometheus (flux légitime)"                         ouvert "$(nc_depuis $NS grafana prometheus 9090)"
  verdict "Grafana → LiteLLM (la vitrine n'a pas à le joindre)"          bloqué "$(nc_depuis $NS grafana litellm.llm.svc.cluster.local 4000)"
  verdict "Grafana → Internet"                                           bloqué "$(nc_depuis $NS grafana example.com 443)"
  verdict "Prometheus → modèle de chat /metrics (flux légitime)"         ouvert "$(nc_depuis $NS prometheus llama-4b.llm.svc.cluster.local 8080)"
  verdict "Prometheus → LiteLLM /metrics (flux légitime)"                ouvert "$(nc_depuis $NS prometheus litellm.llm.svc.cluster.local 4000)"
  verdict "Prometheus → PostgreSQL"                                      bloqué "$(nc_depuis $NS prometheus postgres.llm.svc.cluster.local 5432)"
  verdict "Prometheus → Open WebUI (les sondes s'en chargent, pas lui)"  bloqué "$(nc_depuis $NS prometheus open-webui.llm.svc.cluster.local 8080)"
  verdict "Prometheus → Internet"                                        bloqué "$(nc_depuis $NS prometheus example.com 443)"
  kubectl delete ns np-test --wait=false >/dev/null 2>&1
  echo; echo "Résultat : $OK conformes, $KO écarts.  (espace np-test supprimé)"; [ $KO = 0 ]
  ;;

retirer)
  kubectl -n $NS delete httproute,backendtrafficpolicy --all --ignore-not-found
  kubectl delete ns $NS --wait=false && echo "Supervision supprimée."
  ;;

*) echo "Commandes : deployer | etat | tester | reseau | retirer"; exit 2 ;;
esac
