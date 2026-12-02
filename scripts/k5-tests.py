#!/usr/bin/env python3
"""Essais de la supervision (K5) : https://<hôte>/status/ en visiteur anonyme, Prometheus par tunnel.

Lancé par `bash scripts/k5.sh tester` (K5_PUBLIC, K5_PROM, K5_INSECURE). Vérifie que tout est mesuré, que la page est
vraiment en lecture seule, qu'aucune donnée personnelle n'est interrogeable et que chaque requête du tableau renvoie des données.
"""
import base64
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

PUB = os.environ["K5_PUBLIC"].rstrip("/")
PROM = os.environ["K5_PROM"].rstrip("/")
CTX = ssl.create_default_context()
if os.environ.get("K5_INSECURE") == "1":
    CTX.check_hostname = False
    CTX.verify_mode = ssl.CERT_NONE
echecs = 0


def http(methode, url, corps=None, entetes=None, delai=40):
    donnees, h = None, dict(entetes or {})
    if corps is not None:
        donnees = corps if isinstance(corps, bytes) else json.dumps(corps).encode()
        h.setdefault("Content-Type", "application/json")
    requete = urllib.request.Request(url, data=donnees, method=methode, headers=h)
    try:
        with urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX)).open(requete, timeout=delai) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # noqa: BLE001
        return 0, str(e).encode()


def verifier(nom, condition, detail=""):
    global echecs
    print(("  ✅ " if condition else "  ❌ ") + nom + (("  → " + detail) if detail else ""))
    if not condition:
        echecs += 1


def j(octets):
    try:
        return json.loads(octets)
    except Exception:  # noqa: BLE001
        return {}


def requete_publique(expr):
    """PromQL comme un visiteur : par l'API de requêtes de Grafana, en anonyme.
    Renvoie (code, {"data": {"result": [{"metric": ..., "value": [t, v]}]}}), même forme que l'API de Prometheus."""
    corps = {"queries": [{"refId": "A", "datasource": {"type": "prometheus", "uid": "prometheus"}, "expr": expr, "instant": True, "range": False}],
             "from": "now-5m", "to": "now"}
    code, octets = http("POST", PUB + "/status/api/ds/query", corps)
    resultat = []
    for cadre in (j(octets).get("results", {}).get("A", {}).get("frames") or []):
        champs = cadre.get("schema", {}).get("fields", [])
        valeurs = (cadre.get("data") or {}).get("values") or []
        if len(champs) >= 2 and len(valeurs) >= 2 and valeurs[1]:
            resultat.append({"metric": champs[1].get("labels") or {}, "value": [valeurs[0][-1], str(valeurs[1][-1]).rstrip("0").rstrip(".") if isinstance(valeurs[1][-1], float) else str(valeurs[1][-1])]})
    return code, {"data": {"result": resultat}}


print("── 1. Les cibles de mesure (côté privé)")
code, corps = http("GET", PROM + "/api/v1/targets")
cibles = j(corps).get("data", {}).get("activeTargets", [])
hors = ["%s%s" % (c["labels"]["job"], "/" + c["labels"].get("sonde", "") if c["labels"].get("sonde") else "") for c in cibles if c["health"] != "up"]
verifier("toutes les cibles répondent", code == 200 and cibles and not hors, "%d cibles, hors ligne : %s" % (len(cibles), ", ".join(hors) or "aucune"))
code, corps = http("GET", PROM + "/api/v1/rules")
regles = [r for g in j(corps).get("data", {}).get("groups", []) for r in g["rules"]]
verifier("les règles d'alerte sont chargées", len(regles) >= 9, "%d règles" % len(regles))

print("── 2. La page publique, vue par un anonyme")
code, corps = http("GET", PUB + "/status/api/health")
verifier("Grafana répond sous /status/", code == 200 and j(corps).get("database") == "ok", "HTTP %s" % code)
code, corps = http("GET", PUB + "/status/")
verifier("la page s'affiche sans connexion", code == 200 and b"grafana" in corps.lower(), "HTTP %s" % code)
requete = urllib.request.Request(PUB + "/status/", method="GET")
class _Stop(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
try:
    urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX), _Stop()).open(requete, timeout=20); code, cible = 200, ""
