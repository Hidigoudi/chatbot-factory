#!/usr/bin/env python3
"""Un visiteur invité envoie des requêtes en continu pendant que `bash scripts/k4.sh sans-coupure` remplace les pods d'Open WebUI.

Environnement : K9_PUBLIC (https://...), K9_STOP (fichier dont l'apparition arrête la mesure).
Compte erreurs et plus longue interruption par type de requête, puis vérifie que le compte du visiteur existe toujours :
son état est dans PostgreSQL, pas dans le pod.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

PUB = os.environ["K9_PUBLIC"].rstrip("/")
STOP = os.environ["K9_STOP"]


def http(methode, chemin, corps=None, entetes=None, delai=60):
    h = dict(entetes or {})
    donnees = None
    if corps is not None:
        donnees = json.dumps(corps).encode()
        h["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(PUB + chemin, data=donnees, method=methode, headers=h), timeout=delai) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:  # noqa: BLE001 (coupure, délai dépassé : une erreur pour le visiteur)
        return 0, b""


# Session invité ; on réessaie si le plafond de création de comptes est atteint
jeton = None
for _ in range(10):
    code, corps = http("GET", "/")
    m = re.search(rb'localStorage\.token=("[^"]+")', corps)
    if m:
        jeton = json.loads(m.group(1))
        break
    time.sleep(10)
if not jeton:
    print("❌ impossible d'obtenir une session invité"); raise SystemExit(1)
auth = {"Authorization": "Bearer " + jeton}
moi = json.loads(http("GET", "/api/v1/auths/", entetes=auth)[1] or b"{}").get("id")
print("  visiteur invité prêt (compte %s…) ; mesures en continu" % (moi or "?")[:8])

# Mesure jusqu'au fichier d'arrêt, 15 min au plus
journal = {"page du chat": [], "session du visiteur": [], "message au modèle": []}
dernier_message = 0.0
debut = time.time()
while not os.path.exists(STOP) and time.time() - debut < 900:
    t = time.time()
    journal["page du chat"].append((t, http("GET", "/", entetes={"Cookie": "token=" + jeton}, delai=20)[0]))
    journal["session du visiteur"].append((t, http("GET", "/api/v1/auths/", entetes=auth, delai=20)[0]))
    if t - dernier_message > 6:
        dernier_message = t
        c, corps = http("POST", "/api/chat/completions", {"model": "auto", "stream": False, "max_tokens": 8,
                                                          "messages": [{"role": "user", "content": "Bonjour"}]}, auth, delai=120)
        ok = c == 200 and bool(((json.loads(corps or b"{}").get("choices") or [{}])[0].get("message") or {}).get("content"))
        journal["message au modèle"].append((t, 200 if ok else (c or 0)))
    time.sleep(0.5)

# Bilan
print("  %-22s %8s %8s %26s" % ("", "requêtes", "erreurs", "plus longue interruption"))
total_erreurs = 0
for nom, mesures in journal.items():
    erreurs = [(t, c) for t, c in mesures if c != 200]
    total_erreurs += len(erreurs)
    plus_longue, debut_trou = 0.0, None
    for t, c in mesures:
        if c != 200 and debut_trou is None:
            debut_trou = t
        elif c == 200 and debut_trou is not None:
            plus_longue, debut_trou = max(plus_longue, t - debut_trou), None
    if debut_trou is not None:
        plus_longue = max(plus_longue, mesures[-1][0] - debut_trou)
    codes = sorted({c for _, c in erreurs})
    print("  %-22s %8d %8d %24.1f s%s" % (nom, len(mesures), len(erreurs), plus_longue, ("  codes : %s" % codes) if codes else ""))
apres = json.loads(http("GET", "/api/v1/auths/", entetes=auth)[1] or b"{}").get("id")
survit = apres is not None and apres == moi
print("  %s le compte du visiteur existe toujours après le redémarrage (son état est dans PostgreSQL, pas dans le pod)" % ("✅" if survit else "❌"))
print()
print("Résultat : %s" % ("AUCUNE coupure ✅" if total_erreurs == 0 and survit else "%d requête(s) en erreur ❌" % total_erreurs))
raise SystemExit(0 if total_erreurs == 0 and survit else 1)
