#!/usr/bin/env bash
# K4, espace « llm » : API (LiteLLM + PostgreSQL), embeddings, chat (Open WebUI), NetworkPolicy, routes publiques.
#   bash scripts/k4.sh deployer            déploie ou met à jour (secrets générés ici)
#   bash scripts/k4.sh reinitialiser-chat  vide la base du chat, dans l'ordre sûr
#   bash scripts/k4.sh etat                pods, routes, certificat
#   bash scripts/k4.sh tester              essais de bout en bout
#   bash scripts/k4.sh reseau              vérifie les NetworkPolicy (espace jetable np-test)
#   bash scripts/k4.sh public|prive        ouvre l'inscription après contrôles / la referme
#   bash scripts/k4.sh sans-coupure        redémarre Open WebUI sous trafic, compte les erreurs
#   bash scripts/k4.sh routage             routeur, effort et tentatives d'abus (K7)
#   bash scripts/k4.sh cles                recrée les clés d'Open WebUI (base LiteLLM perdue)
#   bash scripts/k4.sh fermer|ouvrir       retire / remet les routes publiques, le reste tourne
#   bash scripts/k4.sh identifiants        affiche adresse et mots de passe
#   bash scripts/k4.sh retirer             supprime tout K4, clés et comptes compris
# Secrets par des tubes, jamais en argument (visible dans ps).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR="$HERE/../platform/04-api"
export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/tuto-inference.yaml}
kubectl get nodes >/dev/null 2>&1 || { echo "Le cluster ne répond pas (KUBECONFIG=$KUBECONFIG)."; exit 2; }
NS=llm
ADMIN_URL=http://127.0.0.1:14000
WEBUI_EMAIL=admin@example.com

