# Serveur de test pour valider HTTPS, certificat et route avant de brancher le vrai service.
# Gabarit rempli par scripts/k2.sh. Conforme à restricted, sinon le namespace edge le refuse.
apiVersion: apps/v1
kind: Deployment
metadata:
  name: bonjour
  namespace: edge
spec:
  replicas: 1
  selector:
    matchLabels:
      app: bonjour
  template:
    metadata:
      labels:
        app: bonjour
    spec:
      nodeSelector:
        custom.kaas.infomaniak.cloud/workload: system
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: nginx
          image: nginxinc/nginx-unprivileged:1.29-alpine
          ports:
            - containerPort: 8080
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          # Racine en lecture seule : nginx a besoin de ces deux dossiers en écriture.
          volumeMounts:
            - { name: tmp, mountPath: /tmp }
            - { name: cache, mountPath: /var/cache/nginx }
          resources:
            requests: { cpu: 10m, memory: 16Mi }
            limits: { cpu: 100m, memory: 64Mi }
      volumes:
        - { name: tmp, emptyDir: {} }
        - { name: cache, emptyDir: {} }
---
apiVersion: v1
kind: Service
metadata:
  name: bonjour
  namespace: edge
spec:
  selector:
    app: bonjour
  ports:
    - port: 8080
      targetPort: 8080
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: bonjour
  namespace: edge
spec:
  parentRefs:
    - name: public
      namespace: edge
      sectionName: https
  hostnames:
    - __HOTE__
  rules:
    - backendRefs:
        - name: bonjour
          port: 8080
