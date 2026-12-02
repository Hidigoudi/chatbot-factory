# K4 : routes publiques. /v1/... vers LiteLLM (clé virtuelle), le reste vers le chat, http redirigé vers https.
# Rien vers l'admin de LiteLLM (/key/...), Prometheus, les modèles ou la base : kubectl port-forward seulement.
# Routes dans « llm », attachées à la passerelle « public » de « edge » : chaque équipe gère ses routes sans toucher à l'entrée.
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: api
  namespace: llm
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: https }
  hostnames: ["__HOTE__"]
  rules:
    # Seulement ce dont un client a besoin. Le reste de /v1 (fichiers, batches, assistants, fine-tuning...) n'est pas routé :
    # moins de surface, moins de risques de mauvaise configuration.
    - matches:
        - path: { type: Exact, value: /v1/chat/completions }
        - path: { type: Exact, value: /v1/completions }
        - path: { type: Exact, value: /v1/embeddings }
        - path: { type: PathPrefix, value: /v1/models }
      timeouts:
        request: 600s                # un streaming sur CPU peut durer plusieurs minutes
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
            # En-têtes du moteur relayés par LiteLLM (llm_provider-*) : rien d'utile au client. Ses propres x-litellm-* sont
            # coupés à la source (include_litellm_headers: false dans 30-litellm.yaml).
            remove: [llm_provider-content-type, llm_provider-keep-alive, llm_provider-server, llm_provider-transfer-encoding, llm_provider-x-accel-buffering, x-process-time]
      backendRefs:
        - { name: litellm, port: 4000 }
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: chatbot
  namespace: llm
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: https }
  hostnames: ["__HOTE__"]
  rules:
    # « / » exact : service invité (compte jetable, ou page du chat si la session est valable).
    - matches:
        - path: { type: Exact, value: / }
        - path: { type: Exact, value: /auth }       # /auth sans session : nouvelle session invité (« /auth?connexion » donne la vraie page)
      timeouts:
        request: 60s
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
              - { name: Referrer-Policy, value: same-origin }
              - { name: X-Frame-Options, value: SAMEORIGIN }
              - { name: Content-Security-Policy, value: "frame-ancestors 'self'; base-uri 'self'; object-src 'none'" }
      backendRefs:
        - { name: invite, port: 8081 }
    # Inscription directe refusée (403 par le service invité) : seul le service invité crée des comptes.
    - matches:
        - path: { type: PathPrefix, value: /api/v1/auths/signup }
        # Connexion par mot de passe fermée au public : rien à deviner. L'admin passe par un tunnel.
        - path: { type: PathPrefix, value: /api/v1/auths/signin }
      backendRefs:
        - { name: invite, port: 8081 }
    # Fichiers, documents et pages web : fermés au public. La permission d'Open WebUI ne couvre que l'interface, pas l'API :
    # sans ce blocage, un invité chargerait les embeddings et ferait télécharger des pages au serveur.
    - matches:
        - path: { type: PathPrefix, value: /api/v1/files }
          method: POST
        - path: { type: PathPrefix, value: /api/v1/retrieval/process }
          method: POST
      backendRefs:
        - { name: invite, port: 8081 }
    # Revue de sécurité du 02/12, refus direct par la passerelle : recherche et liste des utilisateurs (exposaient l'admin et
    # l'activité des visiteurs), modification de profil (redirection ouverte via l'image de profil), audio, et deux chemins
    # de chat qui contournaient le plafond de messages.
    - matches:
        - path: { type: PathPrefix, value: /api/v1/users/search }
        - path: { type: Exact, value: /api/v1/users }
        - path: { type: Exact, value: /api/v1/users/ }
        - path: { type: PathPrefix, value: /api/v1/auths/update/profile }
        - path: { type: PathPrefix, value: /api/v1/audio }
        - path: { type: PathPrefix, value: /api/v1/chat/completions }
        - path: { type: PathPrefix, value: /openai/ }
          method: POST
        # Écritures en base sans passer par le modèle (dossiers, notes, canaux, évaluations qui copient la conversation).
        # Aussi coupées dans Open WebUI : double verrou.
        - path: { type: PathPrefix, value: /api/v1/folders }
          method: POST
        - path: { type: PathPrefix, value: /api/v1/notes }
          method: POST
        - path: { type: PathPrefix, value: /api/v1/channels }
          method: POST
        - path: { type: PathPrefix, value: /api/v1/evaluations }
          method: POST
        # Audit du 02/12 : la liste des fonctions donne l'identifiant de l'administrateur (auteur du filtre), et
        # /users/<id>/info donnait son e-mail, son rôle et sa dernière activité. On ferme la seconde, que l'interface d'un invité
        # n'appelle jamais. Pas la première : refusée, l'interface n'envoyait plus aucun message (vu dans un navigateur ; environ
        # cinq minutes en production avant l'annulation). Les avatars (/users/<id>/profile/image) restent ouverts.
        - path: { type: RegularExpression, value: "/api/v1/users/[0-9a-fA-F-]{36}/(info|active)/?" }
      filters:
        - type: ExtensionRef
          extensionRef: { group: gateway.envoyproxy.io, kind: HTTPRouteFilter, name: refus-public }
    # Liste blanche des écritures. En observant un vrai navigateur (arrivée, message, réponse), le chat n'écrit que deux choses :
    # le message et le fuseau horaire (route à part, plus bas). On y ajoute la fin de réponse et « arrêter la génération ».
    - matches:
        - path: { type: Exact, value: /api/chat/completions }
          method: POST
        - path: { type: Exact, value: /api/chat/completed }
          method: POST
        - path: { type: PathPrefix, value: /api/tasks }
          method: POST
      timeouts:
        request: 600s
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
              - { name: Referrer-Policy, value: same-origin }
            # Le chat relaie les en-têtes de LiteLLM sur les appels directs en streaming : ceux du moteur ne sortent pas.
            remove: [llm_provider-content-type, llm_provider-keep-alive, llm_provider-server, llm_provider-transfer-encoding, llm_provider-x-accel-buffering, x-process-time]
      backendRefs:
        - { name: open-webui, port: 8080 }
    # Toute autre écriture est refusée par construction : la route générale plus bas n'accepte que GET et HEAD, donc une
    # écriture non listée ne correspond à aucune route (404). Ça ferme ce qu'une liste noire laissait passer : réglages de
    # plusieurs Mo en base, calcul d'embeddings (/api/embeddings), chat sans plafond par les API compatibles Anthropic.
    # Un premier essai (« refuser POST /api ») était accepté par la passerelle mais sans effet ; ce montage ne dépend d'aucune priorité.
    - matches:
        - path: { type: PathPrefix, value: /ollama }
      filters:
        - type: ExtensionRef
          extensionRef: { group: gateway.envoyproxy.io, kind: HTTPRouteFilter, name: refus-public }
    # Tout le reste, en lecture seule : fichiers de l'interface, lectures d'API, ouverture du websocket.
    - matches:
        - path: { type: PathPrefix, value: / }
          method: GET
        - path: { type: PathPrefix, value: / }
          method: HEAD
      timeouts:
        request: 600s
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
              - { name: Referrer-Policy, value: same-origin }
              - { name: X-Frame-Options, value: SAMEORIGIN }          # anti-clickjacking
              # CSP minimale : l'interface a besoin de scripts et styles inline, on ne restreint que ce qui ne la casse pas.
              - { name: Content-Security-Policy, value: "frame-ancestors 'self'; base-uri 'self'; object-src 'none'" }
            remove: [x-process-time]
      backendRefs:
        - { name: open-webui, port: 8080 }