hote() { # K4_HOTE si défini, sinon <ip>.sslip.io
  if [ -n "${K4_HOTE:-}" ]; then echo "$K4_HOTE"; return; fi
  local ip; ip=$(kubectl -n edge get gateway public -o jsonpath='{.status.addresses[0].value}' 2>/dev/null)
  [ -n "$ip" ] && echo "${ip//./-}.sslip.io"
}
valeur_secret() { kubectl -n $NS get secret "$1" -o go-template="{{index .data \"$2\"}}" 2>/dev/null | base64 -d 2>/dev/null; }
attendre() { kubectl -n $NS rollout status "deploy/$1" --timeout="${2:-300s}" >/dev/null 2>&1 && echo "  ✅ $1 prêt" || { echo "  ❌ $1 pas prêt :"; kubectl -n $NS get pods -l "app=$1" --no-headers | sed 's/^/     /'; kubectl -n $NS logs "deploy/$1" --tail=15 2>&1 | sed 's/^/     /'; return 1; }; }
PFA=""
ouvrir_admin() { # tunnel local : l'admin de LiteLLM n'est pas exposée
  kubectl -n $NS port-forward svc/litellm 14000:4000 >/dev/null 2>&1 & PFA=$!
  trap '[ -n "$PFA" ] && kill $PFA 2>/dev/null' EXIT
  for _ in $(seq 1 20); do curl -s -m 2 -o /dev/null "$ADMIN_URL/health/liveliness" && return 0; sleep 1; done
  echo "❌ le tunnel vers LiteLLM ne répond pas"; return 1
}
generer_cle() { # $1 = corps JSON ; clé sur stdout
  LITELLM_KEY="$(valeur_secret litellm master-key)" python3 -I "$HERE/litellm-api.py" "$ADMIN_URL" /key/generate key <<<"$1"
}
assurer_secret_webui() { # crée ce qui manque, ne change jamais une valeur existante ; code 10 si une clé d'API a été générée
  # Les deux clés virtuelles ne sont plus demandées à LiteLLM : leur valeur est tirée ici, et le réconciliateur du pod LiteLLM
  # (platform/04-api/30-litellm.yaml) les enregistre avec leurs limites. Une base perdue les retrouve donc toute seule.
  local champ v neuves=0 ajoutes=""
  kubectl -n $NS get secret open-webui >/dev/null 2>&1 || kubectl -n $NS create secret generic open-webui >/dev/null || return 1
  for champ in secret-key admin-password api-key embeddings-key; do
    [ -n "$(valeur_secret open-webui $champ)" ] && continue
    case $champ in api-key|embeddings-key) v="sk-$(openssl rand -hex 24)"; neuves=1 ;; admin-password) v=$(openssl rand -hex 12) ;; *) v=$(openssl rand -hex 24) ;; esac
    printf '{"data":{"%s":"%s"}}' "$champ" "$(printf %s "$v" | base64 -w0)" | kubectl -n $NS patch secret open-webui --type merge --patch-file /dev/stdin >/dev/null || return 1
    ajoutes="$ajoutes $champ"
  done
  [ -n "$ajoutes" ] && echo "  ✅ secret open-webui : valeurs générées, non affichées ($ajoutes )" || echo "  ↺ secret open-webui déjà complet (conservé)"
  [ "$neuves" = 1 ] && return 10; return 0
}
attendre_cles() { # le réconciliateur de LiteLLM enregistre les clés en moins d'une minute
  for _ in $(seq 60); do [ "$(code_cle_webui)" = 200 ] && { echo "  ✅ LiteLLM accepte les deux clés du chat (enregistrées par son réconciliateur)"; return 0; }; sleep 3; done
  echo "  ❌ LiteLLM n'accepte pas les clés du chat après 3 minutes :"; kubectl -n $NS logs deploy/litellm -c cles --tail=5 2>&1 | sed 's/^/     /'; return 1
}
code_cle_webui() { # 200 si les clés sont valides et voient « auto » sans les embeddings
  local k; k=$(valeur_secret open-webui api-key); [ -n "$k" ] && [ -n "$(valeur_secret open-webui embeddings-key)" ] || { echo 000; return; }
  curl -s -m 10 -H @<(printf 'Authorization: Bearer %s\n' "$k") "$ADMIN_URL/v1/models" | python3 -I -c 'import json,sys
try: ids = [m["id"] for m in json.load(sys.stdin)["data"]]
except Exception: ids = []
print(200 if "auto" in ids and "qwen3-embedding" not in ids else 000)'
}
attendre_inscription() { # vu d'Internet ; le réconciliateur peut mettre une minute
  local h v; h=$(hote)
  for _ in $(seq 1 40); do
    v=$(curl -s -m 10 "https://$h/api/config" | python3 -I -c 'import json,sys; print(str(json.load(sys.stdin)["features"]["enable_signup"]).lower())' 2>/dev/null)
    [ "$v" = "$1" ] && { echo "  ✅ confirmé depuis Internet : inscription = $1"; return 0; }
    sleep 5
  done
  echo "  ❌ vue d'Internet, l'inscription n'est PAS « $1 » (voir : kubectl -n llm logs deploy/open-webui -c reconcilier)"; return 1
}
rendre_routes() { cat "$DIR/48-refus.yaml"; echo "---"; sed "s|__HOTE__|$1|g" "$DIR/50-routes.yaml.tpl"; }   # le filtre de refus voyage avec les routes
rendre_webui() { sed -e "s|__INSCRIPTION__|${1:-false}|" -e "s|__HOTE__|$(hote)|g" "$DIR/40-open-webui.yaml"; }   # $1 = true (public) ou false (défaut)
admins() { kubectl -n $NS exec deploy/postgres -- psql -U postgres -d openwebui -tAc "select coalesce(string_agg(email, ','), '') from \"user\" where role = 'admin'" 2>/dev/null | tr -d '[:space:]'; }
attendre_admin_unique() { # l'admin attendu, et lui seul
  local voulu a; voulu=$(kubectl -n $NS get deploy open-webui -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="WEBUI_ADMIN_EMAIL")].value}')
  for _ in $(seq 60); do a=$(admins); [ "$a" = "$voulu" ] && { echo "  ✅ un seul administrateur, le bon"; return 0; }; sleep 3; done
  echo "  ❌ administrateurs inattendus : « $a » (attendu : « $voulu »)"; return 1; }
