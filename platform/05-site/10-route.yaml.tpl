# /article est plus précis que le / du chat, il l'emporte.
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: article
  namespace: site
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: https }
  hostnames: ["__HOTE__"]
  rules:
    - matches:
        - path: { type: PathPrefix, value: /article }
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
      backendRefs:
        - { name: article, port: 8080 }
    # Sinon ces deux chemins tombent sur le chat.
    - matches:
        - path: { type: Exact, value: /robots.txt }
        - path: { type: Exact, value: /sitemap.xml }
      backendRefs:
        - { name: article, port: 8080 }
    # Feuille de style chargée par Open WebUI, servie par le site (voir 00-site.yaml).
    - matches:
        - path: { type: Exact, value: /static/custom.css }
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
      backendRefs:
        - { name: article, port: 8080 }
