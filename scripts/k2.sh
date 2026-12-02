#!/usr/bin/env bash
# K2 : entrée du cluster (Gateway API, Envoy Gateway), HTTPS par cert-manager, page de test « bonjour ».
#   bash scripts/k2.sh controleurs               installe Envoy Gateway et cert-manager (Helm, versions épinglées)
#   bash scripts/k2.sh passerelle [staging|prod] passerelle, load balancer, nom sslip.io, certificat, page de test
#   bash scripts/k2.sh etat
#   bash scripts/k2.sh bonjour-retirer           retire seulement la page de test, qui masque le chat de K4 sur « / »
#   bash scripts/k2.sh retirer                   supprime passerelle, certificat et page de test (libère le load balancer)
# Le load balancer est facturé (~0,025 €/h). staging par défaut : Let's Encrypt limite les vrais certificats.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DIR="$HERE/../platform/02-entree"
export KUBECONFIG=${KUBECONFIG:-$HOME/.kube/tuto-inference.yaml}
EG_VERSION=v1.10.0     # Envoy Gateway
CM_VERSION=v1.21.3     # cert-manager

kubectl get nodes >/dev/null 2>&1 || { echo "Le cluster ne répond pas (KUBECONFIG=$KUBECONFIG)."; exit 2; }
command -v helm >/dev/null || { echo "Helm est absent : sudo dnf install helm"; exit 2; }

CMD=${1:-aide}
case "$CMD" in

controleurs)
  echo "── 1/3 Espaces de noms et règles Pod Security"
  kubectl apply -f "$DIR/00-namespaces.yaml" || exit 1
  echo; echo "── 2/3 Envoy Gateway $EG_VERSION (apporte aussi les définitions de Gateway API)"
  helm upgrade --install envoy-gateway oci://docker.io/envoyproxy/gateway-helm --version "$EG_VERSION" \
    -n envoy-gateway-system -f "$DIR/values-envoy-gateway.yaml" --wait --timeout 5m || exit 1
  echo; echo "── 3/3 cert-manager $CM_VERSION (installé APRÈS Gateway API : il doit connaître ses définitions au démarrage)"
  helm upgrade --install cert-manager cert-manager --repo https://charts.jetstack.io --version "$CM_VERSION" \
    -n cert-manager -f "$DIR/values-cert-manager.yaml" --wait --timeout 5m || exit 1
  echo; echo "── Résultat"
  kubectl get pods -n envoy-gateway-system -o wide 2>&1 | awk '{print "  " $1, $3, $7}' | column -t
  kubectl get pods -n cert-manager -o wide 2>&1 | awk '{print "  " $1, $3, $7}' | column -t
  echo "  définitions Gateway API : $(kubectl get crd 2>/dev/null | grep -c gateway.networking.k8s.io)"
  echo; echo "Étape suivante : bash scripts/k2.sh passerelle"
  ;;

