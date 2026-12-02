# Gabarit rempli par scripts/k2.sh. __HOTE__ vient de l'adresse du load balancer :
# 203.0.113.7 (exemple) donne 203-0-113-7.sslip.io, pas de domaine à acheter.
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: tls-public
  namespace: edge
spec:
  secretName: tls-public
  dnsNames:
    - __HOTE__
  issuerRef:
    name: __EMETTEUR__
    kind: ClusterIssuer