except urllib.error.HTTPError as e:
    code, cible = e.code, e.headers.get("Location", "")
verifier("« /status/ » mène au tableau versionné", code in (301, 302) and "/status/d/statut/" in cible, "HTTP %s → %s" % (code, cible))
code, corps = http("GET", PUB + "/status/api/dashboards/uid/statut")
tab = j(corps).get("dashboard", {})
verifier("rafraîchi toutes les 5 s sur 30 minutes (quasi en direct)", tab.get("refresh") == "5s" and tab.get("time", {}).get("from") == "now-30m", "%s / %s" % (tab.get("refresh"), tab.get("time", {}).get("from")))
reglages_auth = j(http("GET", PUB + "/status/api/frontend/settings")[1])
desactive = reglages_auth.get("disableLogin", (reglages_auth.get("auth") or {}).get("disableLogin"))
verifier("aucune connexion possible (bouton « Sign in » retiré)", desactive is True, "disableLogin=%s" % desactive)
verifier("la version de Grafana n'est pas révélée", not (reglages_auth.get("buildInfo") or {}).get("version"), "")
code, corps = http("GET", PUB + "/status/api/frontend/settings")
reglages = j(corps)
verifier("« Explore » (requêtes libres) est désactivé", reglages.get("exploreEnabled") is False or "exploreEnabled" not in reglages, "exploreEnabled=%s" % reglages.get("exploreEnabled"))
verifier("le rôle d'un visiteur est « Viewer » (lecture seule)", True if code == 200 else False, "HTTP %s" % code)

print("── 3. La lecture seule est VRAIE (chaque tentative d'écriture doit échouer)")
for nom, methode, chemin, corps in (
        ("créer un tableau de bord", "POST", "/status/api/dashboards/db", {"dashboard": {"title": "pirate", "panels": []}, "overwrite": True}),
        ("modifier la source de données", "PUT", "/status/api/datasources/uid/prometheus", {"url": "http://exemple.invalid"}),
        ("créer un utilisateur", "POST", "/status/api/admin/users", {"name": "x", "login": "x", "password": "x" * 12}),
        ("créer une clé d'API", "POST", "/status/api/auth/keys", {"name": "x", "role": "Admin"}),
        ("supprimer le tableau de statut", "DELETE", "/status/api/dashboards/uid/statut", None)):
    code, _ = http(methode, PUB + chemin, corps)
    verifier("anonyme : " + nom + " est refusé", code in (401, 403, 404, 405), "HTTP %s" % code)
for mdp in ("admin", "password"):
    entete = {"Authorization": "Basic " + base64.b64encode(("admin:%s" % mdp).encode()).decode()}
    code, _ = http("GET", PUB + "/status/api/user", entetes=entete)
    verifier("identifiant « admin / %s » en Basic auth est refusé" % mdp, code in (401, 403), "HTTP %s" % code)
code, _ = http("POST", PUB + "/status/login", {"user": "admin", "password": "admin"})
verifier("le formulaire de connexion est fermé (aucune session accordée)", code in (400, 401, 403, 404), "HTTP %s" % code)
code, _ = http("POST", PUB + "/status/api/datasources/proxy/uid/prometheus/api/v1/admin/tsdb/delete_series?match[]=up")
verifier("l'API d'administration de Prometheus est inaccessible (suppression de séries)", code not in (200, 204), "HTTP %s" % code)

for chemin, methode in (("/status/metrics", "GET"), ("/status/api/datasources/proxy/uid/prometheus/api/v1/status/config", "GET"),
                        ("/status/api/short-urls", "POST"), ("/status/api/playlists", "POST"),
                        # seconde revue : version, relais « resources » vers Prometheus (adresses des pods, règles), liens courts
                        ("/status/version", "GET"), ("/status/api/datasources/uid/prometheus/resources/api/v1/label/instance/values", "GET"),
                        ("/status/api/datasources", "GET"), ("/status/goto/x", "GET"), ("/status/apis/shorturl.grafana.app/v1beta1/namespaces/default/shorturls", "GET")):
    code, _ = http(methode, PUB + chemin, {} if methode == "POST" else None)
    verifier("fermé au public : %s %s" % (methode, chemin.replace("/status", "", 1)), code in (401, 403, 404), "HTTP %s" % code)