passerelle)
  MODE=${2:-staging}
  case "$MODE" in staging|prod) ;; *) echo "Mode inconnu : $MODE (staging ou prod)"; exit 2 ;; esac
  ISSUER="letsencrypt-$MODE"
  kubectl get crd gateways.gateway.networking.k8s.io >/dev/null 2>&1 || { echo "Gateway API absent : lancez d'abord  bash scripts/k2.sh controleurs"; exit 2; }
  echo "── 1/6 Classe de passerelle (Envoy) et passerelle publique"
  kubectl apply -f "$DIR/10-gatewayclass.yaml" || exit 1
  kubectl apply -f "$DIR/20-gateway.yaml" || exit 1
  echo; echo "── 2/6 Attente de l'adresse publique du load balancer (jusqu'à 8 minutes ; ~2 minutes attendues)"
  T0=$(date +%s); IP=""
  for _ in $(seq 1 96); do
    IP=$(kubectl -n edge get gateway public -o jsonpath='{.status.addresses[0].value}' 2>/dev/null)
    [ -n "$IP" ] && break
    printf '.'; sleep 5
  done
  echo
  [ -n "$IP" ] || { echo "❌ Pas d'adresse après 8 minutes. Voir : kubectl -n edge describe gateway public"; exit 1; }
  HOTE="${IP//./-}.sslip.io"
  echo "✅ Adresse $IP obtenue en $(( $(date +%s) - T0 )) s → nom : $HOTE"
  echo; echo "── 3/6 Émetteurs de certificats"
  kubectl apply -f "$DIR/30-issuers.yaml" || exit 1
  echo; echo "── 4/6 Certificat ($ISSUER) pour $HOTE"
  sed -e "s/__HOTE__/$HOTE/g" -e "s/__EMETTEUR__/$ISSUER/g" "$DIR/40-certificat.yaml.tpl" | kubectl apply -f - || exit 1
  echo; echo "── 5/6 Serveur de preuve et route"
  if kubectl -n llm get httproute chatbot >/dev/null 2>&1; then
    echo "  ↺ le chatbot (K4) occupe déjà « / » : la page de test « bonjour » n'est pas recréée."
  else
    sed -e "s/__HOTE__/$HOTE/g" "$DIR/50-bonjour.yaml.tpl" | kubectl apply -f - || exit 1
  fi
  echo; echo "── 6/6 Attente du certificat (jusqu'à 5 minutes)"
  if kubectl -n edge wait --for=condition=Ready certificate/tls-public --timeout=300s; then
    echo "✅ Certificat prêt."
  else
    echo "❌ Certificat non prêt. Diagnostic :"
    kubectl -n edge describe certificate tls-public | tail -15
    kubectl get challenges -A 2>&1 | head
    exit 1
  fi
  echo; echo "── Test depuis Internet (l'écouteur HTTPS met quelques secondes à charger le certificat : on réessaie jusqu'à 2 minutes)"
  CODE=000
  for _ in $(seq 1 24); do
    if [ "$MODE" = prod ]; then CODE=$(curl -sS -m 10 -o /dev/null -w '%{http_code}' "https://$HOTE/" 2>/dev/null)
    else CODE=$(curl -sSk -m 10 -o /dev/null -w '%{http_code}' "https://$HOTE/" 2>/dev/null); fi
    [ "$CODE" = 200 ] && break
    printf '.'; sleep 5
  done
  echo
  [ "$CODE" = 200 ] && echo "✅ https://$HOTE/ → HTTP 200" || echo "❌ https://$HOTE/ → HTTP $CODE (voir : bash scripts/k2.sh etat)"
  [ "$MODE" = staging ] && echo "  (certificat de TEST : le navigateur le refusera, c'est normal ; « curl -k » l'ignore)"
  echo "  émetteur du certificat : $(echo | timeout 20 openssl s_client -connect "$IP:443" -servername "$HOTE" 2>/dev/null | openssl x509 -noout -issuer 2>/dev/null)"
  echo; echo "Adresse : https://$HOTE/"
  ;;

etat)
  echo "── Service du load balancer"; kubectl -n envoy-gateway-system get svc 2>&1 | sed 's/^/  /'
  echo; echo "── Passerelle"; kubectl -n edge get gateway 2>&1 | sed 's/^/  /'
  echo; echo "── Écouteurs"; kubectl -n edge get gateway public -o jsonpath='{range .status.listeners[*]}  {.name}: {range .conditions[*]}{.type}={.status} {end}{"\n"}{end}' 2>&1
  echo; echo "── Certificat et défis"; kubectl -n edge get certificate 2>&1 | sed 's/^/  /'; kubectl get challenges -A 2>&1 | sed 's/^/  /'
  echo; echo "── Routes et pods"; kubectl -n edge get httproute,pods -o wide 2>&1 | sed 's/^/  /' | cut -c1-150
  ;;

bonjour-retirer)
  echo "── Retrait de la page de test « bonjour » (passerelle et certificat conservés)"
  kubectl -n edge delete httproute/bonjour deploy/bonjour svc/bonjour --ignore-not-found
  ;;

retirer)
  echo "── Suppression de la route, du serveur de preuve, du certificat et de la passerelle"
  kubectl -n edge delete httproute,deploy,svc --all --ignore-not-found
  kubectl -n edge delete certificate tls-public --ignore-not-found
  kubectl -n edge delete secret tls-public --ignore-not-found
  kubectl -n edge delete gateway public --ignore-not-found
  echo "Le load balancer est libéré avec la passerelle (~40 s). Les contrôleurs (Envoy Gateway, cert-manager) restent installés."
  echo "Pour tout désinstaller : helm uninstall cert-manager -n cert-manager ; helm uninstall envoy-gateway -n envoy-gateway-system"
  ;;

*)
  echo "Commandes : controleurs | passerelle [staging|prod] | etat | bonjour-retirer | retirer"; exit 2 ;;
esac
