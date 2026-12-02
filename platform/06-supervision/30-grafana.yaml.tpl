# K5 : Grafana public sous /status/, en lecture seule pour de vrai. Pièges rencontrés :
# - masquer le formulaire de connexion ne ferme rien, l'API accepte encore le Basic auth : coupé aussi ;
# - un Viewer anonyme peut interroger la source de données par l'API : Prometheus ne contient donc rien de personnel
#   et coupe les requêtes lourdes ;
# - Explore permet n'importe quelle requête : désactivé. Tableaux et source de données viennent du provisioning, non modifiables.
# Mot de passe admin aléatoire, connu de personne : pour changer quoi que ce soit, on passe par le code.
apiVersion: v1
kind: ConfigMap
metadata:
  name: grafana-provisioning
  namespace: monitoring
data:
  datasource.yaml: |
    apiVersion: 1
    datasources:
      - name: Prometheus
        uid: prometheus
        type: prometheus
        access: proxy
        url: http://prometheus.monitoring.svc.cluster.local:9090
        isDefault: true
        editable: false
        jsonData:
          httpMethod: GET
          timeInterval: 5s
  dashboards.yaml: |
    apiVersion: 1
    providers:
      - name: statut
        type: file
        disableDeletion: true
        allowUiUpdates: false
        updateIntervalSeconds: 60
        options:
          path: /var/lib/grafana-dashboards
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: grafana
  namespace: monitoring
  labels: { app: grafana }
spec:
  replicas: 1
  strategy:                            # sans état ici, on peut démarrer la nouvelle avant d'arrêter l'ancienne
    type: RollingUpdate
    rollingUpdate: { maxSurge: 1, maxUnavailable: 0 }
  selector:
    matchLabels: { app: grafana }
  template:
    metadata:
      labels: { app: grafana }
      annotations:
        tableau/sha256: "__DASHBOARD_SHA__"      # redémarre le pod quand le tableau change
    spec:
      automountServiceAccountToken: false
      nodeSelector:
        custom.kaas.infomaniak.cloud/workload: system
      securityContext:
        runAsNonRoot: true
        runAsUser: 472
        runAsGroup: 472
        fsGroup: 472
        seccompProfile: { type: RuntimeDefault }
      containers:
        - name: grafana
          # 13.3.2 (24/11/2026), corrige 2 CVE de la 13.3.1.
          image: grafana/grafana@sha256:81556409ba48b2b922e0adb69a2511337d8ba7578f11962eefa6149a2d815101
          env:
            # Servi sous /status/, même hôte et même certificat que le reste.
            - { name: GF_SERVER_ROOT_URL, value: "https://__HOTE__/status/" }
            - { name: GF_SERVER_SERVE_FROM_SUB_PATH, value: "true" }
            # Anonyme en lecture seule, aucune connexion possible.
            - { name: GF_AUTH_ANONYMOUS_ENABLED, value: "true" }
            - { name: GF_AUTH_ANONYMOUS_ORG_ROLE, value: Viewer }
            - { name: GF_AUTH_DISABLE_LOGIN_FORM, value: "true" }
            - { name: GF_AUTH_BASIC_ENABLED, value: "false" }                # Basic auth sur l'API
            - { name: GF_AUTH_DISABLE_SIGNOUT_MENU, value: "true" }
            - { name: GF_AUTH_DISABLE_LOGIN, value: "true" }                  # retire aussi le bouton Sign in
            - { name: GF_AUTH_ANONYMOUS_HIDE_VERSION, value: "true" }
            - { name: GF_USERS_ALLOW_SIGN_UP, value: "false" }
            - { name: GF_USERS_ALLOW_ORG_CREATE, value: "false" }
            - name: GF_SECURITY_ADMIN_PASSWORD
              valueFrom: { secretKeyRef: { name: grafana, key: admin-password } }
            # Surface réduite.
            - { name: GF_EXPLORE_ENABLED, value: "false" }
            - { name: GF_UNIFIED_ALERTING_ENABLED, value: "false" }
            - { name: GF_ALERTING_ENABLED, value: "false" }
            - { name: GF_SNAPSHOTS_EXTERNAL_ENABLED, value: "false" }
            - { name: GF_PUBLIC_DASHBOARDS_ENABLED, value: "false" }
            - { name: GF_LIVE_MAX_CONNECTIONS, value: "0" }
            - { name: GF_SECURITY_ALLOW_EMBEDDING, value: "false" }
            - { name: GF_SECURITY_DISABLE_GRAVATAR, value: "true" }
            - { name: GF_SECURITY_COOKIE_SECURE, value: "true" }
            - { name: GF_SECURITY_COOKIE_SAMESITE, value: lax }
            - { name: GF_ANALYTICS_REPORTING_ENABLED, value: "false" }
            - { name: GF_ANALYTICS_CHECK_FOR_UPDATES, value: "false" }
            - { name: GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES, value: "false" }
            - { name: GF_NEWS_NEWS_FEED_ENABLED, value: "false" }
            - { name: GF_PLUGINS_PLUGIN_ADMIN_ENABLED, value: "false" }
            - { name: GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH, value: /var/lib/grafana-dashboards/statut.json }
            - { name: GF_DASHBOARDS_MIN_REFRESH_INTERVAL, value: 5s }         # plancher imposé à tous les visiteurs
            - { name: GF_LOG_MODE, value: console }
            - { name: GF_PATHS_PROVISIONING, value: /etc/grafana/provisioning }
          ports:
            - { name: http, containerPort: 3000 }
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: { drop: ["ALL"] }
          volumeMounts:
            - { name: donnees, mountPath: /var/lib/grafana }
            - { name: tmp, mountPath: /tmp }
            - { name: provisioning, mountPath: /etc/grafana/provisioning/datasources/datasource.yaml, subPath: datasource.yaml, readOnly: true }
            - { name: provisioning, mountPath: /etc/grafana/provisioning/dashboards/dashboards.yaml, subPath: dashboards.yaml, readOnly: true }
            - { name: tableaux, mountPath: /var/lib/grafana-dashboards, readOnly: true }
          resources:
            requests: { cpu: 100m, memory: 256Mi }
            limits: { memory: 768Mi }
          startupProbe:
            httpGet: { path: /status/api/health, port: http }
            periodSeconds: 5
            failureThreshold: 36
          readinessProbe:
            httpGet: { path: /status/api/health, port: http }
            periodSeconds: 10
          livenessProbe:
            httpGet: { path: /status/api/health, port: http }
            periodSeconds: 30
            failureThreshold: 4
      volumes:
        - { name: donnees, emptyDir: { sizeLimit: 512Mi } }
        - { name: tmp, emptyDir: { sizeLimit: 128Mi } }
        - { name: provisioning, configMap: { name: grafana-provisioning } }
        - { name: tableaux, configMap: { name: grafana-dashboards } }        # créé par scripts/k5.sh depuis dashboards/statut.json
---
apiVersion: v1
kind: Service
metadata:
  name: grafana
  namespace: monitoring
  labels: { app: grafana }
spec:
  selector: { app: grafana }
  ports:
    - { name: http, port: 3000, targetPort: http }
