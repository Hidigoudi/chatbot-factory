#!/usr/bin/env python3
"""POST sur l'API d'admin de LiteLLM, atteinte par kubectl port-forward (elle n'est pas routée vers Internet).

    LITELLM_KEY=<clé maître> python3 -I scripts/litellm-api.py <url de base> <chemin> [champ à extraire] < corps.json

Clé maître par l'environnement : en argument, elle serait visible dans ps. Avec un champ (ex. « key »), n'écrit que sa
valeur, à rediriger vers un Secret ; sans champ, écrit la réponse sans son champ « key ».
"""
import json
import os
import sys
import urllib.error
import urllib.request

base, chemin = sys.argv[1], sys.argv[2]
champ = sys.argv[3] if len(sys.argv) > 3 else None
corps = sys.stdin.read() or "{}"

requete = urllib.request.Request(
    base + chemin,
    data=corps.encode(),
    method="POST",
    headers={"Authorization": "Bearer " + os.environ["LITELLM_KEY"], "Content-Type": "application/json"},
)
try:
    with urllib.request.urlopen(requete, timeout=60) as r:
        reponse = json.loads(r.read())
except urllib.error.HTTPError as e:
    sys.stderr.write("HTTP %s sur %s : %s\n" % (e.code, chemin, e.read()[:300].decode("utf-8", "replace")))
    sys.exit(1)
except Exception as e:  # réseau, JSON…
    sys.stderr.write("Échec sur %s : %s\n" % (chemin, e))
    sys.exit(1)

if champ:
    valeur = reponse.get(champ)
    if not valeur:
        sys.stderr.write("Champ « %s » absent de la réponse.\n" % champ)
        sys.exit(1)
    print(valeur)
else:
    print(json.dumps({k: v for k, v in reponse.items() if k != "key"}, ensure_ascii=False))