inscription() { kubectl -n $NS get deploy open-webui -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="ENABLE_SIGNUP")].value}' 2>/dev/null; }
ip_visible() { # requête marquée vers l'article, puis lecture des logs nginx
  local moi marque vu
  moi=$(curl -4 -s -m 10 ifconfig.me); marque="mesure-$RANDOM$RANDOM"
  curl -sk -m 15 -o /dev/null "https://$(hote)/article/?$marque"; sleep 4
  vu=$(kubectl -n site logs -l app=article --tail=200 2>/dev/null | grep "$marque" | tail -1 | awk -F'"' '{print $(NF-1)}' | cut -d, -f1 | tr -d ' ')
  echo "  adresse réelle de cette machine : ${moi:-?} ; adresse vue par la passerelle : ${vu:-?}" >&2
  [ -n "$moi" ] && [ "$moi" = "$vu" ] && echo oui || echo non
}

CMD=${1:-aide}
case "$CMD" in

deployer)
  H=$(hote)
  echo "── 1/7 Espace de noms et réseau (les pods naîtront déjà protégés)"
  kubectl apply -f "$HERE/../platform/03-modele/00-namespace.yaml" >/dev/null || exit 1
  kubectl apply -f "$DIR/00-reseau.yaml" || exit 1

  echo "── 2/7 Secrets (générés ici, jamais affichés)"
  if kubectl -n $NS get secret litellm >/dev/null 2>&1; then echo "  ↺ secret litellm déjà présent (conservé)"
  else
    { echo "master-key=sk-$(openssl rand -hex 24)"; echo "salt-key=$(openssl rand -hex 24)"; echo "postgres-password=$(openssl rand -hex 24)"; } \
      | kubectl -n $NS create secret generic litellm --from-env-file=/dev/stdin >/dev/null && echo "  ✅ secret litellm créé"
  fi

  if kubectl -n $NS get secret etat >/dev/null 2>&1; then echo "  ↺ secret etat déjà présent (conservé)"
  else { echo "openwebui-db-password=$(openssl rand -hex 24)"; echo "redis-password=$(openssl rand -hex 24)"; echo "postgres-admin-password=$(openssl rand -hex 24)"; } \
      | kubectl -n $NS create secret generic etat --from-env-file=/dev/stdin >/dev/null && echo "  ✅ secret etat créé (base d'Open WebUI, Redis, administration PostgreSQL)"; fi
  # Clé ajoutée après coup, complétée si elle manque. printf est interne au shell : rien dans ps.
  if ! kubectl -n $NS get secret etat -o jsonpath='{.data.postgres-admin-password}' 2>/dev/null | grep -q .; then
    printf '{"data":{"postgres-admin-password":"%s"}}' "$(openssl rand -hex 24 | tr -d '\n' | base64 -w0)" \
      | kubectl -n $NS patch secret etat --type merge --patch-file /dev/stdin >/dev/null && echo "  ✅ mot de passe d'administration PostgreSQL ajouté (secret etat)"
  fi
  if ! kubectl -n $NS get secret litellm -o jsonpath='{.data.redis-password}' 2>/dev/null | grep -q .; then
    printf '{"data":{"redis-password":"%s"}}' "$(openssl rand -hex 24 | tr -d '\n' | base64 -w0)" \
      | kubectl -n $NS patch secret litellm --type merge --patch-file /dev/stdin >/dev/null && echo "  ✅ mot de passe du Redis de LiteLLM ajouté (secret litellm)"
  fi
  CLE_NEUVE=0; assurer_secret_webui; case $? in 0) ;; 10) CLE_NEUVE=1 ;; *) exit 1 ;; esac

  echo "── 3/7 L'état (PostgreSQL + pgvector, Redis) et le modèle d'embeddings"
  PG_AVANT=$(kubectl -n $NS get pod -l app=postgres -o jsonpath='{.items[0].metadata.uid}' 2>/dev/null)
  kubectl apply -f "$DIR/10-postgres.yaml" -f "$DIR/15-redis.yaml" -f "$DIR/16-redis-litellm.yaml" -f "$DIR/20-embeddings.yaml" || exit 1
  attendre postgres 240s || exit 1
  PG_APRES=$(kubectl -n $NS get pod -l app=postgres --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.uid}' 2>/dev/null)
  BASE_NEUVE=0; [ -n "$PG_AVANT" ] && [ "$PG_AVANT" != "$PG_APRES" ] && BASE_NEUVE=1   # nouveau pod postgres = base vide (pas de volume)
  attendre redis 120s || exit 1
  attendre redis-litellm 120s || exit 1
  attendre embeddings 420s || exit 1

  echo "── 4/7 LiteLLM (la porte d'entrée de l'API)"
  CONF=$(sha256sum "$DIR/30-litellm.yaml" | cut -c1-16)
  sed "s|__CONFIG_SHA__|$CONF|" "$DIR/30-litellm.yaml" | kubectl apply -f - || exit 1
  if [ "$BASE_NEUVE" = 1 ]; then   # LiteLLM ne crée son schéma qu'au démarrage
    echo "  ↻ la base a été recréée : redémarrage progressif de LiteLLM pour qu'il recrée son schéma"
    kubectl -n $NS rollout restart deploy/litellm >/dev/null
  fi
  attendre litellm 420s || exit 1

  echo "── 5/7 Clés virtuelles du chat (limitées en débit, en simultanéité, aux modèles utiles)"
  ouvrir_admin || exit 1
  attendre_cles || exit 1

  echo "── 6/7 Open WebUI (le chatbot) et le service « invité » (arrivée directe sur le chat)"
  # Incident : sur une base neuve, Open WebUI fait admin le premier compte créé. Le service invité était resté ouvert
  # pendant le redémarrage, et un invité est passé admin. D'où trois verrous : invité suspendu tant que l'admin n'existe pas,
  # refus côté invité sur une base sans admin, et le réconciliateur rétrograde tout admin inattendu.
  if [ "$BASE_NEUVE" = 1 ]; then
    echo "  ⏸ base neuve : service invité suspendu jusqu'à la création de l'administrateur"
    kubectl -n $NS scale deploy/invite --replicas=0 >/dev/null 2>&1 || true
  fi
  MODE_ACTUEL=$(inscription); [ "$MODE_ACTUEL" = true ] || MODE_ACTUEL=false     # garde le mode public/privé en cours
  rendre_webui "$MODE_ACTUEL" | kubectl apply -f - || exit 1
  # Open WebUI ne lit sa clé et ne crée ses tables qu'au démarrage
  { [ "$CLE_NEUVE" = 1 ] || [ "$BASE_NEUVE" = 1 ]; } && kubectl -n $NS rollout restart deploy/open-webui >/dev/null
  attendre open-webui 600s || exit 1
  attendre_admin_unique || exit 1
  INVITE_SHA=$(sha256sum "$DIR/45-invite.yaml" | cut -c1-16)
  sed "s|__INVITE_SHA__|$INVITE_SHA|" "$DIR/45-invite.yaml" | kubectl apply -f - >/dev/null || exit 1
  [ -n "$H" ] && { attendre_inscription "$MODE_ACTUEL" || exit 1; }
  attendre invite 180s || exit 1

  echo "── 7/7 Routes publiques"
  if [ -z "$H" ]; then echo "  ⚠ pas de passerelle (bash scripts/k2.sh passerelle) : routes non créées"
  else rendre_routes "$H" | kubectl apply -f - || exit 1
       echo "  ✅ https://$H/  (chatbot)   https://$H/v1  (API, clé requise)"
       if kubectl -n edge get httproute bonjour >/dev/null 2>&1; then
         echo "  ⚠ la page de test « bonjour » (espace edge) occupe encore « / » : le chatbot ne s'affichera pas tant qu'elle existe."
         echo "    Retrait (espace edge : à lancer par vous) :  bash scripts/k2.sh bonjour-retirer"; fi
  fi
  echo; echo "Suite :  bash scripts/k4.sh tester   puis   bash scripts/k4.sh reseau"
  ;;

