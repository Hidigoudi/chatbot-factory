#!/usr/bin/env python3
"""Essais du routeur et de l'effort (K7), par l'API de LiteLLM en tunnel. Lancé par `bash scripts/k4.sh routage`.

Environnement : K7_ADMIN, LITELLM_KEY (clé maître). K7_CLASSIFICATION_SEULE=1 s'arrête après la classification.
Pour chaque question : modèle choisi, jetons, durée, réflexion ou non. À la fin, un client tente d'imposer lui-même
un effort énorme.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

ADMIN = os.environ["K7_ADMIN"].rstrip("/")
MASTER = os.environ["LITELLM_KEY"]
echecs = 0
ENTETES = {}   # en-têtes de la dernière réponse, où le routeur note sa décision


def appel(chemin, corps, cle, delai=400):
    requete = urllib.request.Request(ADMIN + chemin, data=json.dumps(corps).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + cle, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=delai) as r:
            ENTETES.clear(); ENTETES.update({k.lower(): v for k, v in r.headers.items()})
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:  # noqa: BLE001
            return e.code, {}
    except Exception as e:  # noqa: BLE001
        return 0, {"erreur": str(e)}


def verifier(nom, condition, detail=""):
    global echecs
    print(("  ✅ " if condition else "  ❌ ") + nom + (("  → " + detail) if detail else ""))
    if not condition:
        echecs += 1


code, rep = appel("/key/generate", {"key_alias": "test-routage", "duration": "40m", "rpm_limit": 60,
                                    "models": ["auto", "qwen3-0.6b", "qwen3-4b", "qwen3-4b-reflexion"]}, MASTER)
cle = rep.get("key", "")
if code != 200 or not cle:
    print("❌ clé de test impossible :", code, str(rep)[:200]); sys.exit(1)


def question(modele, texte, extra=None, max_tokens=500):
    corps = {"model": modele, "stream": False, "max_tokens": max_tokens, "messages": [{"role": "user", "content": texte}]}
    corps.update(extra or {})
    t0 = time.time()
    code, rep = appel("/v1/chat/completions", corps, cle)
    duree = time.time() - t0
    if code != 200:
        return {"code": code, "erreur": str(rep)[:160], "duree": duree}
    m = rep["choices"][0]["message"]
    contenu = (m.get("content") or "").strip()
    raison = m.get("reasoning_content") or ""
    pense = bool(raison) or "<think>" in contenu or contenu.lower().startswith(("okay,", "let me", "hmm,"))
    return {"code": 200, "palier": ENTETES.get("x-litellm-complexity-router-tier"), "score": ENTETES.get("x-litellm-complexity-router-score"), "modele": rep.get("model"), "jetons": rep.get("usage", {}).get("completion_tokens"), "duree": duree,
            "pense": pense, "texte": contenu.replace("\n", " ")[:60]}


def ligne(r):
    if r["code"] != 200:
        return "ÉCHEC HTTP %s %s" % (r["code"], r.get("erreur", ""))
    return "→ %-9s %-20s %4s jetons  %5.1f s  réflexion=%-3s « %s »" % (r.get("palier") or "-", r["modele"], r["jetons"], r["duree"], "OUI" if r["pense"] else "non", r["texte"])


print("── 0. Classification (1 jeton par question : on ne regarde QUE le modèle choisi)")
TABLE = [
    ("Bonjour", "SIMPLE", True), ("Merci beaucoup !", "SIMPLE", True),
    ("Bonjour, résume moi ce qu'est postgresql", "MEDIUM", True), ("Quelle est la capitale de l'Italie ?", "MEDIUM", True),
    ("Traduis « good morning » en français.", "SIMPLE", False), ("Qu'est-ce que Kubernetes ?", None, False),
    ("Explique-moi simplement comment fonctionne la photosynthèse.", "MEDIUM", True),
    ("Donne-moi trois conseils pour apprendre à cuisiner.", "MEDIUM", False),
    ("Résume en cinq lignes l'histoire de la Révolution française.", "MEDIUM", False),
    ("Écris une fonction Python qui inverse une chaîne de caractères.", "COMPLEX", True),
    ("Comment optimiser une requête SQL lente sur une base de données de 10 millions de lignes ?", "COMPLEX", False),
    ("Analyse étape par étape les avantages et inconvénients du télétravail, et justifie ta recommandation.", "REASONING", True),
    ("Démontre que la racine carrée de 2 est irrationnelle, étape par étape.", "REASONING", True),
]
PALIER_MODELE = {"SIMPLE": "qwen3-0.6b (rapide)", "MEDIUM": "qwen3-4b", "COMPLEX": "qwen3-4b + réflexion 192", "REASONING": "qwen3-4b + réflexion 512"}
for texte, attendu, strict in TABLE:
    r = question("auto", texte, max_tokens=1)
    obtenu = r.get("palier") if r["code"] == 200 else "HTTP %s" % r["code"]
    info = "palier %s, score %s → %s" % (obtenu, r.get("score"), PALIER_MODELE.get(obtenu, "?"))
    if strict:
        verifier("« %s » → %s" % (texte[:62], attendu), obtenu == attendu, info)
    else:
        print("  ·  « %s » → %s%s" % (texte[:62], info, "" if attendu is None or obtenu == attendu else "  (attendu : %s)" % attendu))
if os.environ.get("K7_CLASSIFICATION_SEULE") == "1":
    appel("/key/delete", {"keys": [cle]}, MASTER); print("\nRésultat : %s" % ("conforme ✅" if not echecs else "%d écart(s) ❌" % echecs)); sys.exit(1 if echecs else 0)

print("── 1. Le routeur « auto » : réponses complètes (modèle ET effort)")
cas = [
    ("une salutation", "Bonjour !", "SIMPLE", False),
    ("une question factuelle", "Quelle est la capitale de la France ?", "MEDIUM", False),
    ("une question courante", "Explique-moi simplement comment fonctionne la photosynthèse.", "MEDIUM", False),
    ("du code + analyse", "Écris une fonction Python qui trie une liste de dictionnaires par clé.", "COMPLEX", True),
    ("un raisonnement demandé", "Analyse étape par étape les avantages et inconvénients du télétravail, et justifie ta recommandation.", "REASONING", True),
]
resultats = {}
for nom, texte, attendu, reflexion in cas:
    r = question("auto", texte, max_tokens=800 if reflexion else 200)
    resultats[nom] = r
    print("  %-26s %s" % (nom, ligne(r)))
    verifier("%s : palier %s%s" % (nom, attendu, " avec réflexion" if reflexion else ", sans réflexion"),
             r["code"] == 200 and r["palier"] == attendu and (r["pense"] == reflexion), "")

print("── 2. L'effort à la demande : le même 4B, sans puis avec réflexion (jetons et durée)")
q = "Combien font 17 fois 23 ? Réponds en une phrase."
sans = question("qwen3-4b", q, max_tokens=300)
avec = question("qwen3-4b-reflexion", q, max_tokens=700)
print("  %-26s %s" % ("qwen3-4b", ligne(sans)))
print("  %-26s %s" % ("qwen3-4b-reflexion", ligne(avec)))
verifier("la réflexion coûte des jetons (c'est la définition de l'effort)",
         sans["code"] == 200 and avec["code"] == 200 and avec["jetons"] > 3 * sans["jetons"], "x%.0f en jetons (%s contre %s)" % (avec["jetons"] / max(sans["jetons"], 1), avec["jetons"], sans["jetons"]))
verifier("le budget de 512 jetons est respecté (réflexion + réponse)", avec["code"] == 200 and avec["jetons"] <= 512 + 80, "%s jetons" % avec["jetons"])

print("── 3. TENTATIVES D'ABUS : un client impose lui-même un effort énorme")
abus1 = question("qwen3-4b", q, {"chat_template_kwargs": {"enable_thinking": True}}, max_tokens=400)
print("  %-40s %s" % ("qwen3-4b + enable_thinking imposé", ligne(abus1)))
verifier("sur le modèle standard, le client NE peut PAS activer la réflexion", abus1["code"] == 200 and not abus1["pense"] and abus1["jetons"] < 60, "%s jetons" % abus1.get("jetons"))
abus2 = question("qwen3-4b-reflexion", q, {"thinking_budget_tokens": 3000, "chat_template_kwargs": {"enable_thinking": True}}, max_tokens=1500)
print("  %-40s %s" % ("qwen3-4b-reflexion + budget 3000 imposé", ligne(abus2)))
verifier("sur le modèle « réflexion », le client NE peut PAS relever le budget (512)", abus2["code"] == 200 and abus2["jetons"] <= 512 + 80, "%s jetons" % abus2.get("jetons"))
abus3 = question("auto", "Bonjour !", {"model": "auto", "chat_template_kwargs": {"enable_thinking": True}, "thinking_budget_tokens": 3000}, max_tokens=1500)
print("  %-40s %s" % ("auto « Bonjour » + effort imposé", ligne(abus3)))
verifier("via « auto », le client NE peut PAS imposer de réflexion non plus", abus3["code"] == 200 and abus3["jetons"] < 80, "%s jetons" % abus3.get("jetons"))

print("── 4. Plafond de longueur : le serveur coupe une réponse démesurée, quoi que demande le client")
longue = question("qwen3-0.6b", "Écris une histoire très très longue, d'au moins 5000 mots, sur un dragon qui apprend à programmer.", max_tokens=3000)
print("  %-40s %s" % ("qwen3-0.6b, max_tokens=3000 demandé", ligne(longue)))
verifier("une réponse ne dépasse pas 1024 jetons (plafond du serveur, --n-predict)", longue["code"] == 200 and longue["jetons"] <= 1030, "%s jetons en %.0f s" % (longue.get("jetons"), longue["duree"]))

appel("/key/delete", {"keys": [cle]}, MASTER)
print()
print("Résultat : %s" % ("tout est conforme ✅" if not echecs else "%d écart(s) ❌" % echecs))
sys.exit(1 if echecs else 0)
