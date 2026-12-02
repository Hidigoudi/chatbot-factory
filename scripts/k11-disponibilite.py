#!/usr/bin/env python3
"""K11 : la haute disponibilité, prouvée. Un visiteur utilise le site en continu pendant qu'on redémarre, puis qu'on tue,
chaque brique l'une après l'autre.

    K4_PUBLIC=https://<hôte> python3 -I scripts/k11-disponibilite.py                 # tout
    K4_PUBLIC=https://<hôte> python3 -I scripts/k11-disponibilite.py maj pannes      # sans la perte de la base
    K4_PUBLIC=https://<hôte> python3 -I scripts/k11-disponibilite.py base            # seulement la perte de PostgreSQL

Trois séries :
  maj     mise à jour progressive (rollout restart) de chaque brique en plusieurs exemplaires ;
  pannes  suppression brutale d'un pod de chaque brique, y compris celles en un seul exemplaire ;
  base    suppression du pod PostgreSQL : la base repart VIDE (pas de volume). Rien n'est relancé à la main : on mesure
          le temps que met le lab à se réparer seul (schéma, clés d'API, administrateur, sessions invitées).

Ce que fait le visiteur, en boucle, par l'adresse publique : charger l'article, la page de statut, la page du chat, vérifier
sa session, et envoyer un court message au modèle principal et un autre au routeur. Pour chaque étape : nombre d'échecs et
plus longue interruption par sonde. Les messages restent sous le plafond de la passerelle (30 par minute et par instance).
"""
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

PUB = os.environ["K4_PUBLIC"].rstrip("/")
CTX = ssl.create_default_context()
os.environ.setdefault("KUBECONFIG", os.path.expanduser("~/.kube/tuto-inference.yaml"))
VERROU = threading.Lock()
MESURES = []          # (instant, sonde, réussite, détail)
SESSION = {"jeton": None}
FIN = threading.Event()


def http(methode, chemin, corps=None, entetes=None, delai=20):
    donnees = json.dumps(corps).encode() if corps is not None else None
    h = {"Content-Type": "application/json"} if corps is not None else {}
    h.update(entetes or {})
    requete = urllib.request.Request(PUB + chemin, data=donnees, method=methode, headers=h)
    try:
        with urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX)).open(requete, timeout=delai) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # noqa: BLE001
        return 0, str(e).encode()


def nouvelle_session():
    code, corps = http("GET", "/")
    m = re.search(r'localStorage\.token=("[^"]+")', corps.decode("utf-8", "replace")) if code == 200 else None
    if m:
        SESSION["jeton"] = json.loads(m.group(1))
    return bool(m)


def noter(sonde, ok, detail=""):
    with VERROU:
        MESURES.append((time.time(), sonde, ok, detail))


def boucle(sonde, periode, essai):
    while not FIN.is_set():
        t0 = time.time()
        try:
            ok, detail = essai()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, type(e).__name__
        noter(sonde, ok, detail)
        FIN.wait(max(0.05, periode - (time.time() - t0)))


def essai_article():
    code, corps = http("GET", "/article/", delai=10)
    return code == 200 and b"</html>" in corps, "HTTP %s" % code


def essai_statut():
    code, _ = http("GET", "/status/api/health", delai=10)
    return code == 200, "HTTP %s" % code


def essai_page():
    code, corps = http("GET", "/", entetes={"Cookie": "token=%s" % SESSION["jeton"]}, delai=15)
    return code == 200 and b"<html" in corps.lower(), "HTTP %s" % code


def essai_session():
    code, _ = http("GET", "/api/v1/auths/", entetes={"Authorization": "Bearer %s" % SESSION["jeton"]}, delai=15)
    if code == 401:                      # base repartie de zéro : un vrai navigateur reçoit une nouvelle session en rechargeant
        nouvelle_session()
    return code == 200, "HTTP %s" % code