reinitialiser-chat)
  # Ordre imposé par l'incident ci-dessus. Les clés LiteLLM ne sont pas touchées.
  H=$(hote)
  echo "── 1/4 Service invité suspendu"
  kubectl -n $NS scale deploy/invite --replicas=0 >/dev/null && kubectl -n $NS wait --for=delete pod -l app=invite --timeout=90s >/dev/null 2>&1; echo "  ✅ aucun compte ne peut être créé"
  echo "── 2/4 Base du chat recréée, vide (les mots de passe ne passent pas en argument : ils ne changent pas)"
  kubectl -n $NS exec -i deploy/postgres -- psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q <<'EOSQL' || exit 1
DROP DATABASE IF EXISTS openwebui WITH (FORCE);
CREATE DATABASE openwebui OWNER openwebui;
REVOKE CONNECT, TEMPORARY ON DATABASE openwebui FROM PUBLIC;
\connect openwebui
CREATE EXTENSION IF NOT EXISTS vector;
EOSQL
  echo "  ✅ base openwebui vide (propriétaire : openwebui, extension pgvector)"
  echo "── 3/4 Open WebUI recréé : il crée l'administrateur au démarrage"
  MODE_ACTUEL=$(inscription); [ "$MODE_ACTUEL" = true ] || MODE_ACTUEL=false
  rendre_webui "$MODE_ACTUEL" | kubectl apply -f - >/dev/null || exit 1
  kubectl -n $NS rollout restart deploy/open-webui >/dev/null; attendre open-webui 600s || exit 1
  attendre_admin_unique || exit 1
  echo "── 4/4 Service invité rouvert"
  INVITE_SHA=$(sha256sum "$DIR/45-invite.yaml" | cut -c1-16)
  sed "s|__INVITE_SHA__|$INVITE_SHA|" "$DIR/45-invite.yaml" | kubectl apply -f - >/dev/null || exit 1
  attendre invite 180s || exit 1
  [ -n "$H" ] && { attendre_inscription "$MODE_ACTUEL" || exit 1; }
  ;;

