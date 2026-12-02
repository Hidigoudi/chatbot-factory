#!/usr/bin/env bash
# K3 : serveur d'inférence llama.cpp et modèles Qwen3 (GGUF).
#   bash scripts/k3.sh deployer [4b|1.7b|0.6b]   déploie un modèle (4b par défaut)
#   bash scripts/k3.sh suivre [m]           suit le démarrage jusqu'à Ready
#   bash scripts/k3.sh chronologie [m]      durées : téléchargement, chargement, total
#   bash scripts/k3.sh tester [m]           deux questions par tunnel (demo.py), puis les métriques
#   bash scripts/k3.sh retirer [m]          supprime ce modèle, ou tous sans argument
# Un nœud d'inférence ne loge qu'une copie du 4B ; le 0.6b tient sur le pool system.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR="$HERE/../platform/03-modele"
export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/tuto-inference.yaml}
kubectl get nodes >/dev/null 2>&1 || { echo "Le cluster ne répond pas (KUBECONFIG=$KUBECONFIG)."; exit 2; }

# Révision Hugging Face et sha256 épinglés pour chaque fichier (relevés le 02/12/2026).
catalogue() {
  case "$1" in
    4b)
      POOL=inference; NOM=4b; ALIAS=qwen3-4b; CTX=16384; PARALLEL=4; THREADS=3; CPU=3; MEM_REQ=9Gi; MEM_LIM=10Gi; REPLICAS=${K3_REPLICAS:-2}; PRIORITE=
      # 4 conversations de 4 096 jetons. Mesuré 6,4 Go à 8 192 de contexte ; ~144 Ko de cache KV par jeton, d'où ~7,6 Go attendus (à mesurer).
      URL="https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf"
      SHA=7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5 ;;
    1.7b)
      POOL=inference; NOM=1-7b; ALIAS=qwen3-1.7b; CTX=8192; PARALLEL=2; THREADS=3; CPU=3; MEM_REQ=3Gi; MEM_LIM=4Gi; REPLICAS=1; PRIORITE=
      URL="https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/90862c4b9d2787eaed51d12237eafdfe7c5f6077/Qwen3-1.7B-Q8_0.gguf"
      SHA=061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a ;;
    0.6b)
      # Sur un nœud d'inférence, dans la marge laissée par une copie du 4B (3,4 Gio réservables libres). D'abord placé sur le pool
      # system : avec la plateforme en double, ses nœuds débordaient (un pod évincé pour manque de mémoire le 02/12).
      # 500m de CPU garantis seulement : en cas de concurrence, le 4B (3 cœurs réservés) passe d'abord.
      POOL=inference; NOM=0-6b; ALIAS=qwen3-0.6b; CTX=8192; PARALLEL=2; THREADS=2; CPU=500m; MEM_REQ=3Gi; MEM_LIM=3584Mi; REPLICAS=1; PRIORITE=lab-secondaire   # mesuré : 2,8 Go, dont 0,64 Go de modèle
      URL="https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/23749fefcc72300e3a2ad315e1317431b06b590a/Qwen3-0.6B-Q8_0.gguf"
      SHA=9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031 ;;
    *) echo "Modèle inconnu : $1 (4b, 1.7b ou 0.6b)"; exit 2 ;;
  esac
}

rendre() { # manifeste rempli, sur stdout
  sed -e "s|__POOL__|$POOL|g" -e "s|__NOM__|$NOM|g" -e "s|__ALIAS__|$ALIAS|g" -e "s|__URL__|$URL|g" -e "s|__SHA__|$SHA|g" \
      -e "s|__CTX__|$CTX|g" -e "s|__PARALLEL__|$PARALLEL|g" -e "s|__THREADS__|$THREADS|g" \
      -e "s|__CPU__|$CPU|g" -e "s|__MEM_REQ__|$MEM_REQ|g" -e "s|__MEM_LIM__|$MEM_LIM|g" -e "s|__REPLICAS__|$REPLICAS|g" -e "s|__PRIORITE__|$PRIORITE|g" "$DIR/10-llama.yaml.tpl"
}

pod() { kubectl -n llm get pod -l "app=llama${ALIAS:+,modele=$ALIAS}" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null; }

CMD=${1:-aide}
case "$CMD" in

deployer)
  catalogue "${2:-4b}"
  echo "── Modèle : $ALIAS  (fichier de $(echo "$URL" | sed 's|.*/||'))"
  kubectl apply -f "$DIR/00-namespace.yaml" || exit 1
  kubectl apply -f "$HERE/../platform/priorites.yaml" >/dev/null || exit 1   # le 0,6B et les embeddings y font référence
  rendre | kubectl apply -f - || exit 1
  echo; echo "Suivez le démarrage :  bash scripts/k3.sh suivre"
  ;;

