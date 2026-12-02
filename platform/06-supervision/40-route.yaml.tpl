# K5 : route publique de la page de statut (Grafana seul, Prometheus n'a pas de route).
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: statut
  namespace: monitoring
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: https }
  hostnames: ["__HOTE__"]
  rules:
    # /status/ va droit au tableau versionné, sans paramètre hérité d'une ancienne URL.
    - matches:
        - path: { type: Exact, value: /status }
        - path: { type: Exact, value: /status/ }
      filters:
        - type: RequestRedirect
          requestRedirect:
            path: { type: ReplaceFullPath, replaceFullPath: /status/d/statut/etat-du-micro-lab-d-inference }
            statusCode: 302
    # Liste blanche, comme pour le chat. La seconde revue a montré qu'un anonyme pouvait ÉCRIRE dans Grafana par ses API
    # « /apis/… » (objets d'exemple, liens courts) : la fermeture de /api/short-urls ne suffisait pas. La page n'émet que deux
    # écritures (relevées dans un vrai navigateur) : les requêtes du tableau et l'évaluation des options d'affichage.
    - matches:
        - path: { type: Exact, value: /status/api/ds/query }
          method: POST
        - path: { type: Exact, value: /status/ofrep/v1/evaluate/flags }
          method: POST
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
              - { name: Referrer-Policy, value: same-origin }
      backendRefs:
        - { name: grafana, port: 3000 }
    # Lectures fermées : métriques internes et version de Grafana, relais vers Prometheus (requêtes libres, adresses des pods),
    # liens courts, playlists, instantanés, greffons, documentation d'API. Le tableau n'en a pas besoin.
    - matches:
        - path: { type: PathPrefix, value: /status/metrics }
        - path: { type: PathPrefix, value: /status/version }
        - path: { type: PathPrefix, value: /status/api/datasources }
        - path: { type: PathPrefix, value: /status/api/short-urls }
        - path: { type: PathPrefix, value: /status/api/playlists }
        - path: { type: PathPrefix, value: /status/api/snapshots }
        - path: { type: PathPrefix, value: /status/api/plugins }
        - path: { type: PathPrefix, value: /status/goto }
        - path: { type: PathPrefix, value: /status/swagger }
        - path: { type: PathPrefix, value: /status/openapi }
        - path: { type: PathPrefix, value: /status/apis/shorturl.grafana.app }
        - path: { type: PathPrefix, value: /status/apis/example.grafana.app }
      filters:
        - type: ExtensionRef
          extensionRef: { group: gateway.envoyproxy.io, kind: HTTPRouteFilter, name: refus-public }
    # Tout le reste, en lecture seulement : une écriture que rien ne nomme ne correspond à aucune règle (404).
    - matches:
        - path: { type: PathPrefix, value: /status }
          method: GET
        - path: { type: PathPrefix, value: /status }
          method: HEAD
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
              - { name: Referrer-Policy, value: same-origin }
      backendRefs:
        - { name: grafana, port: 3000 }
---
# Plafonds globaux : le load balancer masque l'adresse du visiteur (docs/exposition-publique.md). Les requêtes qui
# atteignent Prometheus ont leur propre règle, pour qu'un rechargement en boucle ne le sature pas.
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: BackendTrafficPolicy
metadata:
  name: protection-statut
  namespace: monitoring
spec:
  targetRefs:
    - { group: gateway.networking.k8s.io, kind: HTTPRoute, name: statut }
  rateLimit:
    local:
      rules:
        - clientSelectors:
            - path: { type: PathPrefix, value: /status/api/ds/query }
          limit: { requests: 6000, unit: Minute }     # mesuré : un visiteur émet 23 requêtes toutes les 5 s, soit ≈ 280 par minute
        - limit: { requests: 6000, unit: Minute }
  # Disjoncteur de la passerelle : à 100, quelques visiteurs simultanés suffisaient à le déclencher (même défaut que sur le chat).
  circuitBreaker:
    maxPendingRequests: 1024
    maxParallelRequests: 2048
---
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: HTTPRouteFilter
metadata:
  name: refus-public
  namespace: monitoring
spec:
  directResponse:
    contentType: application/json
    statusCode: 404
    body:
      type: Inline
      inline: '{"message": "Non disponible sur cette page publique."}'
