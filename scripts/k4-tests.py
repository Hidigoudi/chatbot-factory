#!/usr/bin/env python3
"""Essais de bout en bout de K4 : côté visiteur par l'adresse publique, côté admin par tunnel vers LiteLLM.

Lancé par `bash scripts/k4.sh tester`, qui passe tout par l'environnement : K4_PUBLIC, K4_ADMIN, LITELLM_KEY, K4_WEBUI_URL,
K4_WEBUI_EMAIL, K4_WEBUI_PASSWORD, K4_SIGNUP, K4_INSECURE (1 = certificat staging). K4_RAFALE=1 ajoute la rafale de visiteurs.
N'affiche aucune clé. La clé de test dure 30 min, plafonne à 6 req/min et est révoquée à la fin.
"""
import json
import math
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

PUB = os.environ["K4_PUBLIC"].rstrip("/")
ADMIN = os.environ["K4_ADMIN"].rstrip("/")
MASTER = os.environ["LITELLM_KEY"]
WEB = os.environ.get("K4_WEBUI_URL") or PUB
SIGNUP_OUVERT = os.environ.get("K4_SIGNUP", "false") == "true"
WEBUI_EMAIL = os.environ.get("K4_WEBUI_EMAIL", "")
WEBUI_PWD = os.environ.get("K4_WEBUI_PASSWORD", "")

CTX = ssl.create_default_context()
if os.environ.get("K4_INSECURE") == "1":
    CTX.check_hostname = False
    CTX.verify_mode = ssl.CERT_NONE


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # on veut voir la redirection, pas la suivre


def ouvreur(suivre=True):
    gestionnaires = [urllib.request.HTTPSHandler(context=CTX)]
    if not suivre:
        gestionnaires.append(_SansRedirection())
    return urllib.request.build_opener(*gestionnaires)


def http(methode, url, corps=None, entetes=None, delai=60, suivre=True):
    """Renvoie (code, en-têtes, octets) ; code 0 si échec réseau."""
    donnees, h = None, dict(entetes or {})
    if corps is not None:
        donnees = corps if isinstance(corps, bytes) else json.dumps(corps).encode()
        h.setdefault("Content-Type", "application/json")
    requete = urllib.request.Request(url, data=donnees, method=methode, headers=h)
    try:
        with ouvreur(suivre).open(requete, timeout=delai) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:  # noqa: BLE001
        return 0, {}, str(e).encode()


echecs = 0


def verifier(nom, condition, detail=""):
    global echecs
    print(("  ✅ " if condition else "  ❌ ") + nom + (("  → " + detail) if detail else ""))
    if not condition:
        echecs += 1


def entete(ent, nom):
    """En-tête insensible à la casse : HTTP/1.1 et HTTP/2 ne l'écrivent pas pareil."""
    return next((v for k, v in ent.items() if k.lower() == nom.lower()), "")


def json_ou_vide(octets):
    try:
        return json.loads(octets)
    except Exception:  # noqa: BLE001
        return {}