def essai_message(modele, question):
    def essai():
        code, corps = http("POST", "/api/chat/completions", {"model": modele, "stream": False, "max_tokens": 4,
                           "messages": [{"role": "user", "content": question}]}, {"Authorization": "Bearer %s" % SESSION["jeton"]}, delai=60)
        try:
            d = json.loads(corps)
            texte = ((d.get("choices") or [{}])[0].get("message") or {}).get("content")
            return code == 200 and texte is not None, "HTTP %s, répondu par %s" % (code, d.get("model", "?"))
        except Exception:  # noqa: BLE001
            return False, "HTTP %s" % code
    return essai


SONDES = [("article", 0.5, essai_article), ("page de statut", 1.0, essai_statut), ("page du chat", 1.0, essai_page), ("session", 1.0, essai_session),
          ("message au 4B", 5.0, essai_message("qwen3-4b", "Réponds par un seul mot : de quelle couleur est le ciel par temps clair ?")),
          ("message via le routeur", 5.0, essai_message("auto", "Bonjour !"))]


def kubectl(*args, delai=600):
    return subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=delai)


def bilan(titre, debut, fin, duree_action):
    with VERROU:
        fenetre = [m for m in MESURES if debut <= m[0] <= fin]
    lignes, total_echecs = [], 0
    for sonde, _, _ in SONDES:
        s = [m for m in fenetre if m[1] == sonde]
        echecs = [m for m in s if not m[2]]
        total_echecs += len(echecs)
        pire, courant = 0.0, None        # plus longue interruption : du premier échec d'une série au succès suivant
        for t, _, ok, _ in s:
            if not ok and courant is None:
                courant = t
            if ok and courant is not None:
                pire, courant = max(pire, t - courant), None
        if courant is not None:
            pire = max(pire, fin - courant)
        replis = sum(1 for m in s if m[2] and "qwen3-0.6b" in m[3]) if sonde == "message au 4B" else 0
        if echecs or replis:
            causes = sorted({m[3] for m in echecs})[:3]
            lignes.append("      %-24s %3d échec(s) sur %3d · plus longue interruption %5.1f s%s%s" % (
                sonde, len(echecs), len(s), pire, " · " + ", ".join(causes) if causes else "", " · %d réponse(s) servie(s) par le repli 0,6B" % replis if replis else ""))
    verdict = "✅ aucune interruption" if total_echecs == 0 else "⚠️  %d échec(s)" % total_echecs
    print("  %-52s %s  (action : %.0f s, %d mesures)" % (titre, verdict, duree_action, len(fenetre)), flush=True)
    for ligne in lignes:
        print(ligne, flush=True)
    return total_echecs


def attendre_deploiement(ns, nom, delai=900):
    kubectl("-n", ns, "rollout", "status", "deploy/" + nom, "--timeout=%ds" % delai, delai=delai + 30)


def phase(titre, action, attente, repos=20):
    debut = time.time()
    action()
    attente()
    duree = time.time() - debut
    time.sleep(repos)                    # le temps de voir un effet retardé
    return bilan(titre, debut, time.time(), duree)


def maj(ns, nom):
    return lambda: phase("mise à jour progressive : %s" % nom,
                         lambda: kubectl("-n", ns, "rollout", "restart", "deploy/" + nom), lambda: attendre_deploiement(ns, nom))


def panne(ns, selecteur, nom, libelle=None):
    def action():
        pod = kubectl("-n", ns, "get", "pods", "-l", selecteur, "--field-selector=status.phase=Running", "-o", "jsonpath={.items[0].metadata.name}").stdout.strip()
        kubectl("-n", ns, "delete", "pod", pod, "--grace-period=0", "--force")
        time.sleep(3)
    return lambda: phase("perte brutale d'un pod : %s" % (libelle or nom), action, lambda: attendre_deploiement(ns, nom))