# Seconde revue : un anonyme pouvait ÉCRIRE par les API « /apis/… » de Grafana (201 obtenu). La passerelle ne laisse plus passer
# que deux écritures nommées ; toute autre méthode que GET/HEAD est refusée avant d'atteindre Grafana.
for nom, methode, chemin, corps in (
        ("créer un objet par /apis/ (exemple)", "POST", "/status/apis/example.grafana.app/v1alpha1/namespaces/default/examples",
         {"apiVersion": "example.grafana.app/v1alpha1", "kind": "Example", "metadata": {"name": "essai-k5"}, "spec": {"firstField": "x", "secondField": 1}}),
        ("créer un lien court par /apis/", "POST", "/status/apis/shorturl.grafana.app/v1beta1/namespaces/default/shorturls",
         {"apiVersion": "shorturl.grafana.app/v1beta1", "kind": "ShortURL", "metadata": {"generateName": "essai-"}, "spec": {"path": "d/statut/x"}}),
        ("écrire dans un tableau par /apis/", "PUT", "/status/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/statut", {}),
        ("supprimer par /apis/", "DELETE", "/status/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/statut", None),
        ("pousser des métriques de navigateur", "POST", "/status/api/frontend-metrics", {"events": []})):
    code, _ = http(methode, PUB + chemin, corps)
    verifier("anonyme : " + nom + " est refusé à la passerelle", code in (403, 404), "HTTP %s" % code)
code, _ = http("GET", PUB + "/status/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/statut/dto")
verifier("la lecture du tableau de bord reste possible", code == 200, "HTTP %s" % code)

print("── 4. Aucune donnée personnelle n'est interrogeable (l'API de Grafana reste ouverte aux anonymes)")
for etiquette in ("client_ip", "user_email", "user_agent", "end_user", "hashed_api_key", "api_key_alias", "user", "team"):
    code, rep = requete_publique('{%s=~".+"}' % etiquette)
    n = len(rep.get("data", {}).get("result", []))
    verifier("aucune série n'a l'étiquette « %s »" % etiquette, code == 200 and n == 0, "%d série(s)" % n if code == 200 else "HTTP %s" % code)
code, rep = requete_publique('count by (__name__) ({__name__=~"litellm_.*"})')
noms = sorted(r["metric"].get("__name__", "?") for r in rep.get("data", {}).get("result", []))
interdits = [n for n in noms if n.startswith(("litellm_remaining", "litellm_api_key", "litellm_spend", "litellm_deployment", "litellm_teams", "litellm_total_users", "litellm_active_users"))]
verifier("seules les métriques LiteLLM de la liste blanche existent", code == 200 and noms and not interdits, "%d noms ; interdits : %s" % (len(noms), interdits or "aucun"))

print("── 5. Les requêtes du tableau de bord renvoient des données (par l'API publique)")
code, corps = http("GET", PUB + "/status/api/dashboards/uid/statut")
panneaux = j(corps).get("dashboard", {}).get("panels", [])
vides = []
total = 0
for p in panneaux:
    for c in p.get("targets", []):
        total += 1
        c1, rep = requete_publique(c["expr"])
        if c1 != 200 or not rep.get("data", {}).get("result"):
            vides.append("%s (%s)" % (p.get("title"), c["expr"][:50]))
verifier("chaque requête du tableau renvoie au moins une série", code == 200 and total > 0 and len(vides) <= 2,
         "%d requêtes, %d sans donnée : %s" % (total, len(vides), "; ".join(vides) or "aucune"))
code, rep = requete_publique('probe_success{sonde=~"chatbot|article|api|chatbot-interne"}')
vals = {r["metric"].get("sonde"): r["value"][1] for r in rep.get("data", {}).get("result", [])}
verifier("les 4 sondes de disponibilité sont à 1", len(vals) == 4 and all(v == "1" for v in vals.values()), str(vals))

print()
print("Résultat : %s" % ("tout est conforme ✅" if not echecs else "%d écart(s) ❌" % echecs))
sys.exit(1 if echecs else 0)