etat)
  H=$(hote)
  echo "── Pods"; kubectl -n $NS get pods -o wide --no-headers | awk '{printf "  %-34s %-6s %-9s redémarrages=%-3s nœud=%s\n",$1,$2,$3,$4,$7}'
  echo "── Routes"; kubectl -n $NS get httproute --no-headers 2>/dev/null | sed 's/^/  /'
  echo "── Certificat"; kubectl -n edge get certificate tls-public -o jsonpath='  prêt={.status.conditions[0].status}  émetteur={.spec.issuerRef.name}  expire={.status.notAfter}{"\n"}' 2>/dev/null
  echo "── NetworkPolicy"; kubectl -n $NS get networkpolicy --no-headers | awk '{print "  "$1}'
  echo "── Inscription des visiteurs : $( [ "$(inscription)" = true ] && echo 'OUVERTE (mode public)' || echo 'fermée (mode privé)' )"
  echo "── Protection de la passerelle : $(kubectl -n $NS get backendtrafficpolicy --no-headers 2>/dev/null | awk '{print $1}' | tr '\n' ' ')"
  echo "── Adresse : https://${H:-?}/"
  ;;

public)
  H=$(hote); [ -n "$H" ] || { echo "Pas de passerelle."; exit 1; }
  echo "── Vérifications AVANT d'ouvrir l'inscription au monde"
  PB=0
  ISS=$(kubectl -n edge get certificate tls-public -o jsonpath='{.spec.issuerRef.name}' 2>/dev/null)
  if [ "$ISS" = letsencrypt-prod ]; then echo "  ✅ vrai certificat (letsencrypt-prod)"
  else echo "  ❌ certificat « $ISS » : le navigateur afficherait un avertissement.  → bash scripts/k2.sh passerelle prod"; PB=1; fi
  if kubectl -n edge get httproute bonjour >/dev/null 2>&1; then echo "  ❌ la page « bonjour » occupe encore « / ».  → bash scripts/k2.sh bonjour-retirer"; PB=1
  else echo "  ✅ « / » est bien au chatbot"; fi
  for r in api chatbot redirection-https; do kubectl -n $NS get httproute $r >/dev/null 2>&1 || { echo "  ❌ route $r absente (bash scripts/k4.sh ouvrir)"; PB=1; }; done
  echo "── Mesure : la passerelle voit-elle la vraie adresse des visiteurs ?"
  VISIBLE=$(ip_visible)
  if [ "$VISIBLE" = oui ]; then echo "  ✅ oui : limites PAR VISITEUR possibles"; FICHIER=71-protection-par-ip.yaml
  else echo "  ⚠ non : la passerelle ne voit pas la vraie adresse (mesuré le 02/12 : celle du load balancer). Limites GLOBALES seulement : une limite par visiteur punirait tout le monde.  → voir docs/exposition-publique.md §2"; FICHIER=70-protection-globale.yaml; fi
  if [ $PB != 0 ] && [ "${K4_FORCE:-}" != 1 ]; then echo; echo "Ouverture REFUSÉE : corrigez les ❌ ci-dessus (ou K4_FORCE=1 pour passer outre, déconseillé)."; exit 1; fi
  echo "── Application de la protection ($FICHIER) puis ouverture de l'inscription"
  kubectl apply -f "$DIR/$FICHIER" || exit 1
  rendre_webui true | kubectl apply -f - || exit 1
  attendre open-webui 300s || exit 1
  attendre_inscription true || exit 1
  echo; echo "✅ Mode PUBLIC : https://$H/  (inscription ouverte, rôle « utilisateur », bandeau d'avertissement, limites actives)"
  echo "   Interrupteur d'urgence : bash scripts/k4.sh fermer   (le lien ne répond plus)   |   bash scripts/k4.sh prive   (referme l'inscription)"
  ;;

