#!/usr/bin/env python3
"""K10 : test de charge par le chemin d'un vrai visiteur (load balancer, passerelle, service invité, Open WebUI,
LiteLLM en « auto », llama.cpp).

    K4_PUBLIC=https://<hôte> python3 -I scripts/k10-charge.py

Sans secret : chaque visiteur est un compte invité créé comme par un navigateur (purgé après 36 h).
1. Rafales : N messages à la même seconde, N = 1, 2, 4, 6, 8, 12.
2. Usage réaliste : V visiteurs pendant 4 min, 30 à 60 s de lecture entre deux messages, V = 6 puis 10.
Par message : TTFT, jetons, durée, refus (429/503), erreurs. Questions courantes (routées vers le 4B), 300 jetons au plus.
"""
import json
import os
import random
import re
import ssl
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request

PUB = os.environ["K4_PUBLIC"].rstrip("/")
CTX = ssl.create_default_context()
QUESTIONS = [
    "Explique simplement ce qu'est un réseau de neurones, en un paragraphe.",
    "Quelle est la différence entre un processus et un thread ?",
    "Donne trois conseils pour bien dormir, avec une phrase d'explication pour chacun.",
    "Résume l'histoire de la Révolution française en cinq phrases.",
    "Pourquoi le ciel est-il bleu ? Réponds en quelques phrases.",
    "Quels sont les avantages du télétravail pour une petite entreprise ?",
    "Explique ce qu'est l'inflation à un adolescent.",
    "Comment fonctionne la photosynthèse ?",
]


def ouvrir(requete, delai):
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX)).open(requete, timeout=delai)


def nouveau_visiteur():
    """Compte invité, obtenu comme un navigateur qui arrive sur « / »."""
    try:
        with ouvrir(urllib.request.Request(PUB + "/"), 30) as r:
            page = r.read().decode("utf-8", "replace")
        m = re.search(r'localStorage\.token=("[^"]+")', page)
        return json.loads(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


def message(jeton, question, max_tokens=300):
    """Message en streaming, comme le chat ; mesure ce que vit le visiteur."""
    t0 = time.time()
    res = {"code": None, "ttft": None, "jetons": 0, "duree": None, "erreur": None}
    req = urllib.request.Request(PUB + "/api/chat/completions", method="POST",
                                 headers={"Authorization": "Bearer " + jeton, "Content-Type": "application/json"},
                                 data=json.dumps({"model": "auto", "stream": True, "max_tokens": max_tokens,
                                                  "messages": [{"role": "user", "content": question}]}).encode())
    try:
        with ouvrir(req, 400) as r:
            res["code"] = r.status
            for ligne in r:
                ligne = ligne.decode("utf-8", "replace").strip()
                if not ligne.startswith("data:") or ligne == "data: [DONE]":
                    continue
                try:
                    m = json.loads(ligne[5:])
                except ValueError:
                    continue
                if m.get("error"):
                    res["erreur"] = str(m["error"])[:80]
                ch = (m.get("choices") or [{}])[0]
                if (ch.get("delta") or {}).get("content"):
                    res["jetons"] += 1
                    if res["ttft"] is None:
                        res["ttft"] = time.time() - t0
    except urllib.error.HTTPError as e:
        res["code"] = e.code
    except Exception as e:  # noqa: BLE001
        res["erreur"] = str(e)[:80]
    res["duree"] = time.time() - t0
    if res["code"] == 200 and res["jetons"] == 0 and not res["erreur"]:
        res["erreur"] = "réponse vide"
    return res


def resume(nom, resultats):
    ok = [r for r in resultats if r["code"] == 200 and r["jetons"] > 0]
    refus = [r for r in resultats if r["code"] in (429, 503)]
    autres = [r for r in resultats if r not in ok and r not in refus]
    def p(vals, q):
        vals = sorted(vals)
        return vals[min(len(vals) - 1, int(round(q * (len(vals) - 1))))] if vals else float("nan")
    ttft = [r["ttft"] for r in ok if r["ttft"] is not None]
    vitesses = [r["jetons"] / max(0.1, r["duree"] - r["ttft"]) for r in ok if r["ttft"] is not None and r["jetons"] > 5]
    duree = [r["duree"] for r in ok]
    print(f"  {nom:<34} {len(ok):>3} servis · {len(refus):>2} refus (429/503) · {len(autres):>2} erreurs | "
          f"1er mot médian {p(ttft, .5):5.1f} s, p95 {p(ttft, .95):5.1f} s | "
          f"vitesse médiane {statistics.median(vitesses) if vitesses else float('nan'):4.1f} jetons/s | "
          f"réponse complète médiane {p(duree, .5):5.1f} s, p95 {p(duree, .95):5.1f} s", flush=True)
    for r in autres[:3]:
        print(f"      erreur : HTTP {r['code']} {r['erreur']}", flush=True)
    return {"ok": len(ok), "refus": len(refus), "erreurs": len(autres)}


def rafale(visiteurs, n):
    resultats = [None] * n
    depart = threading.Barrier(n)

    def un(i):
        depart.wait()
        resultats[i] = message(visiteurs[i], random.choice(QUESTIONS))
    fils = [threading.Thread(target=un, args=(i,)) for i in range(n)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return resultats


def usage_realiste(visiteurs, v, minutes):
    fin, resultats, verrou = time.time() + minutes * 60, [], threading.Lock()

    def un(i):
        time.sleep(random.uniform(0, 20))           # arrivées étalées
        while time.time() < fin:
            r = message(visiteurs[i], random.choice(QUESTIONS))
            with verrou:
                resultats.append(r)
            time.sleep(random.uniform(30, 60))      # lecture de la réponse, écriture de la suivante
    fils = [threading.Thread(target=un, args=(i,)) for i in range(v)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return resultats


def main():
    random.seed(42)
    print(f"Test de charge sur {PUB} (chemin réel d'un visiteur, modèle « auto », réponses ≤ 300 jetons)", flush=True)
    visiteurs = []
    while len(visiteurs) < 12:
        j = nouveau_visiteur()
        if not j:
            print("  ❌ impossible de créer un visiteur invité"); sys.exit(1)
        visiteurs.append(j)
        time.sleep(0.5)
    print(f"  {len(visiteurs)} visiteurs invités prêts", flush=True)
    print("── 1. Rafales : N visiteurs envoient un message à la même seconde", flush=True)
    bilan = {}
    for n in (1, 2, 4, 6, 8, 12):
        bilan[f"rafale {n}"] = resume(f"{n} en même temps", rafale(visiteurs, n))
        time.sleep(15)
    print("── 2. Usage réaliste : chacun écrit, lit 30 à 60 s, réécrit (4 minutes)", flush=True)
    for v in (6, 10):
        bilan[f"usage {v}"] = resume(f"{v} visiteurs actifs", usage_realiste(visiteurs, v, 4))
        time.sleep(20)
    erreurs = sum(b["erreurs"] for b in bilan.values())
    print()
    print("Résultat : %s" % ("aucune erreur (les refus 429/503 sont voulus : « occupé, réessayez »)" if not erreurs else f"{erreurs} erreur(s) ❌"))
    sys.exit(1 if erreurs else 0)


if __name__ == "__main__":
    main()