---
# Le fuseau horaire, seule écriture du chat hors message : sur sa propre route, pour lui donner une limite de taille à sa
# mesure (1 Kio, voir protection-fuseau dans 70-protection-globale.yaml). Dans la liste blanche générale, il acceptait 256 Kio,
# stockés tels quels sur le compte (audit du 02/12). Le navigateur envoie {"timezone": "Europe/Paris"} : une trentaine d'octets.
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: chatbot-fuseau
  namespace: llm
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: https }
  hostnames: ["__HOTE__"]
  rules:
    - matches:
        - path: { type: Exact, value: /api/v1/auths/update/timezone }
          method: POST
      timeouts:
        request: 15s
      filters:
        - type: ResponseHeaderModifier
          responseHeaderModifier:
            set:
              - { name: Strict-Transport-Security, value: "max-age=31536000" }
              - { name: X-Content-Type-Options, value: nosniff }
            remove: [x-process-time]
      backendRefs:
        - { name: open-webui, port: 8080 }
---
# Websockets du chat (socket.io) sur une route à part : la route principale plafonne la taille des requêtes en mode buffer
# (70-protection-globale.yaml), et ce mode coupe les websockets. /ws est plus précis que « / », c'est donc cette route qui gagne.
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: chatbot-websocket
  namespace: llm
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: https }
  hostnames: ["__HOTE__"]
  rules:
    - matches:
        - path: { type: PathPrefix, value: /ws }
      timeouts:
        request: 0s                 # pas de limite : la connexion dure tant que la page est ouverte
      backendRefs:
        - { name: open-webui, port: 8080 }
---
# Redirection http vers https. Le défi HTTP-01 de cert-manager a sa propre route, plus précise, qui gagne.
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: redirection-https
  namespace: llm
spec:
  parentRefs:
    - { name: public, namespace: edge, sectionName: http }
  hostnames: ["__HOTE__"]
  rules:
    - filters:
        - type: RequestRedirect
          requestRedirect: { scheme: https, statusCode: 301 }