prive)
  rendre_webui false | kubectl apply -f - || exit 1
  attendre open-webui 300s && attendre_inscription false && echo "Mode PRIVÉ : l'inscription est fermée (les comptes existants continuent de fonctionner)."
  ;;

tester)
  H=$(hote); [ -n "$H" ] || { echo "Pas de passerelle."; exit 1; }
  ISS=$(kubectl -n edge get certificate tls-public -o jsonpath='{.spec.issuerRef.name}' 2>/dev/null)
  INSEC=1; [ "$ISS" = letsencrypt-prod ] && INSEC=0
  [ $INSEC = 1 ] && echo "ℹ certificat « $ISS » : la vérification TLS est désactivée pour ces essais (non fiable pour le navigateur)."
  ouvrir_admin || exit 1
  WEB_URL=""; PFW=""
  # Admin et documents par tunnel (fermés au public), le reste par l'adresse publique.
  kubectl -n $NS port-forward svc/open-webui 18081:8080 >/dev/null 2>&1 & PFW=$!
  trap '[ -n "$PFA" ] && kill $PFA 2>/dev/null; [ -n "$PFW" ] && kill $PFW 2>/dev/null' EXIT
  sleep 3; WEB_URL=http://127.0.0.1:18081
  K4_WEBUI_URL="$WEB_URL" K4_SIGNUP="$(inscription)" \
  K4_PUBLIC="https://$H" K4_INSECURE=$INSEC K4_ADMIN="$ADMIN_URL" K4_WEBUI_EMAIL="$WEBUI_EMAIL" \
  LITELLM_KEY="$(valeur_secret litellm master-key)" K4_WEBUI_PASSWORD="$(valeur_secret open-webui admin-password)" \
    python3 -I "$HERE/k4-tests.py"
  ;;

