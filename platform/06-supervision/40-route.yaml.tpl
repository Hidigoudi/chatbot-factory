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
    # Fermés après la revue de sécurité : métriques internes de Grafana (version comprise), relais brut vers Prometheus
    # (config, cibles, requêtes libres), liens courts, playlists, instantanés. Le tableau n'en a pas besoin.
    - matches:
        - path: { type: PathPrefix, value: /status/metrics }
        - path: { type: PathPrefix, value: /status/api/datasources/proxy }
        - path: { type: PathPrefix, value: /status/api/short-urls }
        - path: { type: PathPrefix, value: /status/api/playlists }
        - path: { type: PathPrefix, value: /status/api/snapshots }
      filters:
        - type: ExtensionRef
          extensionRef: { group: gateway.envoyproxy.io, kind: HTTPRouteFilter, name: refus-public }
    - matches:
        - path: { type: PathPrefix, value: /status }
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
          limit: { requests: 3000, unit: Minute }     # un visiteur à 5 s fait ≈ 300 req/min
        - limit: { requests: 3000, unit: Minute }
  circuitBreaker:
    maxPendingRequests: 50
    maxParallelRequests: 100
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