def cosinus(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


host = PUB.split("://", 1)[1]

print("── 1. L'adresse publique, vue par un visiteur")
code, ent, corps = http("GET", PUB + "/")
# Les essais d'administration passent par un tunnel (WEB) : la connexion par mot de passe est fermée au public.
verifier("la page d'accueil répond (le chatbot)", code == 200 and b"<html" in corps.lower(), "HTTP %s" % code)
code, ent, _ = http("GET", "http://" + host + "/", suivre=False, delai=15)
verifier("http:// est redirigé vers https://", code in (301, 302, 307, 308) and entete(ent, "location").startswith("https://"), "HTTP %s → %s" % (code, entete(ent, "location") or "?"))
code, ent, _ = http("GET", PUB + "/v1/models")
verifier("en-tête HSTS présent (route de l'API)", bool(entete(ent, "strict-transport-security")), entete(ent, "strict-transport-security"))

print("── 2. Ce qui NE doit PAS être joignable depuis Internet")
code, _, corps = http("GET", PUB + "/v1/models")
verifier("/v1/models sans clé est refusé", code == 401, "HTTP %s" % code)
for chemin, methode in (("/key/generate", "POST"), ("/user/new", "POST"), ("/model/info", "GET"), ("/ui", "GET"), ("/metrics", "GET"), ("/health", "GET")):
    code, _, corps = http(methode, PUB + chemin, {} if methode == "POST" else None)
    verifier("%s %s ne révèle pas LiteLLM" % (methode, chemin), b"litellm" not in corps.lower() and b"sk-" not in corps, "HTTP %s" % code)

print("── 3. Une clé virtuelle temporaire (limitée à 6 requêtes/minute)")
code, _, corps = http("POST", ADMIN + "/key/generate", {
    "key_alias": "test-" + time.strftime("%H%M%S"), "models": ["qwen3-4b", "qwen3-embedding"], "duration": "30m",
    "rpm_limit": 6, "tpm_limit": 50000, "max_parallel_requests": 3}, {"Authorization": "Bearer " + MASTER})
cle = json_ou_vide(corps).get("key", "")
verifier("la clé est créée", code == 200 and cle.startswith("sk-"), "HTTP %s" % code)
if not cle:
    print("Impossible de continuer sans clé."); sys.exit(1)
auth = {"Authorization": "Bearer " + cle}

code, _, corps = http("GET", PUB + "/v1/models", entetes=auth)
modeles = [m.get("id") for m in json_ou_vide(corps).get("data", [])]
verifier("avec la clé : les deux modèles sont listés", {"qwen3-4b", "qwen3-embedding"} <= set(modeles), ", ".join(modeles))

print("── 4. Embeddings (le sens d'un texte, en nombres)")
phrases = ["Comment installer un cluster Kubernetes ?", "Les étapes pour déployer Kubernetes sur des serveurs", "Recette de la tarte aux pommes"]
t0 = time.time()
code, _, corps = http("POST", PUB + "/v1/embeddings", {"model": "qwen3-embedding", "input": phrases}, auth)
vecteurs = [d["embedding"] for d in json_ou_vide(corps).get("data", [])]
if len(vecteurs) == 3:
    proche, loin = cosinus(vecteurs[0], vecteurs[1]), cosinus(vecteurs[0], vecteurs[2])
    verifier("deux phrases de même sens sont plus proches qu'une phrase sans rapport", proche > loin + 0.05,
             "%d dimensions, proche=%.3f, éloignée=%.3f, %.1f s pour 3 textes" % (len(vecteurs[0]), proche, loin, time.time() - t0))
else:
    verifier("embeddings reçus", False, "HTTP %s : %s" % (code, corps[:200].decode("utf-8", "replace")))

print("── 5. Génération en streaming (le modèle de chat, par l'API publique)")
requete = urllib.request.Request(PUB + "/v1/chat/completions", method="POST", headers={**auth, "Content-Type": "application/json"}, data=json.dumps({
    "model": "qwen3-4b", "stream": True, "max_tokens": 60,
    "messages": [{"role": "user", "content": "En une phrase : à quoi sert Kubernetes ?"}]}).encode())
t0, premier, jetons, texte = time.time(), None, 0, ""
try:
    with ouvreur().open(requete, timeout=300) as r:
        for ligne in r:
            ligne = ligne.decode("utf-8", "replace").strip()
            if not ligne.startswith("data:") or ligne == "data: [DONE]":
                continue
            morceau = json_ou_vide(ligne[5:].encode())
            delta = (morceau.get("choices") or [{}])[0].get("delta", {}).get("content")
            if delta:
                jetons, texte = jetons + 1, texte + delta
                premier = premier or time.time()
    fin = time.time()
    vitesse = (jetons - 1) / (fin - premier) if premier and jetons > 1 else 0
    verifier("le texte arrive mot à mot", jetons > 3, "premier mot après %.2f s, ≈ %.1f jetons/s (%d morceaux)" % ((premier or fin) - t0, vitesse, jetons))
    print("       « %s »" % texte.strip().replace("\n", " ")[:160])
    debut = texte.lstrip().lower()
    verifier("la réponse ne contient pas la « réflexion » du modèle", not debut.startswith(("okay", "<think", "let me", "the user", "so,", "hmm")), "début : %r" % debut[:30])
except Exception as e:  # noqa: BLE001
    verifier("le texte arrive mot à mot", False, str(e)[:160])

print("── 6. Quota : la clé est limitée à 6 requêtes par minute")
codes = []
for _ in range(10):
    c, ent, corps = http("POST", PUB + "/v1/embeddings", {"model": "qwen3-embedding", "input": "ok"}, auth, delai=30)
    codes.append(c)
    if c == 429:
        break
verifier("au-delà du quota, la requête est refusée en 429 (pas mise en attente)", 429 in codes, "codes reçus : %s" % codes)
entetes_limite = sorted(k for k in ent if "ratelimit" in k.lower() or "retry" in k.lower())
print("       en-têtes de limitation renvoyés : %s" % (", ".join(entetes_limite) or "aucun"))

print("── 7. Révocation : une clé supprimée cesse de fonctionner immédiatement")
code, _, _ = http("POST", ADMIN + "/key/delete", {"keys": [cle]}, {"Authorization": "Bearer " + MASTER})
verifier("la clé est supprimée", code == 200, "HTTP %s" % code)
code, _, _ = http("GET", PUB + "/v1/models", entetes=auth)
verifier("la clé supprimée est refusée (401)", code == 401, "HTTP %s" % code)

print("── 8. Le chatbot (Open WebUI)")
code, _, corps = http("GET", PUB + "/api/config")
cfg = json_ou_vide(corps)
verifier("l'inscription est %s (configuration)" % ("ouverte" if SIGNUP_OUVERT else "fermée"), cfg.get("features", {}).get("enable_signup") is SIGNUP_OUVERT, "HTTP %s" % code)
code, _, corps = http("POST", PUB + "/api/v1/auths/signup", {"name": "Direct", "email": "direct-%s@example.com" % uuid.uuid4().hex[:6], "password": uuid.uuid4().hex})
verifier("créer un compte DIRECTEMENT depuis Internet est refusé (seul le service invité en crée)", code == 403, "HTTP %s" % code)
code, _, corps = http("POST", WEB + "/api/v1/auths/signin", {"email": WEBUI_EMAIL, "password": WEBUI_PWD})
jeton = json_ou_vide(corps).get("token", "")
verifier("l'administrateur se connecte", code == 200 and bool(jeton), "HTTP %s" % code)
if jeton:
    wa = {"Authorization": "Bearer " + jeton}
    # non-régression : premier compte d'une base neuve devenu admin (k4.sh, deployer)
    code, _, corps = http("GET", WEB + "/api/v1/users/all", entetes=wa)
    admins = [u.get("email") for u in json_ou_vide(corps).get("users", []) if u.get("role") == "admin"]
    verifier("il n'existe qu'UN administrateur, celui de la configuration (aucun invité administrateur)", admins == [WEBUI_EMAIL], "%d administrateur(s)" % len(admins))
    code, _, corps = http("GET", WEB + "/api/models", entetes=wa)
    ids = [m.get("id") for m in json_ou_vide(corps).get("data", [])]
    verifier("Open WebUI voit le modèle via LiteLLM", "qwen3-4b" in ids, ", ".join(map(str, ids))[:120])
    code, _, corps = http("POST", WEB + "/api/chat/completions", {"model": "qwen3-4b", "stream": False, "max_tokens": 40,
                          "messages": [{"role": "user", "content": "Réponds uniquement par le mot : prêt"}]}, wa, delai=300)
    reponse = ((json_ou_vide(corps).get("choices") or [{}])[0].get("message", {}) or {}).get("content", "")
    verifier("une conversation complète fonctionne (chatbot → LiteLLM → modèle)", code == 200 and bool(reponse), "« %s »" % reponse.strip()[:80])

    print("── 9. RAG : le chatbot retrouve une information dans un document (embeddings)")
    frontiere, nom = "----k4" + uuid.uuid4().hex, "labo-%s.txt" % uuid.uuid4().hex[:6]
    contenu = "Note interne du micro-lab.\nLe code secret du laboratoire est KIWI-4242.\nIl n'est connu que de l'équipe d'exploitation.\n"
    envoi = ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: text/plain\r\n\r\n%s\r\n--%s--\r\n" % (frontiere, nom, contenu, frontiere)).encode()
    code, _, corps = http("POST", WEB + "/api/v1/files/?process=true", envoi, {**wa, "Content-Type": "multipart/form-data; boundary=" + frontiere}, delai=120)
    fichier = json_ou_vide(corps).get("id", "")
    verifier("le document est reçu", code == 200 and bool(fichier), "HTTP %s" % code)
    if fichier:
        statut = ""
        for _ in range(45):
            code, _, corps = http("GET", WEB + "/api/v1/files/%s/process/status" % fichier, entetes=wa, delai=30)
            statut = json_ou_vide(corps).get("status", "")
            if statut in ("completed", "failed"):
                break
            time.sleep(2)
        verifier("il est découpé et transformé en vecteurs (par le modèle d'embeddings)", statut == "completed", "statut : %s" % (statut or code))
        code, _, corps = http("POST", WEB + "/api/chat/completions", {"model": "qwen3-4b", "stream": False, "max_tokens": 80,
                              "files": [{"type": "file", "id": fichier}],
                              "messages": [{"role": "user", "content": "Quel est le code secret du laboratoire ? Réponds avec le code seulement."}]}, wa, delai=300)
        reponse = ((json_ou_vide(corps).get("choices") or [{}])[0].get("message", {}) or {}).get("content", "")
        verifier("la réponse contient l'information du document", "KIWI-4242" in reponse.replace(" ", ""), "« %s »" % reponse.strip().replace("\n", " ")[:100])
        http("DELETE", WEB + "/api/v1/files/%s" % fichier, entetes=wa, delai=30)

print("── 10. Accès invité : arriver sur « / » et tomber directement dans le chat")
import re
crees = []   # comptes de test, supprimés à la fin


def jeton_depuis(page):
    m = re.search(r'localStorage\.token=("[^"]+")', page)
    return json.loads(m.group(1)) if m else None


code, ent, corps = http("GET", PUB + "/")
jeton = jeton_depuis(corps.decode("utf-8", "replace"))
verifier("sans cookie, « / » prépare une session invité (aucune page de connexion)", code == 200 and jeton is not None and "token=" in entete(ent, "set-cookie"), "HTTP %s" % code)
if jeton:
    inv = {"Authorization": "Bearer " + jeton}
    code, _, corps = http("GET", PUB + "/api/v1/auths/", entetes=inv)
    moi = json_ou_vide(corps); crees.append(moi.get("id"))
    verifier("le compte invité est un simple « utilisateur » (jamais administrateur)", code == 200 and moi.get("role") == "user", "rôle=%s" % moi.get("role"))
    code, _, corps = http("GET", PUB + "/", entetes={"Cookie": "token=" + jeton})
    verifier("avec sa session, « / » sert directement la page du chat", code == 200 and b"localStorage.token" not in corps and b"<html" in corps.lower(), "HTTP %s" % code)
    code, _, corps = http("POST", PUB + "/api/chat/completions", {"model": "auto", "stream": False, "max_tokens": 30, "messages": [{"role": "user", "content": "Bonjour !"}]}, inv, delai=300)
    rep = ((json_ou_vide(corps).get("choices") or [{}])[0].get("message", {}) or {}).get("content", "")
    verifier("l'invité peut discuter (modèle « auto »)", code == 200 and bool(rep), "« %s »" % rep.strip()[:60])
    code, _, _ = http("GET", PUB + "/api/v1/users/all", entetes=inv)
    verifier("l'invité n'a accès à aucune fonction d'administration", code in (401, 403), "HTTP %s" % code)
    fr, nom = "----inv" + uuid.uuid4().hex, "x.txt"
    envoi = ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: text/plain\r\n\r\nbonjour\r\n--%s--\r\n" % (fr, nom, fr)).encode()
    code, _, _ = http("POST", PUB + "/api/v1/files/", envoi, {**inv, "Content-Type": "multipart/form-data; boundary=" + fr})
    verifier("l'invité ne peut pas envoyer de fichier", code in (401, 403), "HTTP %s" % code)
code, ent, corps = http("GET", PUB + "/", entetes={"Cookie": "token=jeton-perime-apres-un-redemarrage"})
jeton2 = jeton_depuis(corps.decode("utf-8", "replace"))
verifier("une session périmée est remplacée automatiquement (pas de page de connexion)", code == 200 and jeton2 is not None, "HTTP %s" % code)
if jeton2:
    crees.append(json_ou_vide(http("GET", PUB + "/api/v1/auths/", entetes={"Authorization": "Bearer " + jeton2})[2]).get("id"))
if os.environ.get("K4_RAFALE") == "1":
    codes = []
    for _ in range(60):
        c, e, b = http("GET", PUB + "/", delai=30)
        codes.append(c)
        j2 = jeton_depuis(b.decode("utf-8", "replace")) if c == 200 else None
        if j2:
            crees.append(json_ou_vide(http("GET", PUB + "/api/v1/auths/", entetes={"Authorization": "Bearer " + j2})[2]).get("id"))
        if c == 503:
            break
    verifier("une rafale de nouveaux visiteurs est refusée proprement (503 « beaucoup de monde »), pas acceptée sans fin", 503 in codes, "%d créations avant le refus ; Retry-After=%s" % (codes.count(200), entete(e, "retry-after")))
if jeton and "wa" in dir():
    nettoyes = 0
    for uid in [c for c in crees if c]:
        c, _, _ = http("DELETE", WEB + "/api/v1/users/%s" % uid, entetes=wa, delai=30)
        nettoyes += 1 if c == 200 else 0
    print("       nettoyage : %d/%d comptes de test supprimés" % (nettoyes, len([c for c in crees if c])))

print("── 11. Les constats de la revue de sécurité du 02/12, rejoués")
code, ent, corps = http("GET", PUB + "/")
j11 = jeton_depuis(corps.decode("utf-8", "replace"))
if j11:
    a11 = {"Authorization": "Bearer " + j11}
    crees.append(json_ou_vide(http("GET", PUB + "/api/v1/auths/", entetes=a11)[2]).get("id"))
    code, ent, corps = http("GET", PUB + "/api/v1/auths/", entetes={"Cookie": "token=" + j11, "Origin": "https://1-2-3-4.sslip.io"})
    verifier("un AUTRE site ne peut pas lire la session d'un visiteur (CORS)", entete(ent, "access-control-allow-origin") not in ("https://1-2-3-4.sslip.io", "*"),
             "allow-origin=%r" % entete(ent, "access-control-allow-origin"))
    for nom, methode, chemin, corps_req in (("recherche d'utilisateurs", "GET", "/api/v1/users/search?query=admin", None),
                                            ("liste des utilisateurs", "GET", "/api/v1/users/", None),
                                            ("modification de profil (redirection ouverte)", "POST", "/api/v1/auths/update/profile", {"name": "x", "profile_image_url": "https://example.com/"}),
                                            ("transcription audio", "POST", "/api/v1/audio/transcriptions", {}),
                                            ("chat par /openai/ (contournement du plafond)", "POST", "/openai/chat/completions", {"model": "qwen3-0.6b", "max_tokens": 2, "messages": [{"role": "user", "content": "ok"}]}),
                                            ("chat par /api/v1/chat/ (contournement du plafond)", "POST", "/api/v1/chat/completions", {"model": "qwen3-0.6b", "max_tokens": 2, "messages": [{"role": "user", "content": "ok"}]}),
                                            # écritures en base sans passer par le modèle
                                            ("création de dossier", "POST", "/api/v1/folders/", {"name": "x"}),
                                            ("note de réponse (copie de la conversation)", "POST", "/api/v1/evaluations/feedback", {"type": "rating", "data": {}}),
                                            ("création de note", "POST", "/api/v1/notes/create", {"title": "x"}),
                                            ("création de canal", "POST", "/api/v1/channels/create", {"name": "x"})):
        code, _, _ = http(methode, PUB + chemin, corps_req, a11)
        verifier("fermé au public : " + nom, code == 403, "HTTP %s" % code)
    code, _, _ = http("POST", PUB + "/api/v1/chats/new", {"chat": {"title": "essai", "messages": []}}, a11)
    verifier("les conversations d'un invité ne sont PAS enregistrées (conversations temporaires imposées)", code in (401, 403, 404), "HTTP %s" % code)
    # Écritures en liste blanche (message, fin, arrêt, fuseau horaire) ; tout le reste doit être refusé.
    for nom, chemin, corps_req in (("réglages de plusieurs Mo (remplissage de la base)", "/api/v1/users/user/settings/update", {"ui": {"x": "y" * 2_000_000}}),
                                   ("embeddings (calcul pour n'importe qui)", "/api/embeddings", {"model": "qwen3-embedding", "input": "x"}),
                                   ("chat SANS plafond par l'API compatible Anthropic", "/api/v1/messages", {"model": "qwen3-0.6b", "max_tokens": 3000, "messages": [{"role": "user", "content": "x"}]}),
                                   ("chat SANS plafond par /api/message", "/api/message", {"model": "qwen3-0.6b", "max_tokens": 3000, "messages": [{"role": "user", "content": "x"}]})):
        code, _, _ = http("POST", PUB + chemin, corps_req, a11)
        verifier("écriture non prévue refusée à la passerelle : " + nom, code in (403, 404), "HTTP %s" % code)
    code, _, _ = http("POST", PUB + "/api/chat/completions", {"model": "auto", "messages": [{"role": "user", "content": "x" * 2_000_000}]}, a11)
    verifier("un message de 2 Mo est refusé à la passerelle (taille maximale 256 Kio)", code == 413, "HTTP %s" % code)
    code, _, _ = http("POST", PUB + "/api/v1/auths/update/timezone", {"timezone": "Europe/Paris"}, a11)
    verifier("une écriture prévue passe (fuseau horaire de l'interface)", code == 200, "HTTP %s" % code)
    code, _, _ = http("POST", PUB + "/api/v1/auths/update/timezone", {"timezone": "x" * 4096}, a11)
    verifier("un « fuseau horaire » de 4 Kio est refusé (route à part, 1 Kio au plus)", code == 413, "HTTP %s" % code)
    moi11 = json_ou_vide(http("GET", PUB + "/api/v1/auths/", entetes=a11)[2]).get("id", "")
    for suffixe in ("info", "active"):
        code, _, _ = http("GET", PUB + "/api/v1/users/%s/%s" % (moi11, suffixe), entetes=a11)
        verifier("fermé au public : fiche d'un compte (/users/<id>/%s : e-mail, rôle, activité)" % suffixe, code == 403, "HTTP %s" % code)
    code, _, _ = http("GET", PUB + "/api/v1/users/%s/profile/image" % moi11, entetes=a11)
    verifier("les avatars restent visibles (/users/<id>/profile/image)", code == 200, "HTTP %s" % code)
    # Vraie poignée de main websocket, 101 attendu.
    import base64, socket
    hote = PUB.split("://", 1)[1].split("/")[0]
    try:
        with socket.create_connection((hote, 443), timeout=15) as brut, CTX.wrap_socket(brut, server_hostname=hote) as s:
            s.sendall(("GET /ws/socket.io/?EIO=4&transport=websocket HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (hote, base64.b64encode(os.urandom(16)).decode())).encode())
            premiere = s.recv(200).split(b"\r\n", 1)[0].decode("latin-1")
    except Exception as e:  # noqa: BLE001
        premiere = "erreur : %s" % e
    verifier("le canal temps réel du chat (websocket) s'ouvre", " 101 " in premiere + " ", premiere)
    # Une centaine de requêtes simultanées, comme un navigateur : le disjoncteur ne doit en refuser aucune.
    fichiers = sorted(set(re.findall(r'/_app/immutable/[^"]+\.js', http("GET", PUB + "/auth?connexion")[2].decode("utf-8", "replace"))))[:40]
    import subprocess, tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".cfg") as cfg:   # curl -Z multiplexe sur une seule connexion HTTP/2, comme un navigateur
        cfg.write("".join('url = "%s%s"\noutput = "/dev/null"\nwrite-out = "%%{http_code}\\n"\n' % (PUB, u) for u in fichiers * 3)); cfg.flush()
        sortie = subprocess.run(["curl", "-s", "-Z", "--parallel-max", "120", "--http2", "-K", cfg.name], capture_output=True, text=True, timeout=120).stdout
    codes = [int(c) for c in sortie.split() if c.isdigit()]
    verifier("charger l'interface (%d fichiers en parallèle) : aucun refus du disjoncteur" % len(codes), codes.count(200) == len(codes), "%d en 200, %d en 503" % (codes.count(200), codes.count(503)))
    # En streaming, comme le chat : le load balancer coupe une connexion muette au bout de ~50 s.
    t0, morceaux, fin = time.time(), 0, None
    requete = urllib.request.Request(PUB + "/api/chat/completions", method="POST", headers={**a11, "Content-Type": "application/json"}, data=json.dumps({
        "model": "qwen3-0.6b", "stream": True, "max_tokens": 3000,
        "messages": [{"role": "user", "content": "Écris une histoire très très longue, d'au moins 5000 mots, sur un dragon."}]}).encode())
    internes = ["?"]
    try:
        with ouvreur().open(requete, timeout=400) as r:
            internes = sorted(k.lower() for k in r.headers.keys() if k.lower().startswith(("x-litellm", "llm_provider", "x-process-time")))
            for ligne in r:
                ligne = ligne.decode("utf-8", "replace").strip()
                if ligne.startswith("data:") and ligne != "data: [DONE]":
                    m = json_ou_vide(ligne[5:].encode())
                    ch = (m.get("choices") or [{}])[0]
                    if (ch.get("delta") or {}).get("content"):
                        morceaux += 1
                    fin = ch.get("finish_reason") or fin
    except Exception as e:  # noqa: BLE001
        fin = "erreur : %s" % str(e)[:60]
    verifier("un invité qui demande 3 000 jetons en obtient au plus 1 024", 0 < morceaux <= 1030, "%d morceaux (≈ jetons) en %.0f s, fin : %s" % (morceaux, time.time() - t0, fin))
    verifier("aucun en-tête interne (x-litellm-*, llm_provider-*, x-process-time) ne sort vers le visiteur", internes == [], ", ".join(internes) or "aucun")
    # Le filtre du chat (v3) : liste blanche du corps, et 2 générations au plus lancées par compte sur 3 s.
    def court(extra):
        time.sleep(3.5)                      # hors de la fenêtre du compteur de rafale
        corps_req = {"model": "qwen3-0.6b", "stream": False, "messages": [{"role": "user", "content": "Compte de 1 à 50, séparés par des virgules."}]}
        corps_req.update(extra)
        code, _, corps = http("POST", PUB + "/api/chat/completions", corps_req, a11, delai=120)
        d = json_ou_vide(corps)
        return code, len(d.get("choices") or []), (d.get("usage") or {}).get("completion_tokens")
    code, choix, jetons = court({"max_tokens": 1, "n_predict": 12})
    verifier("n_predict ne contourne plus max_tokens (1 demandé)", code == 200 and jetons == 1, "HTTP %s, %s jeton(s)" % (code, jetons))
    code, choix, jetons = court({"max_tokens": 4, "n": 3})
    verifier("n: 3 ne donne qu'une réponse (une seule place du moteur)", code == 200 and choix == 1, "HTTP %s, %s réponse(s)" % (code, choix))
    time.sleep(3.5)
    resultats = []
    def un():
        resultats.append(http("POST", PUB + "/api/chat/completions", {"model": "qwen3-0.6b", "stream": False, "max_tokens": 2,
                                                                       "messages": [{"role": "user", "content": "ok"}]}, a11, delai=120)[0])
    fils = [threading.Thread(target=un) for _ in range(4)]
    [f.start() for f in fils]; [f.join() for f in fils]
    verifier("4 générations lancées d'un coup par un même compte : 2 servies, les autres refusées", sorted(resultats) == [200, 200, 400, 400], "codes %s" % sorted(resultats))
    http("DELETE", WEB + "/api/v1/users/%s" % crees[-1], entetes=wa, delai=30) if "wa" in dir() and crees[-1] else None

print()
print("Résultat : %s" % ("tout est conforme ✅" if not echecs else "%d écart(s) ❌" % echecs))
sys.exit(1 if echecs else 0)