reseau)
  echo "── Espace jetable « np-test » : un pod intrus (sans aucune règle) et un témoin"
  kubectl wait --for=delete ns/np-test --timeout=180s >/dev/null 2>&1   # un essai précédent peut encore être en train de le supprimer
  kubectl apply -f "$DIR/60-test-reseau.yaml" >/dev/null || exit 1
  kubectl -n np-test wait --for=condition=Ready pod/intrus pod/temoin --timeout=240s >/dev/null || { echo "❌ pods de test non prêts"; exit 1; }
  OK=0; KO=0
  verdict() { # $1 libellé, $2 attendu, $3 obtenu
    if [ "$2" = "$3" ]; then OK=$((OK+1)); printf '  ✅ %-66s %s\n' "$1" "$3"; else KO=$((KO+1)); printf '  ❌ %-66s attendu=%s obtenu=%s\n' "$1" "$2" "$3"; fi; }
  curl_intrus() { # $1 URL ; curl sort en 28 (délai) quand la politique jette les paquets
    kubectl -n np-test exec intrus -- curl -s -m 5 -o /dev/null "$1" >/dev/null 2>&1; rc=$?
    case $rc in 28) echo bloqué ;; 6) echo dns ;; *) echo ouvert ;; esac; }
  tcp_depuis() { # $1 déploiement dans llm, $2 hôte, $3 port
    kubectl -n $NS exec "deploy/$1" -- python3 -c "import socket,sys
s=socket.socket(); s.settimeout(5)
try: s.connect((sys.argv[1], int(sys.argv[2]))); print('ouvert')
except socket.gaierror: print('dns')
except Exception: print('bloqué')" "$2" "$3" 2>/dev/null | tail -1; }
  echo "── Depuis un pod d'un AUTRE espace (aucune règle de son côté) :"
  verdict "contrôle : intrus → temoin (même espace, sans politique)"      ouvert  "$(curl_intrus http://temoin.np-test.svc.cluster.local:8080/)"
  verdict "intrus → modèle de chat (llama-4b:8080)"                        bloqué  "$(curl_intrus http://llama-4b.llm.svc.cluster.local:8080/health)"
  verdict "intrus → embeddings (:8080)"                                    bloqué  "$(curl_intrus http://embeddings.llm.svc.cluster.local:8080/health)"
  verdict "intrus → LiteLLM (:4000)"                                       bloqué  "$(curl_intrus http://litellm.llm.svc.cluster.local:4000/health/liveliness)"
  verdict "intrus → Open WebUI (:8080)"                                    bloqué  "$(curl_intrus http://open-webui.llm.svc.cluster.local:8080/health)"
  verdict "intrus → PostgreSQL (:5432)"                                    bloqué  "$(curl_intrus telnet://postgres.llm.svc.cluster.local:5432)"
  verdict "intrus → Redis (:6379)"                                         bloqué  "$(curl_intrus telnet://redis.llm.svc.cluster.local:6379)"
  verdict "intrus → Redis de LiteLLM (:6379)"                              bloqué  "$(curl_intrus telnet://redis-litellm.llm.svc.cluster.local:6379)"
  echo "── Entre pods de « llm » (chacun n'a que les flux utiles) :"
  verdict "Open WebUI → LiteLLM (flux légitime)"                           ouvert  "$(tcp_depuis open-webui litellm 4000)"
  verdict "Open WebUI → modèle de chat DIRECTEMENT (doit passer par LiteLLM)" bloqué "$(tcp_depuis open-webui llama-4b 8080)"
  verdict "Open WebUI → PostgreSQL (SA base « openwebui », flux légitime)"  ouvert  "$(tcp_depuis open-webui postgres 5432)"
  verdict "Open WebUI → Redis (coordination, flux légitime)"                ouvert  "$(tcp_depuis open-webui redis 6379)"
  verdict "LiteLLM → Redis du chat (ce n'est pas le sien)"                  bloqué  "$(tcp_depuis litellm redis 6379)"
  verdict "LiteLLM → son Redis (compteurs partagés, flux légitime)"         ouvert  "$(tcp_depuis litellm redis-litellm 6379)"
  verdict "Open WebUI → Redis de LiteLLM (ce n'est pas le sien)"            bloqué  "$(tcp_depuis open-webui redis-litellm 6379)"
  verdict "LiteLLM → PostgreSQL (flux légitime)"                           ouvert  "$(tcp_depuis litellm postgres 5432)"
  verdict "LiteLLM → modèle de chat (flux légitime)"                       ouvert  "$(tcp_depuis litellm llama-4b 8080)"
  verdict "LiteLLM → Internet (exfiltration impossible)"                   bloqué  "$(tcp_depuis litellm example.com 443)"
  verdict "Open WebUI → Internet (exfiltration impossible)"                bloqué  "$(tcp_depuis open-webui example.com 443)"
  verdict "PostgreSQL → Internet"                                          bloqué  "$(kubectl -n $NS exec deploy/postgres -- sh -c 'timeout 5 nc -z example.com 443 && echo ouvert || echo bloqué' 2>/dev/null | tail -1)"
  kubectl delete ns np-test --wait=false >/dev/null 2>&1
  echo; echo "Résultat : $OK conformes, $KO écarts.  (espace np-test supprimé)"
  [ $KO = 0 ]
  ;;

sans-coupure)
  H=$(hote); [ -n "$H" ] || { echo "Pas de passerelle."; exit 1; }
  STOP=$(mktemp -u)
  K9_PUBLIC="https://$H" K9_STOP="$STOP" python3 -I "$HERE/k9-sans-coupure.py" & PY=$!
  sleep 10
  echo "── Redémarrage progressif d'Open WebUI (kubectl rollout restart), visiteur connecté"
  T0=$(date +%s); kubectl -n $NS rollout restart deploy/open-webui >/dev/null
  kubectl -n $NS rollout status deploy/open-webui --timeout=600s >/dev/null && echo "  remplacement des 2 instances terminé en $(( $(date +%s) - T0 )) s"
  sleep 10; touch "$STOP"; wait $PY; R=$?; rm -f "$STOP"; exit $R
  ;;

