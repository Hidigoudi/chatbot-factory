# K5 : Prometheus, privé : seul Grafana l'interroge, pas de route publique. Gabarit rempli par scripts/k5.sh.
# Les alertes en cours se voient sur le tableau de bord (série ALERTS) ; pas d'Alertmanager ni de canal pour l'instant.
# Stockage en emptyDir, 48 h au plus, perdu si le pod est recréé. En vrai : volume persistant et seconde réplique.
apiVersion: v1
kind: ConfigMap
metadata:
  name: prometheus-config
  namespace: monitoring
data:
  prometheus.yml: |
    global:
      scrape_interval: 5s              # quasi temps réel ; sondes publiques à 10 s
      evaluation_interval: 10s
    rule_files:
      - /etc/prometheus/regles/*.yml

    scrape_configs:
      - job_name: prometheus
        static_configs:
          - targets: ["localhost:9090"]

      - job_name: llama
        static_configs:
          - targets: ["llama-0-6b.llm.svc.cluster.local:8080"]
            labels: { composant: modele-rapide, modele: qwen3-0.6b }
        # Le 4B a une copie par nœud : le service headless les donne toutes, sans droit sur l'API Kubernetes.
        dns_sd_configs:
          - names: ["llama-4b-pods.llm.svc.cluster.local"]
            type: A
            port: 8080
            refresh_interval: 15s
        relabel_configs:
          - source_labels: [__meta_dns_name]
            regex: llama-4b-pods\..*
            target_label: modele
            replacement: qwen3-4b
          - source_labels: [__meta_dns_name]
            regex: llama-4b-pods\..*
            target_label: composant
            replacement: modele-chat
      - job_name: embeddings
        static_configs:
          - targets: ["embeddings.llm.svc.cluster.local:8080"]
            labels: { composant: embeddings }

      # Vie privée : LiteLLM est déjà réglé pour ne pas produire d'étiquettes personnelles, ceci est le second verrou.
      # On jette la série entière plutôt que l'étiquette : retirer l'étiquette fusionnerait des séries et fausserait les chiffres.
      # Deux instances : le service sans tête renvoie l'adresse de chacune (par le Service ordinaire, on en mesurerait une au hasard).
      - job_name: litellm
        dns_sd_configs:
          - names: ["litellm-pods.llm.svc.cluster.local"]
            type: A
            port: 4000
            refresh_interval: 15s
        relabel_configs:
          - target_label: composant
            replacement: passerelle-api
        metric_relabel_configs:
          - source_labels: [__name__]
            regex: "litellm_(proxy_total_requests_metric|proxy_failed_requests_metric|request_total_latency_metric|llm_api_time_to_first_token_metric|input_tokens_metric|output_tokens_metric)(_total|_count|_sum|_bucket)?|litellm_in_flight_requests"
            action: keep
          - source_labels: [client_ip]
            regex: ".+"
            action: drop
          - source_labels: [user_email]
            regex: ".+"
            action: drop
          - source_labels: [user_agent]
            regex: ".+"
            action: drop
          - source_labels: [end_user]
            regex: ".+"
            action: drop
          - source_labels: [hashed_api_key]
            regex: ".+"
            action: drop
          - source_labels: [api_key_alias]
            regex: ".+"
            action: drop
          - source_labels: [user]
            regex: ".+"
            action: drop
          - source_labels: [team]
            regex: ".+"
            action: drop

      # Sondes par l'adresse publique en HTTPS, comme un visiteur : un pod Running ne suffit pas.
      - job_name: sondes-http
        scrape_interval: 10s
        metrics_path: /probe
        params: { module: [http_2xx] }
        static_configs:
          - targets: ["https://__HOTE_CHAT__/"]
            labels: { sonde: chatbot }
          - targets: ["https://__HOTE__/article/"]
            labels: { sonde: article }
          - targets: ["http://open-webui.llm.svc.cluster.local:8080/health"]
            labels: { sonde: chatbot-interne }
        relabel_configs: &sondes
          - source_labels: [__address__]
            target_label: __param_target
          - source_labels: [__param_target]
            target_label: instance
          - target_label: __address__
            replacement: blackbox.monitoring.svc.cluster.local:9115
      # Sans clé, 401 attendu : vivante et verrouillée.
      - job_name: sondes-api
        scrape_interval: 10s
        metrics_path: /probe
        params: { module: [http_401] }
        static_configs:
          - targets: ["https://__HOTE__/v1/models"]
            labels: { sonde: api }
        relabel_configs: *sondes
  regles.yml: |
    groups:
      - name: disponibilite
        rules:
          - alert: ChatbotInjoignable
            expr: probe_success{sonde="chatbot"} == 0
            for: 2m
            labels: { gravite: critique }
            annotations: { resume: "Le chatbot ne répond plus depuis l'adresse publique." }
          - alert: ApiInjoignable
            expr: probe_success{sonde="api"} == 0
            for: 2m
            labels: { gravite: critique }
            annotations: { resume: "L'API ne répond pas (elle devrait répondre 401 sans clé)." }
          - alert: ArticleInjoignable
            expr: probe_success{sonde="article"} == 0
            for: 2m
            labels: { gravite: majeure }
            annotations: { resume: "L'article ne répond plus." }
          # Les copies du 4B et les instances de LiteLLM sont découvertes par DNS : une copie arrêtée DISPARAÎT de la liste au lieu
          # de passer à 0. On compte donc ce qui répond, au lieu d'attendre un « up == 0 » qui ne viendrait jamais.
          - alert: ModelePrincipalHorsLigne
            expr: absent(up{job="llama", modele="qwen3-4b"} == 1)
            for: 2m
            labels: { gravite: critique }
            annotations: { resume: "Plus aucune copie du modèle principal ne répond : le petit modèle assure seul le repli." }
          - alert: CopieDuModelePrincipalManquante
            expr: count(up{job="llama", modele="qwen3-4b"} == 1) < 2
            for: 5m
            labels: { gravite: majeure }
            annotations: { resume: "Une seule copie du modèle principal répond : capacité divisée par deux, plus de marge en cas de panne." }
          - alert: ModeleRapideHorsLigne
            expr: up{job="llama", modele="qwen3-0.6b"} == 0 or absent(up{job="llama", modele="qwen3-0.6b"})
            for: 2m
            labels: { gravite: majeure }
            annotations: { resume: "Le petit modèle ne répond plus : le 4B prend aussi les messages courts, et il n'y a plus de repli." }
          - alert: EmbeddingsHorsLigne
            expr: up{job="embeddings"} == 0
            for: 2m
            labels: { gravite: majeure }
            annotations: { resume: "Le modèle d'embeddings est arrêté : la recherche dans les documents ne fonctionne plus." }
          - alert: PasserelleApiHorsLigne
            expr: absent(up{job="litellm"} == 1)
            for: 2m
            labels: { gravite: critique }
            annotations: { resume: "Aucune instance de LiteLLM ne répond : plus de chat, plus d'API." }
          - alert: InstanceDeLaPasserelleApiManquante
            expr: count(up{job="litellm"} == 1) < 2
            for: 5m
            labels: { gravite: majeure }
            annotations: { resume: "Une seule instance de LiteLLM répond : plus de marge en cas de panne." }
      - name: capacite
        rules:
          - alert: FileDAttenteDuModele
            expr: llamacpp:requests_deferred > 4
            for: 5m
            labels: { gravite: majeure }
            annotations: { resume: "Plus de 4 requêtes attendent un emplacement depuis 5 minutes : le modèle est saturé." }
          - alert: VitesseDeGenerationEffondree
            expr: llamacpp:predicted_tokens_seconds > 0 and llamacpp:predicted_tokens_seconds < 3
            for: 2m
            labels: { gravite: majeure }
            annotations: { resume: "Un modèle génère moins de 3 jetons/s (manque de mémoire ? de CPU ?) : la réponse sera interminable." }
          - alert: BeaucoupDeRefusDeQuota
            expr: sum(rate(litellm_proxy_total_requests_metric_total{status_code="429"}[5m])) > 0.5
            for: 5m
            labels: { gravite: information }
            annotations: { resume: "Plus d'un refus de quota (429) toutes les 2 secondes depuis 5 minutes : usage intense ou abus." }
      - name: securite
        rules:
          - alert: CertificatBientotExpire
            expr: (probe_ssl_earliest_cert_expiry{sonde="chatbot"} - time()) / 86400 < 14
            for: 10m
            labels: { gravite: majeure }
            annotations: { resume: "Le certificat HTTPS expire dans moins de 14 jours." }
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: prometheus
  namespace: monitoring
  labels: { app: prometheus }
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels: { app: prometheus }
  template:
    metadata:
      labels: { app: prometheus }
      annotations:
        configuration/sha256: "__CONFIG_SHA__"
    spec:
      automountServiceAccountToken: false     # cibles en dur, pas de découverte par l'API
      nodeSelector:
        custom.kaas.infomaniak.cloud/workload: system
      securityContext:
        runAsNonRoot: true
        runAsUser: 65534
        runAsGroup: 65534
        fsGroup: 65534
        seccompProfile: { type: RuntimeDefault }
      containers:
        - name: prometheus
          # v3.16.0, publiée le 05/11/2026.
          image: quay.io/prometheus/prometheus@sha256:9332054523223e2ddc18d8101799d54a4a8d823b030c53216f063a6c117773cd
          args:
            - --config.file=/etc/prometheus/prometheus.yml
            - --storage.tsdb.path=/prometheus
            - --storage.tsdb.retention.time=48h
            - --storage.tsdb.retention.size=1GB
            - --query.timeout=15s              # un visiteur peut lancer des requêtes via l'API de Grafana
            - --query.max-samples=5000000
            - --query.max-concurrency=4
          ports:
            - { name: http, containerPort: 9090 }
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: { drop: ["ALL"] }
          volumeMounts:
            - { name: config, mountPath: /etc/prometheus/prometheus.yml, subPath: prometheus.yml, readOnly: true }
            - { name: config, mountPath: /etc/prometheus/regles/regles.yml, subPath: regles.yml, readOnly: true }
            - { name: donnees, mountPath: /prometheus }
          resources:
            requests: { cpu: 100m, memory: 256Mi }
            limits: { memory: 768Mi }
          readinessProbe:
            httpGet: { path: /-/ready, port: http }
            periodSeconds: 10
          livenessProbe:
            httpGet: { path: /-/healthy, port: http }
            periodSeconds: 30
            failureThreshold: 4
      volumes:
        - { name: config, configMap: { name: prometheus-config } }
        - { name: donnees, emptyDir: { sizeLimit: 1500Mi } }
---
apiVersion: v1
kind: Service
metadata:
  name: prometheus
  namespace: monitoring
  labels: { app: prometheus }
spec:
  selector: { app: prometheus }
  ports:
    - { name: http, port: 9090, targetPort: http }