def perte_de_la_base():
    print("  perte du pod PostgreSQL (la base repart vide, rien n'est relancé à la main)…", flush=True)
    debut = time.time()
    pod = kubectl("-n", "llm", "get", "pods", "-l", "app=postgres", "-o", "jsonpath={.items[0].metadata.name}").stdout.strip()
    kubectl("-n", "llm", "delete", "pod", pod, "--grace-period=0", "--force")
    retours = {}
    limite = debut + 15 * 60
    while time.time() < limite and len(retours) < len(SONDES):
        time.sleep(5)
        with VERROU:
            recents = [m for m in MESURES if m[0] > time.time() - 30]
        for sonde, _, _ in SONDES:
            s = [m for m in recents if m[1] == sonde][-4:]
            if sonde not in retours and len(s) >= 3 and all(m[2] for m in s[-3:]) and time.time() - debut > 45:
                retours[sonde] = s[-3][0] - debut
    time.sleep(30)
    fin = time.time()
    echecs = bilan("perte de PostgreSQL (base vide, réparation automatique)", debut, fin, fin - debut)
    for sonde, _, _ in SONDES:
        print("      %-24s %s" % (sonde, ("de nouveau stable après %4.0f s" % retours[sonde]) if sonde in retours else "PAS revenu en 15 minutes ❌"), flush=True)
    admins = kubectl("-n", "llm", "exec", "deploy/postgres", "--", "psql", "-U", "postgres", "-d", "openwebui", "-tAc",
                     "select count(*) filter (where role='admin'), count(*) filter (where role='admin' and email not like 'admin@%') from \"user\"").stdout.strip()
    print("      administrateurs après réparation : %s (attendu : 1|0, un seul et pas un invité)" % admins, flush=True)
    return len(retours) == len(SONDES) and admins == "1|0"


def main():
    series = sys.argv[1:] or ["maj", "pannes", "base"]
    print("Disponibilité de %s : un visiteur utilise le site pendant les opérations" % PUB, flush=True)
    if not nouvelle_session():
        print("  ❌ pas de session invitée"); sys.exit(1)
    fils = [threading.Thread(target=boucle, args=s, daemon=True) for s in SONDES]
    for f in fils:
        f.start()
    time.sleep(30)
    temoin = bilan("témoin : 30 s sans rien toucher", time.time() - 30, time.time(), 0)
    ok = True
    if "maj" in series:
        print("── 1. Mises à jour progressives", flush=True)
        for ns, nom in (("site", "article"), ("llm", "invite"), ("llm", "open-webui"), ("llm", "litellm"), ("llm", "llama-4b")):
            maj(ns, nom)()
    if "pannes" in series:
        print("── 2. Perte brutale d'un pod (briques en plusieurs exemplaires, puis en un seul)", flush=True)
        for ns, sel, nom, lib in (("site", "app=article", "article", None), ("llm", "app=invite", "invite", None), ("llm", "app=open-webui", "open-webui", None),
                                  ("llm", "app=litellm", "litellm", None), ("llm", "app=llama,modele=qwen3-4b", "llama-4b", "une copie du 4B"),
                                  ("llm", "app=llama,modele=qwen3-0.6b", "llama-0-6b", "le 0,6B (exemplaire unique)"),
                                  ("llm", "app=redis", "redis", "Redis du chat (exemplaire unique)"),
                                  ("llm", "app=redis-litellm", "redis-litellm", "Redis de LiteLLM (exemplaire unique)"),
                                  ("monitoring", "app=grafana", "grafana", "Grafana (exemplaire unique)"),
                                  ("monitoring", "app=prometheus", "prometheus", "Prometheus (exemplaire unique)")):
            panne(ns, sel, nom, lib)()
    if "base" in series:
        print("── 3. Perte de la base", flush=True)
        ok = perte_de_la_base() and ok
    FIN.set()
    print()
    print("Résultat : %s" % ("la base perdue s'est réparée seule ✅" if ok and "base" in series else "voir le détail ci-dessus" if ok else "réparation automatique incomplète ❌"))
    sys.exit(0 if ok and temoin == 0 else 1)


if __name__ == "__main__":
    main()