routage)
  ouvrir_admin || exit 1
  K7_ADMIN="$ADMIN_URL" LITELLM_KEY="$(valeur_secret litellm master-key)" python3 -I "$HERE/k7-routage.py"
  ;;

cles)
  # Rotation : nouvelles valeurs, LiteLLM les enregistre (redémarrage une instance à la fois), Open WebUI les lit, puis les anciennes sont supprimées.
  ouvrir_admin || exit 1
  ANCIENNES=$(printf '{"keys":["%s","%s"]}' "$(valeur_secret open-webui api-key)" "$(valeur_secret open-webui embeddings-key)")
  for champ in api-key embeddings-key; do
    printf '{"data":{"%s":"%s"}}' "$champ" "$(printf 'sk-%s' "$(openssl rand -hex 24)" | base64 -w0)" | kubectl -n $NS patch secret open-webui --type merge --patch-file /dev/stdin >/dev/null || exit 1
  done
  echo "  ✅ deux nouvelles valeurs générées (non affichées)"
  kubectl -n $NS rollout restart deploy/litellm >/dev/null && attendre litellm 420s || exit 1
  attendre_cles || exit 1
  kubectl -n $NS rollout restart deploy/open-webui >/dev/null && attendre open-webui 600s || exit 1
  LITELLM_KEY="$(valeur_secret litellm master-key)" python3 -I "$HERE/litellm-api.py" "$ADMIN_URL" /key/delete >/dev/null <<<"$ANCIENNES" && echo "  ✅ anciennes clés supprimées"
  ;;

fermer)
  kubectl -n $NS delete httproute api chatbot redirection-https --ignore-not-found
  echo "Routes publiques retirées : le lien ne répond plus. Tout continue de tourner à l'intérieur.  Rouvrir : bash scripts/k4.sh ouvrir"
  ;;

ouvrir)
  H=$(hote); [ -n "$H" ] || { echo "Pas de passerelle."; exit 1; }
  rendre_routes "$H" | kubectl apply -f - && echo "Routes publiques remises : https://$H/"
  ;;

identifiants)
  H=$(hote)
  echo "Adresse du chatbot   : https://$H/"
  echo "Administrateur       : $WEBUI_EMAIL"
  echo "Mot de passe         : $(valeur_secret open-webui admin-password)"
  echo "Clé maître LiteLLM   : $(valeur_secret litellm master-key)   (administration : kubectl -n llm port-forward svc/litellm 4000:4000, puis http://127.0.0.1:4000/ui)"
  echo "⚠ Ne lancez pas cette commande devant une caméra ni dans une session partagée."
  ;;

retirer)
  H=$(hote)
  kubectl -n $NS delete httproute api chatbot redirection-https --ignore-not-found
  kubectl -n $NS delete deploy open-webui litellm postgres redis redis-litellm embeddings invite --ignore-not-found
  kubectl -n $NS delete svc open-webui litellm litellm-pods postgres redis redis-litellm embeddings invite --ignore-not-found
  kubectl -n $NS delete pdb open-webui litellm invite --ignore-not-found
  kubectl -n $NS delete configmap litellm-config litellm-cles invite-script open-webui-reconcile --ignore-not-found
  kubectl -n $NS delete secret open-webui litellm etat --ignore-not-found
  kubectl -n $NS delete networkpolicy --all
  kubectl -n $NS delete backendtrafficpolicy --all --ignore-not-found
  echo "K4 supprimé (le modèle de chat de K3 et l'espace « llm » restent)."
  ;;

*) echo "Commandes : deployer | reinitialiser-chat | etat | tester | reseau | routage | public | prive | cles | fermer | ouvrir | identifiants | retirer"; exit 2 ;;
esac