suivre)
  catalogue "${2:-4b}"
  echo "── Suivi du démarrage (jusqu'à 12 minutes) : téléchargement du modèle, puis chargement en mémoire"
  T0=$(date +%s); DERNIER=""
  for _ in $(seq 1 144); do
    P=$(pod)
    if [ -n "$P" ]; then
      ETAT=$(kubectl -n llm get pod "$P" --no-headers 2>/dev/null | awk '{print $2, $3}')
      if [ "$ETAT" != "$DERNIER" ]; then printf '[%4ss] %s : %s\n' "$(( $(date +%s) - T0 ))" "$P" "$ETAT"; DERNIER="$ETAT"; fi
      [ "$ETAT" = "1/1 Running" ] && break
    fi
    sleep 5
  done
  echo
  if [ "$ETAT" = "1/1 Running" ]; then echo "✅ Prêt."; bash "$0" chronologie "${2:-4b}"
  else echo "❌ Pas prêt. Diagnostic :"; kubectl -n llm describe pod "$(pod)" 2>&1 | tail -20; kubectl -n llm logs "$(pod)" -c telecharger-modele --tail=5 2>&1; fi
  ;;

chronologie)
  catalogue "${2:-4b}"; P=$(pod); [ -n "$P" ] || { echo "Aucun pod."; exit 1; }
  kubectl -n llm get pod "$P" -o json | python3 -I -c '
import json, sys
from datetime import datetime
d = json.load(sys.stdin)
def t(s): return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None
conds = {c["type"]: t(c.get("lastTransitionTime")) for c in d["status"].get("conditions", [])}
ini = d["status"].get("initContainerStatuses", [{}])[0].get("state", {}).get("terminated", {})
ctr = d["status"].get("containerStatuses", [{}])[0]
sched, ini_a, ini_f = conds.get("PodScheduled"), t(ini.get("startedAt")), t(ini.get("finishedAt"))
ctr_a = t(ctr.get("state", {}).get("running", {}).get("startedAt")); ready = conds.get("Ready")
def dur(a, b): return "%5.0f s" % (b - a).total_seconds() if a and b else "   ?"
print("  pod planifié        :", sched)
print("  attente avant init  :", dur(sched, ini_a), "(image curl à tirer)")
print("  téléchargement + sha:", dur(ini_a, ini_f), "(2,5 Go à vérifier)")
print("  image du serveur    :", dur(ini_f, ctr_a), "(tirée depuis GHCR)")
print("  chargement du modèle:", dur(ctr_a, ready), "(jusqu à /health = 200)")
print("  TOTAL planifié→prêt :", dur(sched, ready))
print("  redémarrages        :", ctr.get("restartCount"))
'
  ;;

tester)
  catalogue "${2:-4b}"; P=$(pod); [ -n "$P" ] || { echo "Aucun pod : lancez d'abord  bash scripts/k3.sh deployer"; exit 1; }
  SVC="llama-$NOM"
  kubectl -n llm port-forward "svc/$SVC" 18080:8080 >/dev/null 2>&1 & PF=$!
  trap 'kill $PF 2>/dev/null' EXIT; sleep 3
  export LLM_URL=http://127.0.0.1:18080 LLM_KEY=sans-cle LLM_MODEL="$ALIAS"
  echo "── Question 1 (premier appel : le serveur « chauffe »)"
  python3 -I "$HERE/demo.py" "Explique en deux phrases ce qu'est un GPU."
  echo; echo "── Question 2 (même modèle, déjà chaud)"
  python3 -I "$HERE/demo.py" "Donne trois conseils pour apprendre Kubernetes."
  echo; echo "── Métriques Prometheus du serveur (extrait)"
  curl -s -m 10 http://127.0.0.1:18080/metrics | grep -E '^llamacpp:(prompt_tokens_total|tokens_predicted_total|prompt_tokens_seconds|predicted_tokens_seconds|requests_processing|requests_deferred|kv_cache_usage_ratio)' | sed 's/^/  /'
  ;;

retirer)
  if [ -n "${2:-}" ]; then catalogue "$2"; kubectl -n llm delete deploy,svc -l "app=llama,modele=$ALIAS" --ignore-not-found   # un seul modèle
  else kubectl -n llm delete deploy,svc -l app=llama --ignore-not-found; fi                                                     # tous
  echo "Modèle supprimé. L'espace « llm » est conservé."
  ;;

*) echo "Commandes : deployer [4b|1.7b|0.6b] | suivre [m] | chronologie [m] | tester [m] | retirer [m]"; exit 2 ;;
esac
