# Serveur llama.cpp, gabarit rempli par scripts/k3.sh.
# L'init télécharge le modèle à une révision fixe et vérifie son sha256 : un fichier altéré bloque le démarrage.
apiVersion: apps/v1
kind: Deployment
metadata:
  name: llama-__NOM__
  namespace: llm
  labels:
    app: llama
    modele: __ALIAS__
spec:
  # Une copie par nœud (anti-affinité). À partir de 2, la mise à jour passe copie par copie sans toucher au repli.
  replicas: __REPLICAS__
  # maxSurge 0 : un nœud d'inférence n'a pas la place pour deux copies.
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 0
      maxUnavailable: 1
  selector:
    matchLabels:
      app: llama
      modele: __ALIAS__
  template:
    metadata:
      labels:
        app: llama
        modele: __ALIAS__
    spec:
      automountServiceAccountToken: false   # aucun besoin de l'API Kubernetes
      priorityClassName: "__PRIORITE__"     # vide pour le modèle principal ; « lab-secondaire » pour le petit, qui cède sa place si un nœud manque
      tolerations:                          # nœud perdu : pod remplacé après 30 s au lieu des 5 minutes par défaut
        - { key: node.kubernetes.io/not-ready, operator: Exists, effect: NoExecute, tolerationSeconds: 30 }
        - { key: node.kubernetes.io/unreachable, operator: Exists, effect: NoExecute, tolerationSeconds: 30 }
      # inference pour les modèles principaux, system pour un petit modèle qui tient dans la marge de la plateforme.
      nodeSelector:
        custom.kaas.infomaniak.cloud/workload: __POOL__
      # Chaque copie prend tout le CPU d'un nœud.
      affinity:
        podAntiAffinity:
          requiredDuringSchedulingIgnoredDuringExecution:
            - topologyKey: kubernetes.io/hostname
              labelSelector: { matchLabels: { app: llama, modele: __ALIAS__ } }
      terminationGracePeriodSeconds: 90     # 40 s d'attente (preStop) pour finir les réponses en cours, puis l'arrêt
      # L'image tourne en root par défaut : on impose un utilisateur pour passer restricted.
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
        fsGroup: 10001
        seccompProfile:
          type: RuntimeDefault
      initContainers:
        - name: telecharger-modele
          image: curlimages/curl@sha256:935d9100e9ba842cdb060de42472c7ca90cfe9a7c96e4dacb55e79e560b3ff40   # curl 8.17.0
          env:
            - name: MODEL_URL
              value: "__URL__"
            - name: MODEL_SHA256
              value: "__SHA__"
          command:
            - sh
            - -c
            - |
              set -eu
              echo "Téléchargement de $MODEL_URL"
              curl -fsSL --retry 5 --retry-delay 5 --retry-all-errors -o /models/model.gguf "$MODEL_URL"
              echo "Vérification de l'empreinte sha256"
              echo "$MODEL_SHA256  /models/model.gguf" | sha256sum -c -
              ls -l /models/model.gguf
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - { name: modeles, mountPath: /models }
          resources:
            requests: { cpu: 100m, memory: 128Mi }
            limits: { cpu: "1", memory: 256Mi }
      containers:
        - name: llama
          # server-v1.1.0, publiée le 26/11/2026.
          image: ghcr.io/ggml-org/llama.cpp@sha256:ce3817b50dae557848c3a5b7df6264f25b08792c9fc39d35b4e67e1d19b15b20
          args:
            - --model
            - /models/model.gguf
            - --alias
            - __ALIAS__
            - --host
            - 0.0.0.0
            - --port
            - "8080"
            - --ctx-size
            - "__CTX__"
            - --parallel
            - "__PARALLEL__"
            - --threads
            - "__THREADS__"
            - --jinja
            - --reasoning                # réflexion de Qwen3 coupée côté serveur ; --reasoning-budget 0 seul ne suffisait pas,
            - "off"                      # le modèle réfléchissait quand même dans sa réponse (vu en K4)
            - --reasoning-budget
            - "0"
            - --n-predict                # longueur par défaut seulement : un max_tokens envoyé par le client l'emporte (mesuré : 3 000 jetons
            - "1024"                     # obtenus). Le vrai plafond du chat est le filtre d'Open WebUI.
            - --metrics
            - --no-webui
            - --load-mode                # pas de mmap : à court de mémoire, le conteneur meurt au lieu de ramer en silence
            - none                       # (avec mmap : 0,12 jeton/s mesuré)
          ports:
            - name: http
              containerPort: 8080
          # À l'arrêt, le pod sort du Service tout de suite mais continue 40 s : les réponses déjà commencées se terminent.
          lifecycle:
            preStop: { sleep: { seconds: 40 } }
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - { name: modeles, mountPath: /models, readOnly: true }
            - { name: tmp, mountPath: /tmp }
          resources:
            requests: { cpu: "__CPU__", memory: __MEM_REQ__ }
            limits: { memory: __MEM_LIM__ }
          # Jusqu'à 5 min pour charger le modèle.
          startupProbe:
            httpGet: { path: /health, port: http }
            periodSeconds: 5
            failureThreshold: 60
          # /health répond 503 pendant le chargement.
          readinessProbe:
            httpGet: { path: /health, port: http }
            periodSeconds: 10
            timeoutSeconds: 5
            failureThreshold: 3
          # Tolérante : un serveur occupé à générer n'est pas mort.
          livenessProbe:
            httpGet: { path: /health, port: http }
            periodSeconds: 30
            timeoutSeconds: 10
            failureThreshold: 6
      volumes:
        - name: modeles
          emptyDir:
            sizeLimit: 6Gi
        - name: tmp
          emptyDir:
            sizeLimit: 256Mi
---
apiVersion: v1
kind: Service
metadata:
  name: llama-__NOM__
  namespace: llm
  labels:
    app: llama
    modele: __ALIAS__
spec:
  selector:
    app: llama
    modele: __ALIAS__
  ports:
    - name: http
      port: 8080
      targetPort: http
---
# Headless : le DNS donne chaque copie, Prometheus les scrape toutes sans droit sur l'API Kubernetes.
apiVersion: v1
kind: Service
metadata:
  name: llama-__NOM__-pods
  namespace: llm
  labels:
    app: llama
    modele: __ALIAS__
spec:
  clusterIP: None
  selector:
    app: llama
    modele: __ALIAS__
  ports:
    - name: http
      port: 8080
      targetPort: http
---
# Au plus une copie retirée à la fois par une maintenance de nœud (avec une seule copie, l'éviction reste permise).
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: llama-__NOM__
  namespace: llm
spec:
  maxUnavailable: 1
  selector:
    matchLabels:
      app: llama
      modele: __ALIAS__
