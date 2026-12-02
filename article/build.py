#!/usr/bin/env python3
"""Assemble l'article FR et EN servi par le cluster : schémas SVG, images d'aperçu, sitemap.

    python3 -I article/build.py --hote 203-0-113-7.sslip.io     # d'habitude lancé par scripts/site.sh

Entrées : fr.html et en.html (texte avec des marqueurs {{schema:nom}}), plus ce fichier (gabarit, CSS, schémas).
Sorties dans article/ : index.html, index-en.html, apercu-fr.png, apercu-en.png, favicon.svg, sitemap.xml, robots.txt.
Bibliothèque standard, plus Pillow pour les aperçus.
"""
import argparse
import base64
import hashlib
import html
import json
import os
import re

ICI = os.path.dirname(os.path.abspath(__file__))
DATE = "2026-12-02"

# Textes propres à chaque langue
LANGUES = {
    "fr": {
        "fichier": "index.html", "chemin": "/article/", "locale": "fr_FR",
        "titre": "J'ai reconstruit l'usine cachée derrière un chatbot. Sans GPU, pour 12 centimes de l'heure.",
        "titre_court": "L'usine cachée derrière un chatbot, reconstruite pour 12 centimes de l'heure",
        "description": "Le récit d'un micro-lab d'inférence : Kubernetes, petits modèles sur CPU, passerelle d'API avec quotas, "
                       "routeur de modèles, sécurité, supervision publique, mises à jour sans coupure. Chaque choix argumenté, chaque chiffre mesuré ou sourcé.",
        "pile": "Les briques du lab", "sommaire": "Sommaire", "lecture_txt": "lecture complète ≈ {} min, l'essentiel en 1 min", "partie": "Partie",
        "vers_haut": "↑ Haut de page", "vers_haut_aria": "Revenir en haut de la page", "lat_haut": "L'essentiel en une minute", "lat_essayer": "🧭 Avant d'essayer le chat", "ancre_essayer": "essayer",
        "parties": [("Le projet", ["pourquoi", "architecture", "grands"]), ("Les fondations", ["kubernetes", "inference", "moteur"]),
                    ("Servir les requêtes", ["entree", "api", "routage", "chat", "rag"]), ("Protéger", ["securite", "abus"]),
                    ("Exploiter", ["supervision", "fiabilite", "cout"]), ("Le bilan", ["lecons", "echelle", "reproduire", "limites"])],
        "courts": {"pourquoi": "Pourquoi ce lab", "architecture": "Vue d'ensemble et choix", "grands": "Ce que publient les grands",
                   "kubernetes": "Pourquoi Kubernetes", "inference": "L'inférence en 5 minutes", "moteur": "Le moteur llama.cpp",
                   "entree": "La porte d'entrée", "api": "La passerelle d'API", "routage": "Routage et effort", "chat": "Le chat",
                   "rag": "Embeddings et RAG", "securite": "La sécurité", "abus": "Quotas et abus", "supervision": "La supervision",
                   "fiabilite": "Mises à jour sans coupure", "cout": "Le coût", "lecons": "Dix-sept pièges", "echelle": "Passer à l'échelle",
                   "reproduire": "Reproduire", "limites": "Les limites"},
        "nav": [("💬 Le chat", "/", False), ("📖 L'article", "/article/", False), ("📊 État du service", "/status/", False),
                ("☕ Soutenir", "https://ko-fi.com/hidigoudi", True), ("🌐 L'auteur", "https://matthieu.meurillon.net/", True)],
        "nom_langue": "Français", "titre_langue": "Lire en français", "groupe_langue": "Langue de l'article",
        "autre_langue": ("Read this article in English →", "/article/en/"), "pied": "Écrit en décembre 2026. Le lab tourne jusqu'à la fin du mois.",
        "lecture": "min de lecture", "apercu_sous": "Kubernetes · CPU sans GPU · quotas · routeur · sécurité · supervision",
        "apercu_puces": ["≈ 14 jetons/s sur CPU", "10 personnes à la fois, 0 erreur", "2 modèles routés", "≤ 85 € les 30 jours"],
    },
    "en": {
        "fichier": "index-en.html", "chemin": "/article/en/", "locale": "en_US",
        "titre": "I rebuilt the hidden factory behind a chatbot. No GPU, €0.12 an hour.",
        "titre_court": "The hidden factory behind a chatbot, rebuilt for €0.12 an hour",
        "description": "The story of an inference micro-lab: Kubernetes, small models on CPU, an API gateway with quotas, "
                       "a model router, security, public monitoring and zero-downtime updates. Every choice argued, every figure measured or sourced.",
        "pile": "The lab's building blocks", "sommaire": "Contents", "lecture_txt": "full read ≈ {} min, the gist in 1 min", "partie": "Part",
        "vers_haut": "↑ Back to top", "vers_haut_aria": "Back to the top of the page", "lat_haut": "The gist in one minute", "lat_essayer": "🧭 Before you try the chat", "ancre_essayer": "try",
        "parties": [("The project", ["why", "architecture", "big-players"]), ("The foundations", ["kubernetes", "inference", "engine"]),
                    ("Serving requests", ["entry", "api", "routing", "chat", "rag"]), ("Protecting it", ["security", "abuse"]),
                    ("Running it", ["monitoring", "reliability", "cost"]), ("The takeaways", ["lessons", "scale", "reproduce", "limits"])],
        "courts": {"why": "Why this lab", "architecture": "Big picture and choices", "big-players": "What the big players publish",
                   "kubernetes": "Why Kubernetes", "inference": "Inference in 5 minutes", "engine": "The llama.cpp engine",
                   "entry": "The front door", "api": "The API gateway", "routing": "Routing and effort", "chat": "The chat",
                   "rag": "Embeddings and RAG", "security": "Security", "abuse": "Quotas and abuse", "monitoring": "Monitoring",
                   "reliability": "Zero-downtime updates", "cost": "The cost", "lessons": "Seventeen traps", "scale": "Scaling up",
                   "reproduce": "Reproduce it", "limits": "The limits"},
        "nav": [("💬 Chat", "/", False), ("📖 Article", "/article/en/", False), ("📊 Service status", "/status/", False),
                ("☕ Support", "https://ko-fi.com/hidigoudi", True), ("🌐 Author", "https://matthieu.meurillon.net/", True)],
        "nom_langue": "English", "titre_langue": "Read in English", "groupe_langue": "Article language",
        "autre_langue": ("Lire cet article en français →", "/article/"), "pied": "Written in December 2026. The lab runs until the end of the month.",
        "lecture": "min read", "apercu_sous": "Kubernetes · CPU, no GPU · quotas · router · security · monitoring",
        "apercu_puces": ["≈ 14 tokens/s on CPU", "10 people at once, 0 errors", "2 routed models", "≤ €85 per 30 days"],
    },
}

# Dessin SVG
def esc(t):
    return html.escape(t, quote=True)


class Schema:
    """Couleurs prises dans les variables CSS de la page : le schéma suit le thème."""

    def __init__(self, ident, largeur, hauteur, titre):
        self.id, self.l, self.h, self.titre, self.elements = ident, largeur, hauteur, titre, []

    def zone(self, x, y, w, h, nom, teinte):
        self.elements.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" class="z z-{teinte}"/>'
                             f'<text x="{x + 12}" y="{y + 18}" class="z-nom z-nom-{teinte}">{esc(nom)}</text>')

    def boite(self, x, y, w, h, texte, sous=None, classe="b"):
        cy = y + h / 2 - (7 if sous else 0)
        s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" class="{classe}"/>'
        s += f'<text x="{x + w / 2}" y="{cy + 4.5}" text-anchor="middle" class="t">{esc(texte)}</text>'
        if sous:
            s += f'<text x="{x + w / 2}" y="{cy + 20}" text-anchor="middle" class="st">{esc(sous)}</text>'
        self.elements.append(s)

    def texte(self, x, y, t, classe="st", ancre="start"):
        self.elements.append(f'<text x="{x}" y="{y}" text-anchor="{ancre}" class="{classe}">{esc(t)}</text>')

    def fleche(self, points, etiquette=None, pos=None, pointille=False, classe="f"):
        d = "M" + " L".join(f"{a},{b}" for a, b in points)
        self.elements.append(f'<path d="{d}" class="{classe}{" fp" if pointille else ""}" marker-end="url(#{self.id}-p)"/>')
        if etiquette:
            ex, ey = pos or ((points[0][0] + points[-1][0]) / 2 + 6, (points[0][1] + points[-1][1]) / 2)
            self.elements.append(f'<text x="{ex}" y="{ey}" class="fe">{esc(etiquette)}</text>')

    def brut(self, s):
        self.elements.append(s)

    def rendre(self):
        return (f'<svg class="schema" viewBox="0 0 {self.l} {self.h}" role="img" aria-labelledby="{self.id}-t">'
                f'<title id="{self.id}-t">{esc(self.titre)}</title><defs><marker id="{self.id}-p" viewBox="0 0 10 10" refX="9" refY="5" '
                f'markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="pointe"/></marker></defs>'
                + "".join(self.elements) + "</svg>")


L = {  # libellés des schémas
    "fr": {
        "arch": "Architecture du micro-lab", "visiteur": "Visiteur", "navigateur": "navigateur", "lb": "Load balancer", "lb_s": "Infomaniak · IP publique",
        "gw": "Envoy Gateway", "gw_s": "HTTPS · routes · liste blanche · plafonds", "z_edge": "entrée · proxys dans « envoy-gateway-system »", "owui_route": "/api · /ws", "z_llm": "espace « llm »", "z_mon": "espace « monitoring »",
        "z_site": "espace « site »", "invite": "Service invité", "invite_s": "compte jetable", "owui": "Open WebUI ×2", "owui_s": "le chat, sans état",
        "litellm": "LiteLLM ×2", "litellm_s": "clés · quotas · routeur", "pg": "PostgreSQL", "pg_s": "+ pgvector", "redis": "Redis ×2", "redis_s": "chat · compteurs LiteLLM",
        "m06": "Qwen3-0.6B", "m06_s": "rapide · pool inference", "m4": "Qwen3-4B ×2", "m4_s": "principal · pool inference", "emb": "Embeddings", "emb_s": "Qwen3-Embedding",
        "graf": "Grafana", "graf_s": "public · lecture seule", "prom": "Prometheus", "prom_s": "privé · toutes les 5 s", "sondes": "Sondes", "sondes_s": "testent le site comme un visiteur", "sep": " : ",
        "nginx": "nginx", "nginx_s": "cet article", "mesures": "mesures", "sonde": "sonde",
        "cluster": "Le cluster et ses deux pools", "cl": "Cluster Kubernetes (Infomaniak, géré)", "cp": "Plan de contrôle", "cp_s": "géré par l'hébergeur : API, ordonnanceur",
        "ps": "Pool « system » · 2 × (4 vCPU, 8 Go)", "pi": "Pool « inference » · 1 à 2 × (4 vCPU, 16 Go)",
        "noeuds_s": [("Nœud system 1", ["Envoy · Open WebUI · LiteLLM · invité · article", "+ Prometheus · Grafana · sondes"]),
                     ("Nœud system 2", ["Envoy · Open WebUI · LiteLLM · invité · article", "+ PostgreSQL · Redis du chat · Redis de LiteLLM"])],
        "noeuds_i": [("Nœud inference 1", ["Qwen3-4B, copie 1 · 3 cœurs, 9 Gio réservés", "+ Qwen3-0.6B (priorité basse)"]),
                     ("Nœud inference 2", ["Qwen3-4B, copie 2 · 3 cœurs, 9 Gio réservés", "+ embeddings (priorité basse)"])],
        "ns": "Pod Security « restricted » :", "ns_base": "« baseline » : envoy-gateway-system, cert-manager",
        "prefill": "Lecture puis écriture", "pf": "Lecture de la question (prefill)", "pf_s": "tout d'un coup : du calcul", "ttft": "premier mot (TTFT)",
        "dec": "Écriture (decode) : un jeton à la fois, chacun relit tout le modèle en mémoire", "jetons": ["Le", " modèle", " écrit", " un", " jeton", " à", " la", " fois", "…"],
        "bp": "Vitesse × taille : la bande passante mémoire", "bp_l": "≈ 38 Go/s : la mémoire relue par seconde, avec 3 cœurs",
        "bp1": "Qwen3-4B · Q4_K_M (≈ 5 bits) · 2,50 Go", "bp2": "Qwen3-1.7B · Q8_0 (≈ 8,5 bits) · 1,83 Go", "bp1_v": "15,2 jetons/s × 2,50 Go = 38,0 Go/s", "bp2_v": "20,5 jetons/s × 1,83 Go = 37,5 Go/s",
        "rt": "Le routeur de complexité", "q": "Votre question", "score": "Score de complexité", "score_s": "règles locales, < 1 ms",
        "tiers": [("SIMPLE", "Qwen3-0.6B, sans réflexion", "court ou « traduis », sans mot-clé de code ni de raisonnement"),
                  ("MEDIUM", "Qwen3-4B, sans réflexion", "le reste, dont un seul mot-clé de code ou de raisonnement"),
                  ("COMPLEX", "Qwen3-4B + 192 jetons de réflexion", "au moins deux mots-clés de code"),
                  ("REASONING", "Qwen3-4B + 512 jetons de réflexion", "au moins deux marqueurs : « étape par étape », « démontre »…")],
        "replis": "Repli : si le 4B échoue, le 0,6B répond à sa place ; deux échecs en 20 s écartent le 4B pendant 20 s",
        "inv": "Le parcours d'un visiteur", "lanes": ["Navigateur", "Passerelle + service invité", "Open WebUI"],
        "msgs": ["GET /  (pas de session)", "crée un compte jetable", "session (jeton)", "« Préparation… » : enregistre la session",
                 "GET /  (avec la session)", "session valable ?", "oui : page du chat", "POST inscription directe", "403 : refusé"],
        "def": "La défense en profondeur", "couches": [("1 · Passerelle", "HTTPS, liste blanche des écritures, refus directs, plafonds"),
                                                       ("2 · Applications", "clés, quotas, filtre du chat, CORS strict"),
                                                       ("3 · Réseau", "refus par défaut, seuls les flux utiles"),
                                                       ("4 · Pods applicatifs", "non-root, lecture seule, sans jeton d'API"),
                                                       ("5 · Chaîne d'approvisionnement", "empreintes, sha256, signature vérifiée une fois, à la main")], "coeur": "données et modèles",
        "roll": "La mise à jour progressive, une instance à la fois", "inst": ["instance A (ancienne)", "instance B (ancienne)", "instance C (nouvelle)", "instance D (nouvelle)"],
        "demarre": "démarre", "sert": "sert", "arret": "s'arrête en douceur", "temps": "temps →",
        "roll_note": "maxSurge 0, maxUnavailable 1 : jamais plus d'une instance arrêtée · mesuré en production : 0 échec",
        "ech": "Passer à l'échelle : ce qui casse en premier, et la réponse",
        "ech_tetes": ["PALIER DE TRAFIC ↓", "CE QUI CASSE EN PREMIER", "LA RÉPONSE"],
        "ech_lignes": [
            (("Au départ", "1 nœud d'inférence"), ("2 emplacements pour le 4B", "≈ 6 réponses par minute, au mieux"),
             ("Refuser vite : 429 ou 503", "plutôt qu'une file d'attente invisible")),
            (("× 2 : fait le 2/12", "+ 1 nœud ≈ 18 €/mois"), ("Un seul exemplaire du 4B", "10 personnes : 8 refus, 3 coupures"),
             ("2 copies × 4 emplacements", "10 personnes : 0 erreur (mesuré)")),
            (("× 10", "des instances partout"), ("Des compteurs locaux", "une limite par instance, × N instances"),
             ("Des compteurs partagés (Redis)", "et un autoscaling sur la file d'attente")),
            (("× 100", "le CPU ne suit plus"), ("Démarrage à froid, base unique", "70 s par pod ; un seul PostgreSQL"),
             ("GPU, avec vLLM ou SGLang", "capacité réservée, base répliquée")),
            (("Les très grands", "millions d'utilisateurs"), ("La mémoire des GPU", "chaque Go et chaque milliseconde comptent"),
             ("Lecture et écriture séparées", "routage selon le cache, plusieurs régions")),
        ],
    },
    "en": {
        "arch": "Micro-lab architecture", "visiteur": "Visitor", "navigateur": "browser", "lb": "Load balancer", "lb_s": "Infomaniak · public IP",
        "gw": "Envoy Gateway", "gw_s": "HTTPS · routes · allowlist · limits", "z_edge": "entrance · proxies in \"envoy-gateway-system\"", "owui_route": "/api · /ws", "z_llm": "\"llm\" namespace", "z_mon": "\"monitoring\" namespace",
        "z_site": "\"site\" namespace", "invite": "Guest service", "invite_s": "throwaway account", "owui": "Open WebUI ×2", "owui_s": "the chat, stateless",
        "litellm": "LiteLLM ×2", "litellm_s": "keys · quotas · router", "pg": "PostgreSQL", "pg_s": "+ pgvector", "redis": "Redis ×2", "redis_s": "chat · LiteLLM counters",
        "m06": "Qwen3-0.6B", "m06_s": "fast · inference pool", "m4": "Qwen3-4B ×2", "m4_s": "main · inference pool", "emb": "Embeddings", "emb_s": "Qwen3-Embedding",
        "graf": "Grafana", "graf_s": "public · read-only", "prom": "Prometheus", "prom_s": "private · every 5 s", "sondes": "Probes", "sondes_s": "test the site like a visitor", "sep": ": ",
        "nginx": "nginx", "nginx_s": "this article", "mesures": "metrics", "sonde": "probe",
        "cluster": "The cluster and its two pools", "cl": "Kubernetes cluster (Infomaniak, managed)", "cp": "Control plane", "cp_s": "run by the provider: API, scheduler",
        "ps": "\"system\" pool · 2 × (4 vCPUs, 8 GB)", "pi": "\"inference\" pool · 1 to 2 × (4 vCPUs, 16 GB)",
        "noeuds_s": [("system node 1", ["Envoy · Open WebUI · LiteLLM · guest · article", "+ Prometheus · Grafana · probes"]),
                     ("system node 2", ["Envoy · Open WebUI · LiteLLM · guest · article", "+ PostgreSQL · chat Redis · LiteLLM Redis"])],
        "noeuds_i": [("inference node 1", ["Qwen3-4B, copy 1 · 3 cores, 9 GiB reserved", "+ Qwen3-0.6B (low priority)"]),
                     ("inference node 2", ["Qwen3-4B, copy 2 · 3 cores, 9 GiB reserved", "+ embeddings (low priority)"])],
        "ns": "Pod Security \"restricted\":", "ns_base": "\"baseline\": envoy-gateway-system, cert-manager",
        "prefill": "Reading, then writing", "pf": "Reading the question (prefill)", "pf_s": "all at once: compute", "ttft": "first word (TTFT)",
        "dec": "Writing (decode): one token at a time, each one rereads the whole model from memory", "jetons": ["The", " model", " writes", " one", " token", " at", " a", " time", "…"],
        "bp": "Speed × size: memory bandwidth", "bp_l": "≈ 38 GB/s: memory reread per second, with 3 cores",
        "bp1": "Qwen3-4B · Q4_K_M (≈ 5 bits) · 2.50 GB", "bp2": "Qwen3-1.7B · Q8_0 (≈ 8.5 bits) · 1.83 GB", "bp1_v": "15.2 tokens/s × 2.50 GB = 38.0 GB/s", "bp2_v": "20.5 tokens/s × 1.83 GB = 37.5 GB/s",
        "rt": "The complexity router", "q": "Your question", "score": "Complexity score", "score_s": "local rules, < 1 ms",
        "tiers": [("SIMPLE", "Qwen3-0.6B, no reasoning", "short or \"translate\", with no code or reasoning keyword"),
                  ("MEDIUM", "Qwen3-4B, no reasoning", "the rest, including a single code or reasoning keyword"),
                  ("COMPLEX", "Qwen3-4B + 192 reasoning tokens", "at least two code keywords"),
                  ("REASONING", "Qwen3-4B + 512 reasoning tokens", "at least two markers: \"step by step\", \"think through\"…")],
        "replis": "Fallback: if the 4B fails, the 0.6B answers instead; two failures within 20 s set the 4B aside for 20 s",
        "inv": "A visitor's journey", "lanes": ["Browser", "Gateway + guest service", "Open WebUI"],
        "msgs": ["GET /  (no session)", "creates a throwaway account", "session (token)", "\"Getting ready…\": stores the session",
                 "GET /  (with the session)", "session valid?", "yes: the chat page", "POST direct sign-up", "403: refused"],
        "def": "Defense in depth", "couches": [("1 · Gateway", "HTTPS, write allowlist, direct denials, limits"),
                                              ("2 · Applications", "keys, quotas, chat filter, strict CORS"),
                                              ("3 · Network", "default deny, only the flows that are needed"),
                                              ("4 · Application pods", "non-root, read-only, no API token"),
                                              ("5 · Supply chain", "digests, sha256, signature checked once, by hand")], "coeur": "data and models",
        "roll": "The rolling update, one instance at a time", "inst": ["instance A (old)", "instance B (old)", "instance C (new)", "instance D (new)"],
        "demarre": "starting", "sert": "serving", "arret": "graceful stop", "temps": "time →",
        "roll_note": "maxSurge 0, maxUnavailable 1: never more than one instance down · measured in production: 0 failures",
        "ech": "Scaling up: what breaks first, and the answer",
        "ech_tetes": ["TRAFFIC LEVEL ↓", "WHAT BREAKS FIRST", "THE ANSWER"],
        "ech_lignes": [
            (("At the start", "1 inference node"), ("2 slots for the 4B", "≈ 6 answers a minute, at best"),
             ("Refuse fast: 429 or 503", "rather than an invisible queue")),
            (("× 2: done on Dec 2", "+1 node ≈ €18/month"), ("A single copy of the 4B", "10 people: 8 refused, 3 cut off"),
             ("2 copies × 4 slots", "10 people: 0 errors (measured)")),
            (("× 10", "instances everywhere"), ("Local counters", "one limit per instance, × N instances"),
             ("Shared counters (Redis)", "and autoscaling on the queue")),
            (("× 100", "CPUs can't keep up"), ("Cold starts, a single database", "70 s per pod; one PostgreSQL"),
             ("GPUs, with vLLM or SGLang", "reserved capacity, replicated database")),
            (("The very largest", "millions of users"), ("GPU memory", "every GB and every millisecond counts"),
             ("Prefill and decode split", "cache-aware routing, several regions")),
        ],
    },
}


def schema_architecture(t):
    s = Schema("archi", 860, 560, t["arch"])
    s.zone(450, 0, 400, 88, t["z_edge"], "edge")
    s.zone(10, 108, 562, 444, t["z_llm"], "llm")
    s.zone(586, 108, 264, 300, t["z_mon"], "mon")
    s.zone(586, 424, 264, 128, t["z_site"], "site")
    s.boite(20, 22, 150, 48, t["visiteur"], t["navigateur"])
    s.boite(220, 22, 190, 48, t["lb"], t["lb_s"])
    s.boite(464, 28, 372, 48, t["gw"], t["gw_s"], "b fort")
    s.fleche([(170, 46), (218, 46)])
    s.fleche([(410, 46), (462, 46)])
    s.boite(30, 140, 170, 50, t["invite"], t["invite_s"])
    s.boite(30, 232, 170, 56, t["owui"], t["owui_s"], "b fort")
    s.boite(262, 232, 180, 56, t["litellm"], t["litellm_s"], "b fort")
    s.boite(30, 344, 170, 50, t["pg"], t["pg_s"])
    s.boite(30, 430, 170, 46, t["redis"], t["redis_s"])
    # couloir libre en x = 395 pour la flèche des embeddings
    s.boite(232, 344, 148, 50, t["m06"], t["m06_s"])
    s.boite(410, 344, 152, 50, t["m4"], t["m4_s"])
    s.boite(315, 436, 160, 46, t["emb"], t["emb_s"])
    s.boite(606, 140, 224, 50, t["graf"], t["graf_s"])
    s.boite(606, 232, 224, 50, t["prom"], t["prom_s"])
    s.boite(606, 324, 224, 50, t["sondes"], t["sondes_s"])
    s.boite(606, 462, 224, 50, t["nginx"], t["nginx_s"])
    # routes depuis la passerelle ; les flèches entrent à droite du titre de zone pour ne pas le barrer
    s.fleche([(520, 76), (520, 100), (170, 100), (170, 138)], "/", (177, 96))
    # le reste du chat (API, websocket, fichiers de l'interface) va droit à Open WebUI, par un couloir à droite du service invité
    s.fleche([(540, 76), (540, 122), (216, 122), (216, 214), (185, 214), (185, 230)], t["owui_route"], (224, 172))
    s.fleche([(560, 76), (560, 210), (352, 210), (352, 230)], "/v1", (362, 206))
    s.fleche([(790, 76), (790, 138)], "/status/", (737, 99))
    s.fleche([(836, 40), (856, 40), (856, 487), (832, 487)], "/article/", (788, 455))
    # dans « llm »
    s.fleche([(115, 190), (115, 230)])
    s.fleche([(200, 260), (260, 260)])
    s.fleche([(115, 288), (115, 342)])
    s.fleche([(70, 288), (70, 300), (16, 300), (16, 453), (28, 453)])
    s.fleche([(300, 288), (300, 342)])
    s.fleche([(425, 288), (480, 342)])
    s.fleche([(395, 288), (395, 434)])
    # LiteLLM → sa base et son Redis : un tronc commun, dans le couloir entre PostgreSQL et le 0,6B
    s.fleche([(276, 288), (276, 318), (216, 318), (216, 369), (202, 369)])
    s.fleche([(276, 318), (216, 318), (216, 453), (202, 453)])
    # supervision
    s.fleche([(718, 190), (718, 230)])
    s.fleche([(606, 257), (444, 257)], t["mesures"], (520, 251), pointille=True)
    s.fleche([(718, 282), (718, 322)])
    s.fleche([(830, 349), (846, 349), (846, 64), (838, 64)], pointille=True)   # le sens est dit dans la boîte « Sondes »
    return s.rendre()


def schema_cluster(t):
    s = Schema("cluster", 860, 452, t["cluster"])
    s.brut('<rect x="10" y="10" width="840" height="432" rx="16" class="z z-edge"/>')
    s.texte(26, 34, t["cl"], "z-nom z-nom-edge")
    s.boite(30, 50, 800, 54, t["cp"], t["cp_s"], "b fort")
    s.zone(30, 124, 395, 250, t["ps"], "llm")
    s.zone(435, 124, 395, 250, t["pi"], "mon")

    def noeud(x, y, titre, lignes, classe="b"):
        s.brut(f'<rect x="{x}" y="{y}" width="363" height="96" rx="9" class="{classe}"/>')
        s.texte(x + 14, y + 25, titre, "t")
        for k, ligne in enumerate(lignes):
            s.texte(x + 14, y + 48 + k * 19, ligne, "st")
    for i, (titre, lignes) in enumerate(t["noeuds_s"]):
        noeud(46, 150 + i * 110, titre, lignes)
    for i, (titre, lignes) in enumerate(t["noeuds_i"]):
        noeud(451, 150 + i * 110, titre, lignes, "b fort")
    s.texte(30, 409, t["ns"], "st")
    x = 222
    for nom, teinte in (("llm", "llm"), ("monitoring", "mon"), ("site", "site")):
        w = 18 + 8.2 * len(nom)
        s.brut(f'<rect x="{x}" y="394" width="{w}" height="22" rx="11" class="z z-{teinte}"/><text x="{x + w / 2}" y="409" text-anchor="middle" class="st">{nom}</text>')
        x += w + 10
    s.texte(x + 14, 409, t["ns_base"], "st")
    return s.rendre()


def schema_prefill(t):
    s = Schema("prefill", 860, 200, t["prefill"])
    s.boite(20, 40, 290, 60, t["pf"], t["pf_s"], "b fort")
    x = 330
    for i, j in enumerate(t["jetons"]):
        w = 10 + 8.5 * len(j.strip() or "…")
        s.brut(f'<rect x="{x}" y="52" width="{w}" height="36" rx="7" class="b jeton"/><text x="{x + w / 2}" y="75" text-anchor="middle" class="t">{esc(j.strip())}</text>')
        if i < len(t["jetons"]) - 1:
            s.brut(f'<path d="M{x + w + 1},70 L{x + w + 9},70" class="f" marker-end="url(#prefill-p)"/>')
        x += w + 12
    s.brut('<path d="M320,26 L320,118" class="f fp"/>')
    s.texte(320, 20, t["ttft"], "fe", "middle")
    s.texte(20, 150, t["dec"], "st")
    s.brut('<path d="M20,170 L840,170" class="f" marker-end="url(#prefill-p)"/>')
    return s.rendre()


def schema_bande(t):
    s = Schema("bande", 860, 230, t["bp"])
    for i, (nom, valeur, vitesse) in enumerate(((t["bp1"], t["bp1_v"], 15.2), (t["bp2"], t["bp2_v"], 20.5))):
        y = 30 + i * 80
        s.texte(20, y + 14, nom, "t")
        s.brut(f'<rect x="20" y="{y + 24}" width="{vitesse * 24}" height="28" rx="6" class="barre barre-{i}"/>')
        s.texte(32 + vitesse * 24, y + 43, valeur, "st")
    s.brut('<rect x="20" y="184" width="820" height="32" rx="8" class="b fort"/>')
    s.texte(430, 205, t["bp_l"], "t", "middle")
    return s.rendre()


def schema_routeur(t):
    s = Schema("routeur", 860, 330, t["rt"])
    s.boite(20, 130, 150, 56, t["q"])
    s.boite(210, 124, 190, 68, t["score"], t["score_s"], "b fort")
    s.fleche([(170, 158), (208, 158)])
    for i, (palier, modele, exemple) in enumerate(t["tiers"]):
        y = 20 + i * 66
        s.brut(f'<rect x="450" y="{y}" width="390" height="54" rx="9" class="b palier palier-{i}"/>')
        s.texte(466, y + 23, palier + "  →  " + modele, "t")
        s.texte(466, y + 42, exemple, "st")
        s.fleche([(400, 158), (425, 158), (425, y + 27), (448, y + 27)])
    s.brut('<rect x="20" y="286" width="820" height="34" rx="8" class="b"/>')
    s.texte(430, 308, t["replis"], "st", "middle")
    return s.rendre()


def schema_invite(t):
    s = Schema("invite", 860, 330, t["inv"])
    xs = (110, 430, 750)
    for x, nom in zip(xs, t["lanes"]):
        s.boite(x - 100, 12, 200, 36, nom, None, "b fort")
        s.brut(f'<path d="M{x},48 L{x},318" class="f fp"/>')
    m = t["msgs"]
    rangs = [(0, 1, m[0]), (1, 2, m[1]), (2, 1, m[2]), (1, 0, m[3]), (0, 1, m[4]), (1, 2, m[5]), (2, 0, m[6]), (0, 1, m[7]), (1, 0, m[8])]
    for i, (a, b, etiquette) in enumerate(rangs):
        y = 72 + i * 28
        refus = i >= 7
        s.fleche([(xs[a] + (6 if b > a else -6), y), (xs[b] - (6 if b > a else -6), y)], classe="f refus" if refus else "f")
        # libellé sur la moitié droite, sinon la ligne du milieu le coupe
        cx = (xs[1] + xs[2]) / 2 if abs(a - b) == 2 else (xs[a] + xs[b]) / 2
        s.texte(cx, y - 6, etiquette, "fe refus-t" if refus else "fe", "middle")
    return s.rendre()


def schema_defense(t):
    s = Schema("defense", 860, 330, t["def"])
    for i, (nom, detail) in enumerate(t["couches"]):
        d = i * 26
        s.brut(f'<rect x="{10 + d}" y="{10 + d}" width="{840 - 2 * d}" height="{310 - 2 * d}" rx="14" class="couche couche-{i}"/>')
        s.texte(24 + d, 30 + d, nom + t["sep"] + detail, "t")
    s.boite(160, 156, 540, 30, t["coeur"], None, "b fort")
    return s.rendre()


def schema_rolling(t):
    s = Schema("rolling", 860, 260, t["roll"])
    # (début service, fin service, début arrêt, fin arrêt, début démarrage) : A s'arrête, C démarre à sa place ;
    # C prête, B s'arrête et D démarre. B sert seule pendant le démarrage de C, puis C pendant celui de D.
    lignes = [(0, 20, 20, 30, None), (0, 48, 48, 58, None), (46, 100, None, None, 20), (74, 100, None, None, 48)]
    def X(p): return 200 + p * 6.4
    for i, (nom, (d, f, ad, af, dem)) in enumerate(zip(t["inst"], lignes)):
        y = 20 + i * 46
        s.texte(20, y + 22, nom, "st")
        if dem is not None:
            s.brut(f'<rect x="{X(dem)}" y="{y + 6}" width="{X(d) - X(dem)}" height="26" rx="6" class="etat demarre"/>')
            s.texte((X(dem) + X(d)) / 2, y + 24, t["demarre"], "st", "middle")
        s.brut(f'<rect x="{X(d)}" y="{y + 6}" width="{X(f) - X(d)}" height="26" rx="6" class="etat sert"/>')
        s.texte((X(d) + X(f)) / 2, y + 24, t["sert"], "t blanc", "middle")
        if ad is not None:
            s.brut(f'<rect x="{X(ad)}" y="{y + 6}" width="{X(af) - X(ad)}" height="26" rx="6" class="etat arret"/>')
    s.texte(X(30) + 6, 20 + 0 * 46 + 24, t["arret"], "st")
    s.brut(f'<path d="M200,206 L{X(100)},206" class="f" marker-end="url(#rolling-p)"/>')
    s.texte(X(100), 222, t["temps"], "st", "end")
    s.texte(20, 248, t["roll_note"], "t")
    return s.rendre()


def schema_echelle(t):
    """Paliers de croissance : premier goulot et réponse, sur trois colonnes alignées."""
    haut, pas, h = 34, 66, 56
    s = Schema("echelle", 860, haut + 5 * pas, t["ech"])
    for x, tete in zip((20, 196, 548), t["ech_tetes"]):
        s.texte(x + 2, 20, tete, "entete")
    for i, (palier, casse, reponse) in enumerate(t["ech_lignes"]):
        y = haut + i * pas
        for x, w, (titre, detail), classe in ((20, 160, palier, f"b ech ech-{i}"), (196, 320, casse, "b"), (548, 292, reponse, "b fort")):
            s.brut(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" class="{classe}"/>')
            s.texte(x + 14, y + 23, titre, "t")
            s.texte(x + 14, y + 42, detail, "st")
        s.fleche([(518, y + h / 2), (545, y + h / 2)])
    return s.rendre()


# Libellés des schémas ajoutés le 2 décembre (soir) : un visuel par chapitre, chiffres mesurés ou lus dans le code.
L2 = {
    "fr": {
        "traj": "Le trajet d'un message, de l'onglet au modèle et retour",
        "traj_etapes": [("Navigateur", "votre question", "+ jeton de session", "chap. 10"),
                        ("Load balancer", "une seule adresse", "publique", "chap. 7"),
                        ("Envoy Gateway", "HTTPS, routes,", "liste blanche", "chap. 7 · 13"),
                        ("Open WebUI", "votre session,", "le filtre visiteur", "chap. 10 · 13"),
                        ("LiteLLM", "clé, quotas,", "choix du modèle", "chap. 8 · 9"),
                        ("llama.cpp", "une place libre,", "≈ 14 jetons/s", "chap. 5 · 6")],
        "traj_retour": "la réponse revient jeton par jeton (streaming) et s'affiche par le websocket",
        "pl": "Dix places de calcul, et la onzième requête refusée tout de suite",
        "pl_litellm": "LiteLLM", "pl_litellm_s": "clé du chat : 10 à la fois",
        "pl_groupes": [("Qwen3-4B · copie 1", 4, "4 places · 4 096 jetons chacune"), ("Qwen3-4B · copie 2", 4, "4 places · 4 096 jetons chacune"),
                       ("Qwen3-0.6B", 2, "2 places · 4 096 jetons chacune")],
        "pl_refus": "11ᵉ requête : 429 tout de suite, avec « retry-after »", "pl_11": "11ᵉ",
        "mem": "La mémoire d'une copie du 4B, mesurée", "mem_unite": "Go",
        "mem_segs": [("poids", "2,50 Go"), ("cache KV", "2,42 Go"), ("tampons ≈ 0,35 Go", ""), ("cache de fichiers 2,23 Go", "")],
        "mem_req": "9 Gi réservés (requests)", "mem_lim": "limite : 10 Gi", "mem_propre": "mémoire propre : 5,26 Go",
        "mem_total": "7,5 Go en tout", "mem_places": "Les 16 384 jetons du cache KV, partagés en 4 places",
        "mem_place": "place", "mem_place_s": "4 096 jetons · 576 Mio",
        "mem_note": "Une place = une conversation : historique, question et réponse (1 024 jetons au plus) compris.",
        "portes": "Ce que la passerelle fait de chaque requête",
        "portes_racine": ("Envoy Gateway", "requête HTTPS"),
        "portes_chemins": [(("/article/", None), ("nginx", "cet article"), False), (("/status/", None), ("Grafana", "sa propre liste blanche"), False),
                           (("/v1/…", "4 chemins seulement"), ("LiteLLM", "clé exigée"), False)],
        "portes_chat": ("tout le reste", "le chat"),
        "portes_methodes": [(("/ et /auth", None), ("service invité", "compte jetable"), False),
                            (("GET, HEAD, /ws", "lire, ouvrir le websocket"), ("Open WebUI", None), False),
                            (("POST listé", "message, fin, arrêt"), ("Open WebUI", "> 256 Kio : 413"), False),
                            (("POST fuseau horaire", "sa propre route"), ("Open WebUI", "> 1 Kio : 413"), False),
                            (("chemin refusé", "inscription, comptes, audio…"), ("403", "refusé"), True),
                            (("toute autre écriture", None), ("404", "aucune route"), True)],
        "ia": "Sans passerelle d'API, puis avec",
        "ia_sans": "Sans passerelle d'API", "ia_avec": "Avec une passerelle d'API",
        "ia_apps": ["Le chat", "La recherche", "Un script (API)"], "ia_modeles": ["Qwen3-4B", "Qwen3-0.6B", "Embeddings"],
        "ia_gw": "LiteLLM", "ia_gw_s": ["clés · quotas", "routeur · replis", "comptes"],
        "ia_note_sans": ["9 liaisons : chaque application gère", "ses clés, quotas, replis et adresses"],
        "ia_note_avec": ["6 liaisons, une seule configuration :", "on change de modèle sans toucher aux applications"],
        "rag": "Le RAG : indexer une fois, puis chercher à chaque question",
        "rag_l1": "1 · Indexer un document", "rag_l2": "2 · Répondre à une question",
        "rag_doc": "Document", "rag_pass": "Passages", "rag_pass_s": "le texte découpé", "rag_emb": "Embeddings", "rag_emb_s": "Qwen3-Embedding-0.6B",
        "rag_pg": "PostgreSQL + pgvector", "rag_pg_s": "un vecteur par passage", "rag_vec": "1 024 nombres",
        "rag_q": "Question", "rag_cherche": "Recherche", "rag_cherche_s": "les plus proches", "rag_proche": "vecteurs proches ?",
        "rag_llm": "Qwen3-4B", "rag_llm_s": "question + passages", "rag_rep": "Réponse",
        "rag_ex": ["Mesuré : « Comment installer un cluster Kubernetes ? » est à 0,80 de « Les étapes pour déployer Kubernetes »,",
                   "et à 0,36 de « Recette de la tarte aux pommes » (similarité cosinus, de -1 à 1)."],
        "rag_ferme": "fermé au public : l'envoi de documents est refusé (403)",
        "ent": "Quatre étages de limites, de la porte au moteur",
        "ent_etages": [("1 · La passerelle (Envoy, 2 instances)", "liste blanche des écritures · 30 messages/min · 256 Kio par requête, par instance", "au-delà : 404, 413, 429 ou 503"),
                       ("2 · Le chat (son filtre)", "liste blanche des paramètres · 1 024 jetons par réponse · 2 générations / 3 s par compte", "au-delà : refus, avec un message"),
                       ("3 · LiteLLM (la clé du chat)", "240 requêtes/min · 10 à la fois · paramètres du moteur écartés", "au-delà : 429 tout de suite"),
                       ("4 · llama.cpp", "10 places · 4 096 jetons de contexte par place", "toutes prises : la requête attend")],
        "sup": "La supervision : qui lit quoi, et ce qui reste fermé",
        "sup_sources": [("Moteurs ×3 + embeddings", "vitesse, places, file"), ("LiteLLM ×2", "requêtes, erreurs, latence"), ("4 sondes", "le site, comme un visiteur")],
        "sup_prom": "Prometheus", "sup_prom_s": ["privé, sans route publique", "lit 11 cibles toutes les 5 s"],
        "sup_regles": "13 règles d'alerte", "sup_regles_s": ["copie manquante, saturation,", "certificat, vitesse…"],
        "sup_graf": "Grafana", "sup_graf_s": "public, lecture seule", "sup_vis": "Visiteur", "sup_vis_s": "/status/",
        "sup_pas_route": "aucune route : 404", "sup_ecrire": "écrire : 404",
        "cout": "Ce que coûte le lab, et ce qu'il reste",
        "cout_h": "Par heure : ≈ 0,12 €, prix catalogue hors TVA",
        "cout_postes": [("2 nœuds « system »", "0,0398 €/h", 0.0398, "c-sys"), ("2 nœuds « inference »", "0,0510 €/h", 0.0510, "c-inf"),
                        ("load balancer", "≈ 0,025 €/h", 0.0250, "c-lb")],
        "cout_30": "Sur 30 jours : 80 à 85 €, sur les 300 € de crédits offerts", "cout_conso": "80-85 €", "cout_reste": "reste ≈ 215 €",
        "cout_axe": ["0 €", "100 €", "200 €", "300 €"],
        "ch": "Le test de charge, avant et après le doublement du 4B",
        "ch_leg": ["servis", "refusés (« occupé »)", "coupés"],
        "ch_panneaux": [("Rafale : 12 messages envoyés à la même seconde", 12,
                         [("Avant · 1 copie du 4B, 2 places", (5, 6, 1), "5 servis · 6 refusés · 1 coupé"),
                          ("Après · 2 copies × 4 places", (10, 2, 0), "10 servis · 2 refusés · 0 coupé · 1er mot en 3,2 s")]),
                        ("Usage réaliste : 10 personnes actives pendant 4 minutes", 32,
                         [("Avant", (20, 8, 3), "20 servis · 8 refusés · 3 coupés · 1er mot en 36 s"),
                          ("Après", (32, 0, 0), "32 servis · 0 refusé · 0 coupé · 1er mot en 1,0 s")])],
        "ch_note": "1er mot : délai médian avant le premier mot de la réponse.",
    },
    "en": {
        "traj": "A message's journey, from the tab to the model and back",
        "traj_etapes": [("Browser", "your question", "+ session token", "ch. 10"),
                        ("Load balancer", "a single public", "address", "ch. 7"),
                        ("Envoy Gateway", "HTTPS, routes,", "allowlist", "ch. 7 · 13"),
                        ("Open WebUI", "your session,", "the visitor filter", "ch. 10 · 13"),
                        ("LiteLLM", "key, quotas,", "model choice", "ch. 8 · 9"),
                        ("llama.cpp", "a free slot,", "≈ 14 tokens/s", "ch. 5 · 6")],
        "traj_retour": "the answer comes back token by token (streaming) and is displayed over the websocket",
        "pl": "Ten compute slots, and the eleventh request refused at once",
        "pl_litellm": "LiteLLM", "pl_litellm_s": "chat key: 10 at a time",
        "pl_groupes": [("Qwen3-4B · copy 1", 4, "4 slots · 4,096 tokens each"), ("Qwen3-4B · copy 2", 4, "4 slots · 4,096 tokens each"),
                       ("Qwen3-0.6B", 2, "2 slots · 4,096 tokens each")],
        "pl_refus": "11th request: 429 at once, with \"retry-after\"", "pl_11": "11th",
        "mem": "The memory of one copy of the 4B, measured", "mem_unite": "GB",
        "mem_segs": [("weights", "2.50 GB"), ("KV cache", "2.42 GB"), ("buffers ≈ 0.35 GB", ""), ("file cache 2.23 GB", "")],
        "mem_req": "9 GiB reserved (requests)", "mem_lim": "limit: 10 GiB", "mem_propre": "own memory: 5.26 GB",
        "mem_total": "7.5 GB in all", "mem_places": "The 16,384 tokens of the KV cache, split into 4 slots",
        "mem_place": "slot", "mem_place_s": "4,096 tokens · 576 MiB",
        "mem_note": "One slot = one conversation: history, question and answer (1,024 tokens at most) included.",
        "portes": "What the gateway does with each request",
        "portes_racine": ("Envoy Gateway", "HTTPS request"),
        "portes_chemins": [(("/article/", None), ("nginx", "this article"), False), (("/status/", None), ("Grafana", "its own allowlist"), False),
                           (("/v1/…", "only 4 paths"), ("LiteLLM", "key required"), False)],
        "portes_chat": ("everything else", "the chat"),
        "portes_methodes": [(("/ and /auth", None), ("guest service", "throwaway account"), False),
                            (("GET, HEAD, /ws", "read, open the websocket"), ("Open WebUI", None), False),
                            (("listed POST", "message, done, stop"), ("Open WebUI", "> 256 KiB: 413"), False),
                            (("time zone POST", "its own route"), ("Open WebUI", "> 1 KiB: 413"), False),
                            (("refused path", "sign-up, accounts, audio…"), ("403", "refused"), True),
                            (("any other write", None), ("404", "no route"), True)],
        "ia": "Without an API gateway, then with one",
        "ia_sans": "Without an API gateway", "ia_avec": "With an API gateway",
        "ia_apps": ["The chat", "Search", "A script (API)"], "ia_modeles": ["Qwen3-4B", "Qwen3-0.6B", "Embeddings"],
        "ia_gw": "LiteLLM", "ia_gw_s": ["keys · quotas", "router · fallbacks", "accounting"],
        "ia_note_sans": ["9 connections: every application handles", "its own keys, quotas, fallbacks and addresses"],
        "ia_note_avec": ["6 connections, one configuration:", "change models without touching the applications"],
        "rag": "RAG: index once, then search on every question",
        "rag_l1": "1 · Indexing a document", "rag_l2": "2 · Answering a question",
        "rag_doc": "Document", "rag_pass": "Passages", "rag_pass_s": "the text, split", "rag_emb": "Embeddings", "rag_emb_s": "Qwen3-Embedding-0.6B",
        "rag_pg": "PostgreSQL + pgvector", "rag_pg_s": "one vector per passage", "rag_vec": "1,024 numbers",
        "rag_q": "Question", "rag_cherche": "Search", "rag_cherche_s": "the closest ones", "rag_proche": "close vectors?",
        "rag_llm": "Qwen3-4B", "rag_llm_s": "question + passages", "rag_rep": "Answer",
        "rag_ex": ["Measured: \"How do I install a Kubernetes cluster?\" scores 0.80 against \"The steps to deploy Kubernetes\",",
                   "and 0.36 against \"Apple pie recipe\" (cosine similarity, from -1 to 1)."],
        "rag_ferme": "closed to the public: uploading documents is refused (403)",
        "ent": "Four layers of limits, from the door to the engine",
        "ent_etages": [("1 · The gateway (Envoy, 2 instances)", "write allowlist · 30 messages/min · 256 KiB per request, per instance", "beyond: 404, 413, 429 or 503"),
                       ("2 · The chat (its filter)", "parameter allowlist · 1,024 tokens per answer · 2 generations / 3 s per account", "beyond: refused, with a message"),
                       ("3 · LiteLLM (the chat's key)", "240 requests/min · 10 at a time · engine parameters dropped", "beyond: 429 at once"),
                       ("4 · llama.cpp", "10 slots · 4,096 tokens of context per slot", "all taken: the request waits")],
        "sup": "Monitoring: who reads what, and what stays closed",
        "sup_sources": [("Engines ×3 + embeddings", "speed, slots, queue"), ("LiteLLM ×2", "requests, errors, latency"), ("4 probes", "the site, like a visitor")],
        "sup_prom": "Prometheus", "sup_prom_s": ["private, no public route", "reads 11 targets every 5 s"],
        "sup_regles": "13 alert rules", "sup_regles_s": ["missing copy, saturation,", "certificate, speed…"],
        "sup_graf": "Grafana", "sup_graf_s": "public, read-only", "sup_vis": "Visitor", "sup_vis_s": "/status/",
        "sup_pas_route": "no route: 404", "sup_ecrire": "write: 404",
        "cout": "What the lab costs, and what's left",
        "cout_h": "Per hour: ≈ €0.12, list price excluding VAT",
        "cout_postes": [("2 \"system\" nodes", "€0.0398/h", 0.0398, "c-sys"), ("2 \"inference\" nodes", "€0.0510/h", 0.0510, "c-inf"),
                        ("load balancer", "≈ €0.025/h", 0.0250, "c-lb")],
        "cout_30": "Over 30 days: €80 to €85, out of the €300 of credits on offer", "cout_conso": "€80-85", "cout_reste": "≈ €215 left",
        "cout_axe": ["€0", "€100", "€200", "€300"],
        "ch": "The load test, before and after doubling the 4B",
        "ch_leg": ["served", "refused (\"busy\")", "cut off"],
        "ch_panneaux": [("Burst: 12 messages sent in the same second", 12,
                         [("Before · 1 copy of the 4B, 2 slots", (5, 6, 1), "5 served · 6 refused · 1 cut off"),
                          ("After · 2 copies × 4 slots", (10, 2, 0), "10 served · 2 refused · 0 cut off · first word in 3.2 s")]),
                        ("Realistic use: 10 active people for 4 minutes", 32,
                         [("Before", (20, 8, 3), "20 served · 8 refused · 3 cut off · first word in 36 s"),
                          ("After", (32, 0, 0), "32 served · 0 refused · 0 cut off · first word in 1.0 s")])],
        "ch_note": "First word: median delay before the first word of the answer.",
    },
}
for _l in L:
    L[_l].update(L2[_l])


def schema_trajet(t):
    """Six étapes, de gauche à droite, et le retour en streaming par-dessous."""
    s = Schema("trajet", 860, 214, t["traj"])
    w, g, y, h = 122, 21, 14, 112
    for i, (titre, l1, l2, chap) in enumerate(t["traj_etapes"]):
        x = 10 + i * (w + g)
        cx = x + w / 2
        s.brut(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" class="b{" fort" if i in (2, 4) else ""}"/>')
        s.brut(f'<circle cx="{cx}" cy="{y + 20}" r="11" class="pastille"/><text x="{cx}" y="{y + 24.5}" text-anchor="middle" class="t sur">{i + 1}</text>')
        s.texte(cx, y + 52, titre, "t", "middle")
        s.texte(cx, y + 70, l1, "st", "middle")
        s.texte(cx, y + 85, l2, "st", "middle")
        s.texte(cx, y + 103, chap, "fe", "middle")
        if i < 5:
            s.fleche([(x + w + 1, y + h / 2), (x + w + g - 2, y + h / 2)])
    dernier = 10 + 5 * (w + g) + w / 2
    s.fleche([(dernier, y + h), (dernier, 162), (10 + w / 2, 162), (10 + w / 2, y + h + 3)], classe="f jeton")
    s.texte(430, 186, t["traj_retour"], "st", "middle")
    return s.rendre()


def schema_places(t):
    s = Schema("places", 860, 276, t["pl"])
    s.boite(20, 84, 200, 76, t["pl_litellm"], t["pl_litellm_s"], "b fort")
    for k, (nom, n, detail) in enumerate(t["pl_groupes"]):
        y = 20 + k * 64
        s.texte(300, y + 14, nom, "t")
        for j in range(n):
            s.brut(f'<rect x="{300 + j * 46}" y="{y + 24}" width="38" height="26" rx="6" class="place"/>')
        s.texte(300 + 4 * 46 + 14, y + 42, detail, "st")
        s.fleche([(220, 122), (294, y + 37)])
    s.fleche([(120, 160), (120, 242), (296, 242)], classe="f refus")
    s.texte(128, 236, t["pl_11"], "fe refus-t")
    s.brut('<rect x="300" y="222" width="420" height="40" rx="9" class="b refus-b"/>')
    s.texte(510, 247, t["pl_refus"], "t refus-t", "middle")
    return s.rendre()


def schema_memoire(t):
    """Barre empilée en Go (échelle de 0 à 11 Go), repères de réservation et de limite, puis les 4 places du cache KV."""
    s = Schema("memoire", 860, 290, t["mem"])
    x0, px = 40, 70.0
    def X(go): return x0 + go * px
    segs = [(0, 2.497, "mem-0"), (2.497, 4.913, "mem-1"), (4.913, 5.261, "mem-2"), (5.261, 7.493, "mem-3")]
    for (a, b, classe) in segs:      # 2 px d'écart entre segments
        s.brut(f'<rect x="{X(a) + (1 if a else 0)}" y="44" width="{X(b) - X(a) - (1 if a else 0) - 1}" height="40" rx="4" class="{classe}"/>')
    (n0, v0), (n1, v1), (n2, _), (n3, _) = t["mem_segs"]
    for (a, b, _), (nom, val) in zip(segs[:2], ((n0, v0), (n1, v1))):
        s.texte((X(a) + X(b)) / 2, 61, nom, "t blanc", "middle")
        s.texte((X(a) + X(b)) / 2, 77, val, "st blanc", "middle")
    s.texte((X(4.913) + X(5.261)) / 2, 34, n2, "st", "middle")
    s.texte((X(5.261) + X(7.493)) / 2, 69, n3, "st", "middle")
    for go, lib, y in ((9.664, t["mem_req"], 36), (10.737, t["mem_lim"], 22)):   # la ligne de 9 Gi part sous l'étiquette de la limite
        s.brut(f'<path d="M{X(go)},{y + 6} L{X(go)},96" class="repere"/>')
        s.texte(X(go) - 6, y, lib, "st", "end")
    s.brut(f'<path d="M{x0},96 L{X(11)},96" class="axe"/>')
    for go in range(0, 12, 2):
        s.brut(f'<path d="M{X(go)},96 L{X(go)},101" class="axe"/>')
        s.texte(X(go), 114, f"{go} {t['mem_unite']}" if go else "0", "st", "middle")
    s.brut(f'<path d="M{x0},124 L{x0},130 L{X(5.261)},130 L{X(5.261)},124" class="axe"/>')
    s.texte((x0 + X(5.261)) / 2, 146, t["mem_propre"], "t", "middle")
    s.texte(X(7.493), 146, t["mem_total"], "st", "middle")
    s.texte(x0, 182, t["mem_places"], "t")
    largeur = (X(11) - x0 - 3 * 4) / 4
    for k in range(4):
        x = x0 + k * (largeur + 4)
        s.brut(f'<rect x="{x}" y="194" width="{largeur}" height="46" rx="6" class="place"/>')
        s.texte(x + largeur / 2, 213, f"{t['mem_place']} {k + 1}", "t", "middle")
        s.texte(x + largeur / 2, 231, t["mem_place_s"], "st", "middle")
    s.texte(x0, 270, t["mem_note"], "st")
    return s.rendre()


def schema_portes(t):
    """Arbre de décision : par chemin, puis, pour le chat, par méthode et par chemin."""
    s = Schema("portes", 860, 474, t["portes"])
    def noeud(x, y, w, h, titre, sous, refus=False):
        s.brut(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" class="b{" refus-b" if refus else ""}"/>')
        if sous:
            s.texte(x + 12, y + 18, titre, "t refus-t" if refus else "t")
            s.texte(x + 12, y + 34, sous, "st")
        else:
            s.texte(x + 12, y + h / 2 + 5, titre, "t refus-t" if refus else "t")
    racine, sous = t["portes_racine"]
    s.boite(20, 152, 150, 60, racine, sous, "b fort")
    for k, ((ch, ch_s), (dest, dest_s), refus) in enumerate(t["portes_chemins"]):
        y = 20 + k * 56
        noeud(214, y, 196, 42, ch, ch_s)
        noeud(690, y, 160, 42, dest, dest_s, refus)
        s.fleche([(170, 182), (192, 182), (192, y + 21), (212, y + 21)])
        s.fleche([(410, y + 21), (688, y + 21)])
    ch, ch_s = t["portes_chat"]
    noeud(214, 300, 196, 42, ch, ch_s)
    s.fleche([(170, 182), (192, 182), (192, 321), (212, 321)])
    for k, ((m, m_s), (dest, dest_s), refus) in enumerate(t["portes_methodes"]):
        y = 186 + k * 48
        noeud(456, y, 200, 40, m, m_s)
        noeud(690, y, 160, 40, dest, dest_s, refus)
        s.fleche([(410, 321), (432, 321), (432, y + 20), (454, y + 20)])
        s.fleche([(656, y + 20), (688, y + 20)], classe="f refus" if refus else "f")
    return s.rendre()


def schema_ia(t):
    s = Schema("ia", 860, 290, t["ia"])
    ys = (52, 112, 172)
    def colonne(x, noms, classe="b"):
        for y, nom in zip(ys, noms):
            s.boite(x, y, 118, 40, nom, None, classe)
    s.texte(20, 26, t["ia_sans"], "t")
    colonne(20, t["ia_apps"])
    colonne(282, t["ia_modeles"])
    for ya in ys:
        for ym in ys:
            s.brut(f'<path d="M138,{ya + 20} L280,{ym + 20}" class="f"/>')
    s.brut('<path d="M430,20 L430,276" class="f fp"/>')
    s.texte(452, 26, t["ia_avec"], "t")
    colonne(452, t["ia_apps"])
    s.brut('<rect x="608" y="52" width="104" height="160" rx="10" class="b fort"/>')
    s.texte(660, 110, t["ia_gw"], "t", "middle")
    for k, ligne in enumerate(t["ia_gw_s"]):
        s.texte(660, 130 + k * 17, ligne, "st", "middle")
    colonne(732, t["ia_modeles"])
    for y in ys:
        s.fleche([(570, y + 20), (606, y + 20)])
        s.fleche([(712, y + 20), (730, y + 20)])
    for k in range(2):
        s.texte(20, 244 + k * 17, t["ia_note_sans"][k], "st")
        s.texte(452, 244 + k * 17, t["ia_note_avec"][k], "st")
    return s.rendre()


def schema_rag(t):
    s = Schema("rag", 860, 312, t["rag"])
    s.texte(20, 22, t["rag_l1"], "entete")
    s.boite(20, 36, 120, 48, t["rag_doc"])
    s.boite(168, 36, 140, 48, t["rag_pass"], t["rag_pass_s"])
    s.boite(336, 36, 170, 48, t["rag_emb"], t["rag_emb_s"])
    s.boite(626, 36, 214, 48, t["rag_pg"], t["rag_pg_s"], "b fort")
    s.fleche([(140, 60), (166, 60)])
    s.fleche([(308, 60), (334, 60)])
    s.fleche([(506, 60), (624, 60)], t["rag_vec"], (520, 53))
    s.texte(20, 140, t["rag_l2"], "entete")
    s.boite(20, 154, 120, 48, t["rag_q"])
    s.boite(168, 154, 170, 48, t["rag_emb"], t["rag_emb_s"])
    s.boite(366, 154, 140, 48, t["rag_cherche"], t["rag_cherche_s"])
    s.boite(534, 154, 160, 48, t["rag_llm"], t["rag_llm_s"], "b fort")
    s.boite(722, 154, 118, 48, t["rag_rep"])
    s.fleche([(140, 178), (166, 178)])
    s.fleche([(338, 178), (364, 178)])
    s.fleche([(506, 178), (532, 178)])
    s.fleche([(694, 178), (720, 178)])
    s.fleche([(436, 154), (436, 116), (733, 116), (733, 86)], t["rag_proche"], (444, 110))
    for k, ligne in enumerate(t["rag_ex"]):
        s.texte(20, 232 + k * 16, ligne, "st")
    s.brut('<rect x="20" y="258" width="820" height="34" rx="8" class="b refus-b"/>')
    s.texte(430, 280, t["rag_ferme"], "st refus-t", "middle")
    return s.rendre()


def schema_entonnoir(t):
    s = Schema("entonnoir", 860, 312, t["ent"])
    larg = (820, 700, 580, 460, 360)
    for i, (titre, detail, sortie) in enumerate(t["ent_etages"]):
        y, a, b = 10 + i * 74, larg[i] / 2, larg[i + 1] / 2
        s.brut(f'<polygon points="{430 - a},{y} {430 + a},{y} {430 + b},{y + 68} {430 - b},{y + 68}" class="b palier-{i}"/>')
        s.texte(430, y + 21, titre, "t", "middle")
        s.texte(430, y + 39, detail, "st", "middle")
        s.texte(430, y + 57, sortie, "fe refus-t", "middle")
    return s.rendre()


def schema_supervision(t):
    s = Schema("supervision", 860, 272, t["sup"])
    for k, (nom, sous) in enumerate(t["sup_sources"]):
        y = 30 + k * 72
        s.boite(20, y, 200, 52, nom, sous)
        s.fleche([(220, y + 26), (286, 112 + k * 18)])
    s.brut('<rect x="288" y="86" width="190" height="84" rx="9" class="b fort"/>')
    s.texte(383, 114, t["sup_prom"], "t", "middle")
    for k, ligne in enumerate(t["sup_prom_s"]):
        s.texte(383, 134 + k * 17, ligne, "st", "middle")
    s.brut('<rect x="530" y="16" width="180" height="70" rx="9" class="b"/>')
    s.texte(620, 40, t["sup_regles"], "t", "middle")
    for k, ligne in enumerate(t["sup_regles_s"]):
        s.texte(620, 58 + k * 16, ligne, "st", "middle")
    s.boite(530, 152, 180, 56, t["sup_graf"], t["sup_graf_s"], "b fort")
    s.boite(748, 152, 100, 56, t["sup_vis"], t["sup_vis_s"])
    s.fleche([(478, 104), (528, 70)])
    s.fleche([(478, 152), (528, 172)])
    s.fleche([(710, 180), (746, 180)])
    s.fleche([(798, 152), (798, 120), (480, 120)], pointille=True, classe="f refus")
    s.texte(560, 113, t["sup_pas_route"], "fe refus-t")
    s.fleche([(798, 208), (798, 236), (620, 236), (620, 210)], pointille=True, classe="f refus")
    s.texte(632, 254, t["sup_ecrire"], "fe refus-t")
    return s.rendre()


def schema_cout(t):
    s = Schema("cout", 860, 244, t["cout"])
    x0, larg = 40, 760
    s.texte(x0, 22, t["cout_h"], "t")
    x = x0
    for nom, val, eur, classe in t["cout_postes"]:
        w = eur / 0.12 * larg
        s.brut(f'<rect x="{x}" y="34" width="{w - 2}" height="34" rx="4" class="{classe}"/>')
        s.texte(x + w / 2, 88, nom, "st", "middle")
        s.texte(x + w / 2, 104, val, "t", "middle")
        x += w
    s.texte(x0, 148, t["cout_30"], "t")
    s.brut(f'<rect x="{x0}" y="160" width="{larg}" height="32" rx="6" class="b"/>')
    conso = 85 / 300 * larg      # le haut de la fourchette
    s.brut(f'<rect x="{x0}" y="160" width="{conso}" height="32" rx="6" class="conso"/>')
    s.texte(x0 + conso / 2, 181, t["cout_conso"], "t sur", "middle")
    s.texte(x0 + conso + (larg - conso) / 2, 181, t["cout_reste"], "st", "middle")
    for k, lib in enumerate(t["cout_axe"]):
        xx = x0 + k * larg / 3
        s.brut(f'<path d="M{xx},194 L{xx},199" class="axe"/>')
        s.texte(xx, 214, lib, "st", "start" if k == 0 else "end" if k == 3 else "middle")
    return s.rendre()


def schema_charge(t):
    """Petits multiples : une échelle par panneau, segments servis / refusés / coupés, valeurs écrites à droite."""
    s = Schema("charge", 860, 300, t["ch"])
    x = 40
    for k, (nom, classe) in enumerate(zip(t["ch_leg"], ("ok", "att", "ko"))):
        s.brut(f'<rect x="{x}" y="8" width="14" height="14" rx="3" class="{classe}"/>')
        s.texte(x + 20, 20, nom, "st")
        x += 34 + 6.4 * len(nom)
    y = 50
    for titre, maxi, lignes in t["ch_panneaux"]:
        s.texte(40, y, titre, "t")
        y += 20
        for lib, valeurs, resume in lignes:
            s.texte(40, y, lib, "st")
            xx, echelle = 40, 420 / maxi
            for v, classe in zip(valeurs, ("ok", "att", "ko")):
                if v:
                    s.brut(f'<rect x="{xx}" y="{y + 6}" width="{v * echelle - 2}" height="22" rx="4" class="{classe}"/>')
                    xx += v * echelle
            s.texte(40 + 420 + 10, y + 22, resume, "st")
            y += 46
        y += 16
    s.texte(40, 292, t["ch_note"], "st")
    return s.rendre()


SCHEMAS = {"architecture": schema_architecture, "cluster": schema_cluster, "prefill": schema_prefill, "bande-passante": schema_bande,
           "routeur": schema_routeur, "invite": schema_invite, "defense": schema_defense, "rolling": schema_rolling, "echelle": schema_echelle,
           "trajet": schema_trajet, "places": schema_places, "memoire": schema_memoire, "portes": schema_portes, "ia": schema_ia,
           "rag": schema_rag, "entonnoir": schema_entonnoir, "supervision": schema_supervision, "cout": schema_cout, "charge": schema_charge}

# Styles de la page
CSS = """
:root{color-scheme:light dark;--fond:#fbfaf7;--carte:#ffffff;--texte:#1d2228;--discret:#5b6570;--accent:#2563eb;--accent2:#7c3aed;--trait:#dfe3e8;--trait-fort:#9aa6b2;
--barre:#fbfaf7e8;--code:#f3f4f6;--sur-accent:#ffffff;--clair:#2563eb;--mesure:#059669;--piege:#d97706;--refus:#dc2626;--lueur:#7c3aed1f;
--s-ok:#059669;--s-att:#d97706;--s-ko:#9f1239}
@media (prefers-color-scheme:dark){:root{--fond:#121519;--carte:#1b2026;--texte:#e7e9ec;--discret:#a2abb5;--accent:#6ea8ff;--accent2:#b394ff;--trait:#2b323a;--trait-fort:#55606c;
--barre:#121519e8;--code:#1b2026;--sur-accent:#0b1220;--clair:#6ea8ff;--mesure:#34d399;--piege:#fbbf24;--refus:#f87171;--lueur:#7c3aed38;
--s-ok:#10b981;--s-att:#d97706;--s-ko:#e11d48}}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1100px 520px at 50% -160px,var(--lueur),transparent 72%) no-repeat,var(--fond);color:var(--texte);font:18px/1.7 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--accent);text-underline-offset:2px}
nav.liens{position:sticky;top:0;z-index:10;background:var(--barre);border-bottom:1px solid var(--trait);backdrop-filter:saturate(1.4) blur(6px)}
nav.liens .barre{margin:0 auto;padding:.5rem 1rem;max-width:64rem;display:flex;align-items:center;gap:.8rem}
nav.liens ul{list-style:none;margin:0;padding:0;flex:1;display:flex;flex-wrap:wrap;gap:.4rem;justify-content:center;align-items:center}
nav.liens ul a{display:inline-block;padding:.18rem .8rem;border-radius:999px;background:#2563eb;color:#fff;font-weight:650;font-size:.86rem;text-decoration:none;white-space:nowrap}
nav.liens ul a:hover{filter:brightness(1.12)}
nav.liens ul a[aria-current=page]{background:transparent;color:var(--texte);box-shadow:inset 0 0 0 2px #2563eb}
nav.liens ul a.soutenir{background:#db2777} nav.liens ul a.auteur{background:#475569}
/* le sélecteur de langue : un interrupteur à deux positions, à part des liens du projet ; la langue affichée est « enfoncée » */
.langues{flex:none;display:inline-flex;padding:3px;gap:2px;border-radius:999px;background:var(--code);box-shadow:inset 0 0 0 1px var(--trait)}
.langues a{position:relative;min-width:2.6rem;text-align:center;padding:.14rem .6rem;border-radius:999px;font-size:.8rem;font-weight:750;letter-spacing:.05em;
  color:var(--discret);text-decoration:none;line-height:1.5}
.langues a:hover{color:var(--texte)}
.langues a[aria-current]{background:var(--texte);color:var(--fond);box-shadow:0 1px 2px #0003;pointer-events:none}
.lecteur{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.langues a:focus-visible,nav.liens a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (max-width:640px){nav.liens .barre{padding:.45rem .7rem;gap:.5rem;align-items:flex-start}
  nav.liens ul{justify-content:flex-start;gap:.3rem} nav.liens ul a{font-size:.8rem;padding:.16rem .6rem}
  nav.liens .ico{display:none} .langues a{min-width:2.2rem;padding:.12rem .45rem}}
/* boutons de l'en-tête en grille dès que les trois ne tiennent plus sur une ligne : le principal en entier, les deux autres côte à côte */
@media (max-width:820px){.hero .actions{display:grid;grid-template-columns:1fr 1fr;gap:.5rem}
  .hero .actions .bouton{text-align:center;padding:.62rem .4rem;font-size:.96rem} .hero .actions .bouton.principal{grid-column:1/-1}}
/* en-tête sur téléphone : une seule rangée de liens (libellés courts, défilement au doigt s'il manque de place), boutons en grille */
.court{display:none}
@media (max-width:640px){
  .long{display:none} .court{display:inline}
  nav.liens .barre{align-items:center;padding:.4rem .6rem;gap:.45rem}
  nav.liens ul{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;gap:.3rem;padding-right:1.2rem;
    -webkit-mask-image:linear-gradient(90deg,#000 86%,transparent);mask-image:linear-gradient(90deg,#000 86%,transparent)}
  nav.liens ul::-webkit-scrollbar{display:none}
  nav.liens ul a{font-size:.8rem;padding:.2rem .62rem}
  .hero .pile{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;padding-right:1.2rem;
    -webkit-mask-image:linear-gradient(90deg,#000 86%,transparent);mask-image:linear-gradient(90deg,#000 86%,transparent)}
  .hero .pile::-webkit-scrollbar{display:none} .hero .pile li{flex:none}
}
main{max-width:50rem;margin:0 auto;padding:0 1.15rem 4rem}
.hero{padding:3.2rem 0 1.4rem}
.surtitre{color:var(--accent2);font-weight:700;letter-spacing:.04em;text-transform:uppercase;font-size:.82rem;margin:0 0 .6rem}
h1{font-size:clamp(1.95rem,4.8vw,2.9rem);line-height:1.12;margin:0 0 1.1rem;letter-spacing:-.02em}
h1 .sous{display:block;margin-top:.35rem;font-size:.78em;background:linear-gradient(90deg,var(--accent),var(--accent2));-webkit-background-clip:text;background-clip:text;color:transparent}
.pile{list-style:none;margin:0 0 1.5rem;padding:0;display:flex;flex-wrap:wrap;gap:.35rem}
.pile li{font-size:.78rem;font-weight:650;color:var(--discret);border:1px solid var(--trait);background:var(--carte);border-radius:999px;padding:.12rem .6rem}
.chapo{font-size:1.18rem;color:var(--texte);margin:0 0 1.4rem}
.actions{display:flex;flex-wrap:wrap;gap:.6rem;margin:0 0 1.6rem}
.bouton{display:inline-block;padding:.6rem 1.1rem;border-radius:10px;font-weight:700;text-decoration:none;box-shadow:inset 0 0 0 2px var(--accent);color:var(--accent)}
.bouton.principal{background:var(--accent);color:var(--sur-accent)}
.chiffres{list-style:none;padding:0;margin:0 0 1.4rem;display:grid;grid-template-columns:repeat(auto-fit,minmax(8.6rem,1fr));gap:.6rem}
.chiffres li{background:var(--carte);border:1px solid var(--trait);border-radius:12px;padding:.7rem .8rem;display:flex;flex-direction:column;background-image:linear-gradient(90deg,var(--accent),var(--accent2));background-size:100% 3px;background-repeat:no-repeat}
.chiffres strong{font-size:1.5rem;line-height:1.1;color:var(--accent)} .chiffres span{font-size:.84rem;color:var(--discret);line-height:1.35;margin-top:.25rem}
.avertissement{background:var(--carte);border:1px solid var(--trait);border-left:4px solid var(--piege);border-radius:10px;padding:.8rem 1rem;font-size:.98rem}
/* pour le lecteur pressé : l'essentiel en tête d'article, et la conclusion de chaque chapitre juste sous son titre */
.essentiel{background:var(--carte);border:1px solid var(--trait);border-top:4px solid var(--accent2);border-radius:12px;padding:.9rem 1.15rem .6rem;margin:1.6rem 0 0}
.essentiel .etiquette{color:var(--accent2);margin:0 0 .3rem}
.essentiel ul{margin:0;padding-left:1.15rem} .essentiel li{margin:.35rem 0;font-size:.97rem;line-height:1.55}
.lecture{margin:1rem 0 0;font-size:.95rem} .lecture > p{margin:0 0 .6rem;color:var(--discret)} .lecture > p strong{color:var(--texte)}
.lexique{background:var(--carte);border:1px solid var(--trait);border-radius:12px;padding:.7rem 1.1rem}
.lexique summary{font-weight:700;cursor:pointer}
.lexique dl{margin:.6rem 0 .2rem;display:grid;grid-template-columns:minmax(9rem,max-content) 1fr;gap:.35rem 1rem;font-size:.93rem;line-height:1.5}
.lexique dt{font-weight:700} .lexique dd{margin:0}
@media (max-width:640px){.lexique dl{grid-template-columns:1fr;gap:0} .lexique dd{margin:0 0 .55rem}}
.retenir{font-size:1.06rem;line-height:1.6;border-left:4px solid var(--accent2);padding:.1rem 0 .1rem .9rem;margin:0 0 1.3rem}
/* « Avant d'essayer le chat » : le mode d'emploi, vers lequel pointe le bandeau du chat */
.essayer{background:var(--carte);border:1px solid var(--trait);border-left:4px solid var(--mesure);border-radius:12px;padding:.85rem 1.15rem;margin:1rem 0 0;font-size:.97rem}
.essayer .etiquette{color:var(--mesure);margin:0 0 .2rem} .essayer p{margin:.4rem 0} .essayer ul{margin:.3rem 0;padding-left:1.2rem} .essayer li{margin:.2rem 0}
/* le sommaire en cartes, par partie (en haut de l'article) */
.sommaire{margin:1.4rem 0 2.2rem}
.sommaire > .etiquette{color:var(--discret);margin:0 0 .5rem}
.parties{display:grid;grid-template-columns:repeat(auto-fit,minmax(14.5rem,1fr));gap:.7rem}
.partie{background:var(--carte);border:1px solid var(--trait);border-radius:12px;padding:.75rem .9rem .6rem}
.partie-titre{margin:0 0 .35rem;font-weight:750;font-size:.98rem;line-height:1.3}
.partie-titre span,.partie-sep span{display:block;font-size:.68rem;letter-spacing:.07em;text-transform:uppercase;color:var(--accent2);font-weight:800}
.partie ol,.sommaire-lateral ol,.tiroir-panneau ol{list-style:none;margin:0;padding:0}
.partie li{margin:.15rem 0;font-size:.9rem;line-height:1.4}
.partie a,.sommaire-lateral a,.tiroir-panneau a{display:flex;gap:.45rem;text-decoration:none;color:var(--texte);border-radius:7px}
.partie a{padding:.12rem .25rem} .partie a:hover{background:var(--code)}
.n{flex:none;min-width:1.35rem;color:var(--accent);font-weight:750;font-variant-numeric:tabular-nums}
/* le séparateur de partie, dans le texte */
.partie-sep{margin:4.4rem 0 -1.8rem;padding-top:1rem;border-top:2px solid var(--trait);font-weight:800;font-size:1.1rem;color:var(--discret)}
.partie-sep p{margin:.25rem 0 0;font-weight:400;font-size:.98rem;color:var(--discret)}
/* le fil conducteur : la frise des étages sous le titre d'un chapitre */
.fil{margin:-.35rem 0 1.15rem}
.fil ol{list-style:none;display:flex;flex-wrap:wrap;align-items:center;gap:.3rem 0;margin:0;padding:0;font-size:.72rem;font-weight:650}
.fil li{display:flex;align-items:center;margin:0}
.fil li+li::before{content:"";width:.7rem;height:2px;background:var(--trait-fort);opacity:.6}
.fil a{color:var(--discret);text-decoration:none;padding:.06rem .55rem;border-radius:999px;border:1px solid var(--trait);white-space:nowrap}
.fil a:hover{color:var(--texte);border-color:var(--trait-fort)}
.fil li.fait a{background:var(--code);color:var(--texte)}
.fil li.ici a{background:var(--accent2);border-color:var(--accent2);color:var(--sur-accent)}
.fil .compact{display:none;margin:0;font-size:.8rem;font-weight:750;color:var(--accent2)}
@media (max-width:680px){.fil ol{display:none} .fil .compact{display:block}}
/* le sommaire fixe, dans la marge (grand écran) ; le chapitre en cours s'allume (script) */
.sommaire-lateral{display:none}
.lat-haut{display:flex;flex-direction:column;gap:.1rem;margin:0 0 .5rem}
.lat-partie{margin:.85rem 0 .2rem;padding-left:.5rem;font-size:.66rem;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--accent2)}
.sommaire-lateral a,.tiroir-panneau a{padding:.24rem .5rem;color:var(--discret);line-height:1.35}
.sommaire-lateral a:hover,.tiroir-panneau a:hover{background:var(--code);color:var(--texte)}
.sommaire-lateral a.actif,.tiroir-panneau a.actif{background:var(--code);color:var(--texte);font-weight:700;box-shadow:inset 3px 0 0 var(--accent2)}
@media (min-width:1340px){
  .sommaire-lateral{display:block;position:fixed;top:4.6rem;left:max(.8rem,calc(50% - 41.5rem));width:15rem;max-height:calc(100vh - 6rem);overflow:auto;
    font-size:.82rem;padding:0 .3rem 1rem 0;scrollbar-width:thin;overscroll-behavior:contain}
  .tiroir{display:none}
}
/* le bouton flottant et son panneau (téléphone, écran moyen) */
.tiroir{position:fixed;right:1rem;bottom:calc(1rem + env(safe-area-inset-bottom,0px));z-index:20}
.tiroir summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:.5rem;padding:.6rem 1.05rem;border-radius:999px;
  background:var(--texte);color:var(--fond);font-weight:700;font-size:.9rem;box-shadow:0 6px 22px #0005;max-width:calc(100vw - 2rem);margin-left:auto;width:max-content}
.tiroir summary::-webkit-details-marker{display:none}
.tiroir .courant{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:62vw}
.tiroir[open] summary{background:var(--accent2);color:#fff}
.tiroir-panneau{position:fixed;left:.8rem;right:.8rem;bottom:calc(4.6rem + env(safe-area-inset-bottom,0px));max-height:min(72vh,38rem);overflow:auto;
  overscroll-behavior:contain;background:var(--carte);border:1px solid var(--trait);border-radius:16px;padding:.7rem .7rem 1rem;box-shadow:0 12px 44px #0006;font-size:.93rem}
@media (min-width:700px){.tiroir-panneau{left:auto;width:23rem}}
footer{padding-bottom:6rem}
/* revenir en haut : un bouton rond, visible dès qu'on a un peu défilé (sans script : toujours visible) ; au-dessus du bouton Sommaire */
.vers-haut{position:fixed;right:1rem;bottom:calc(1rem + env(safe-area-inset-bottom,0px));z-index:19;width:2.9rem;height:2.9rem;border-radius:50%;
  display:grid;place-items:center;background:var(--carte);color:var(--texte);border:1px solid var(--trait-fort);box-shadow:0 6px 22px #0004;
  text-decoration:none;font-size:1.3rem;font-weight:700;line-height:1;transition:opacity .2s,transform .2s}
.vers-haut:hover{background:var(--code)} .vers-haut:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.vers-haut.cache{opacity:0;pointer-events:none;transform:translateY(10px)}
@media (max-width:1339px){.vers-haut{bottom:calc(4.7rem + env(safe-area-inset-bottom,0px))}}
.tiroir[open] ~ .vers-haut{display:none}
footer .retour-haut a{font-weight:650}
/* la barre de progression de lecture, réglée par le script (--lu, de 0 à 1) ; sans script, elle reste vide.
   Pas d'animation-timeline: scroll() : sur téléphone, la barre d'adresse qui apparaît et disparaît change la hauteur visible,
   donc la course de défilement, et la barre reculait pendant qu'on avançait. */
nav.liens::after{content:"";position:absolute;left:0;bottom:-1px;height:3px;width:100%;background:var(--accent2);transform-origin:0 50%;
  transform:scaleX(var(--lu,0));will-change:transform}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
[id]{scroll-margin-top:4.6rem}
section{margin:3.4rem 0 0;scroll-margin-top:4.6rem}
h2{font-size:1.65rem;line-height:1.25;margin:0 0 1rem;letter-spacing:-.01em;display:flex;gap:.7rem;align-items:baseline}
h2 .num{flex:none;display:inline-grid;place-items:center;width:2rem;height:2rem;border-radius:9px;background:var(--accent);color:var(--sur-accent);font-size:1rem}
h3{font-size:1.2rem;margin:2rem 0 .6rem}
p,li{hyphens:auto}
ul.roles li{margin:.3rem 0}
code{font:.86em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--code);border:1px solid var(--trait);border-radius:5px;padding:.05em .3em}
pre{background:var(--code);border:1px solid var(--trait);border-radius:10px;padding:1rem;overflow-x:auto;font-size:.82rem;line-height:1.55}
pre code{background:none;border:0;padding:0}
details.code{margin:1rem 0} details.code summary{cursor:pointer;font-weight:650;color:var(--accent)}
.encart{background:var(--carte);border:1px solid var(--trait);border-left:5px solid var(--clair);border-radius:12px;padding:.9rem 1.1rem;margin:1.4rem 0}
.encart.mesure{border-left-color:var(--mesure)} .encart.piege{border-left-color:var(--piege)}
.encart p{margin:.3rem 0} .encart ul{margin:.3rem 0;padding-left:1.2rem}
.etiquette{font-weight:800;font-size:.78rem;letter-spacing:.06em;text-transform:uppercase;color:var(--clair)}
.mesure .etiquette{color:var(--mesure)} .piege .etiquette{color:var(--piege)}
.tableau{overflow-x:auto;margin:1.2rem 0;border:1px solid var(--trait);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:.9rem;background:var(--carte)}
th,td{padding:.55rem .75rem;border-bottom:1px solid var(--trait);vertical-align:top;text-align:left}
th{background:var(--code);font-weight:700} tr:last-child td{border-bottom:0}
.note{font-size:.9rem;color:var(--discret)}
figure{margin:1.6rem 0;overflow-x:auto}
figure svg.schema{min-width:640px}
figcaption{font-size:.88rem;color:var(--discret);margin-top:.5rem;text-align:center}
/* sur téléphone, un schéma est plus large que l'écran : on dit qu'il se fait glisser */
@media (max-width:680px){
  figure::before{display:block;position:sticky;left:0;width:max-content;font-size:.78rem;color:var(--discret);margin:0 0 .35rem}
  :lang(fr) figure::before{content:"↔ faites glisser le schéma pour le voir en entier"}
  :lang(en) figure::before{content:"↔ swipe the diagram to see all of it"}
}
ol.lecons li{margin:.5rem 0}
/* le fil conducteur, en fin de chapitre : ce qui vient d'être réglé, et ce qui reste */
.suite{margin:1.6rem 0 0;padding-left:1.6rem;position:relative;color:var(--discret);font-style:italic}
.suite::before{content:"→";position:absolute;left:0;font-style:normal;color:var(--accent2);font-weight:700}
footer{border-top:1px solid var(--trait);margin-top:4rem;padding:1.6rem 1.15rem 3rem;text-align:center;color:var(--discret);font-size:.9rem}
footer .liens-pied a{margin:0 .4rem} footer .autre-langue a{font-weight:650}
/* schémas */
svg.schema{width:100%;height:auto;display:block;font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
svg .b{fill:var(--carte);stroke:var(--trait-fort);stroke-width:1.2} svg .b.fort{stroke:var(--accent);stroke-width:1.8}
svg .t{fill:var(--texte);font-size:13.5px;font-weight:650} svg .st{fill:var(--discret);font-size:11.5px} svg .t.blanc{fill:#fff}
svg .f{stroke:var(--discret);stroke-width:1.6;fill:none} svg .fp{stroke-dasharray:5 4} svg .pointe{fill:var(--discret)}
svg .fe{fill:var(--accent);font-size:12px;font-weight:700} svg .f.refus{stroke:var(--refus)} svg .refus-t{fill:var(--refus)}
svg .z{stroke-width:1.2} svg .z-nom{font-size:11.5px;font-weight:800;letter-spacing:.03em}
svg .z-edge{fill:#2563eb12;stroke:#2563eb66} svg .z-nom-edge{fill:#2563eb}
svg .z-llm{fill:#7c3aed10;stroke:#7c3aed66} svg .z-nom-llm{fill:#7c3aed}
svg .z-mon{fill:#05966912;stroke:#05966966} svg .z-nom-mon{fill:#059669}
svg .z-site{fill:#d9770612;stroke:#d9770666} svg .z-nom-site{fill:#d97706}
svg .jeton{stroke:var(--accent2)} svg .barre-0{fill:#2563eb} svg .barre-1{fill:#7c3aed}
svg .palier-0{stroke:#059669} svg .palier-1{stroke:#2563eb} svg .palier-2{stroke:#7c3aed} svg .palier-3{stroke:#db2777}
svg .couche{fill:none;stroke-width:1.6} svg .couche-0{stroke:#2563eb;fill:#2563eb0d} svg .couche-1{stroke:#7c3aed} svg .couche-2{stroke:#059669}
svg .couche-3{stroke:#d97706} svg .couche-4{stroke:#db2777}
svg .etat{stroke:none} svg .demarre{fill:#94a3b855} svg .sert{fill:#059669} svg .arret{fill:#d97706}
svg .entete{fill:var(--discret);font-size:11px;font-weight:800;letter-spacing:.06em}
svg .ech{stroke-width:2.2} svg .ech-0{stroke:#059669} svg .ech-1{stroke:#2563eb} svg .ech-2{stroke:#7c3aed} svg .ech-3{stroke:#d97706} svg .ech-4{stroke:#dc2626}
/* schémas ajoutés : pastilles d'étape, places de calcul, mémoire, graphiques (palettes validées en clair et en sombre) */
svg .pastille{fill:var(--accent)} svg .t.sur,svg .st.sur{fill:var(--sur-accent)} svg .st.blanc{fill:#fff}
svg .place{fill:#7c3aed24;stroke:#7c3aed;stroke-width:1.2}
svg .mem-0{fill:#2563eb} svg .mem-1{fill:#059669} svg .mem-2{fill:#d97706} svg .mem-3{fill:var(--code);stroke:var(--trait-fort);stroke-dasharray:4 3}
svg .repere{stroke:var(--texte);stroke-width:1.2;stroke-dasharray:3 3;fill:none} svg .axe{stroke:var(--trait-fort);stroke-width:1;fill:none}
svg .b.refus-b{stroke:var(--refus)} svg polygon.b{stroke-width:1.8}
svg .ok{fill:var(--s-ok)} svg .att{fill:var(--s-att)} svg .ko{fill:var(--s-ko)}
svg .c-sys{fill:#7c3aed} svg .c-inf{fill:#059669} svg .c-lb{fill:#2563eb} svg .conso{fill:var(--accent)}
/* « Le détail » : ce qu'un lecteur pressé peut sauter, replié sous le texte qui le résume */
details.plus{margin:1rem 0;border:1px solid var(--trait);border-left:4px solid var(--trait-fort);border-radius:10px;background:var(--carte);padding:0 1rem}
details.plus>summary{cursor:pointer;font-weight:650;font-size:.93rem;color:var(--discret);padding:.6rem 0}
details.plus>summary:hover{color:var(--texte)}
details.plus[open]>summary{color:var(--texte);border-bottom:1px solid var(--trait);margin-bottom:.4rem}
details.plus>:last-child{margin-bottom:.9rem}
details.plus p,details.plus li{font-size:.97rem}
@media (max-width:640px){body{font-size:17px}.hero{padding-top:2rem}h2{font-size:1.4rem}}
/* sur téléphone, un tableau de 3 colonnes ou plus devient une pile de fiches : chaque ligne est une carte, chaque valeur porte le nom de sa colonne */
@media (max-width:640px){
  .tableau.cartes{border:0;border-radius:0;overflow:visible}
  .tableau.cartes table,.tableau.cartes tbody,.tableau.cartes tr,.tableau.cartes td{display:block;width:100%}
  .tableau.cartes table{background:none}
  .tableau.cartes thead{display:none}
  .tableau.cartes tr{background:var(--carte);border:1px solid var(--trait);border-radius:12px;padding:.55rem .85rem;margin:0 0 .7rem}
  .tableau.cartes td{border:0;padding:.25rem 0}
  .tableau.cartes td::before{content:attr(data-label);display:block;font-size:.7rem;font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:var(--discret)}
  .tableau.cartes td:first-child{font-size:1.02rem;padding-bottom:.4rem;margin-bottom:.2rem;border-bottom:1px solid var(--trait)}
  .tableau.cartes td:first-child::before{display:none}
  .tableau.cartes td.nb:first-child::before{display:inline;content:attr(data-label) " : ";font-size:inherit;font-weight:400;letter-spacing:0;text-transform:none;color:var(--discret)}
  .tableau.cartes td:empty{display:none}
}
"""


def typographie_fr(contenu):
    """Espaces insécables du français, hors balises et hors code."""
    morceaux = re.split(r"(<pre[\s\S]*?</pre>|<code[\s\S]*?</code>|<[^>]+>)", contenu)
    for i, m in enumerate(morceaux):
        if not m or m.startswith("<"):
            continue
        m = re.sub(r" ([:;?!])", "\u202f\\1", m)
        m = m.replace("« ", "«\u00a0").replace(" »", "\u00a0»")
        m = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "\u202f", m)          # 1 024, 32 768 : jamais coupés en fin de ligne
        m = re.sub(r"(?<=\d) (?=[€%]|(?:Go|Gio|Mio|Kio|Mo|Ko|ms|s|h|min|vCPU|jetons?|mots?|bits?|centimes|jours)\b)", "\u00a0", m)   # 83 €, 15 jetons/s
        morceaux[i] = m
    return "".join(morceaux)


def typographie_en(contenu):
    """En anglais, seulement le nombre et son unité : jamais séparés en fin de ligne."""
    morceaux = re.split(r"(<pre[\s\S]*?</pre>|<code[\s\S]*?</code>|<[^>]+>)", contenu)
    for i, m in enumerate(morceaux):
        if m and not m.startswith("<"):
            morceaux[i] = re.sub(r"(?<=\d) (?=(?:GB|GiB|MiB|KiB|MB|ms|s|vCPUs?|tokens?|words|bits?)\b)", "\u00a0", m)
    return "".join(morceaux)


def cartes(contenu):
    """Tableaux de 3 colonnes ou plus : data-label sur chaque cellule, pour l'affichage en fiches sur téléphone."""
    def tableau(m):
        bloc = m.group(0)
        tetes = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<th>(.*?)</th>", bloc, re.S)]
        if len(tetes) < 3:
            return bloc

        def ligne(r):
            rang = iter(tetes)
            rangee = re.sub(r"<td(?=[ >])", lambda _: f'<td data-label="{esc(next(rang, ""))}"', r.group(0))
            # Première cellule qui n'est qu'un nombre (« 4 », « 12 ») : en fiche, elle garde le nom de sa colonne, sinon elle ne dit rien.
            premiere = re.search(r"<td data-label=\"[^\"]*\">(.*?)</td>", rangee, re.S)
            if premiere and re.fullmatch(r"[\d\s.,×~≈%€/-]+", re.sub(r"<[^>]+>", "", premiere.group(1)).strip() or "x"):
                rangee = rangee.replace("<td data-label=", '<td class="nb" data-label=', 1)
            return rangee
        bloc = re.sub(r"<tr>.*?</tr>", ligne, bloc, flags=re.S)
        return bloc.replace('<div class="tableau">', '<div class="tableau cartes">', 1)
    return re.sub(r'<div class="tableau"><table>.*?</table></div>', tableau, contenu, flags=re.S)


COURTS_NAV = {
    "fr": {"/": "Chat", "/article/": "Article", "/status/": "Statut", "https://ko-fi.com/hidigoudi": "Soutenir", "https://matthieu.meurillon.net/": "Auteur"},
    "en": {"/": "Chat", "/article/en/": "Article", "/status/": "Status", "https://ko-fi.com/hidigoudi": "Support", "https://matthieu.meurillon.net/": "Author"},
}
BOUTONS_COURTS = {
    "fr": [("📊 L'état du service en direct", "📊 État du service"), ("💻 Le code sur GitHub", "💻 Le code")],
    "en": [("📊 See the live service status", "📊 Live status"), ("💻 The code on GitHub", "💻 The code")],
}
# Le fil conducteur : le lab se construit étage par étage. Chaque chapitre de construction (4 à 16) dit à quel étage il se trouve.
ETAGES = {
    "fr": (["Socle", "Modèle", "Entrée", "API", "Routeur", "Chat", "Protection", "Supervision", "Exploitation"],
           "Où en est la construction du lab", "Étage {} sur {} · {}"),
    "en": (["Foundation", "Model", "Entry", "API", "Router", "Chat", "Protection", "Monitoring", "Operations"],
           "How far the lab is built", "Layer {} of {} · {}"),
}
ETAGE_DU_CHAPITRE = {4: 0, 5: 1, 6: 1, 7: 2, 8: 3, 9: 4, 10: 5, 11: 5, 12: 6, 13: 6, 14: 7, 15: 8, 16: 8}
ACCROCHES = {
    "fr": ["Pourquoi ce lab, à quoi il ressemble, et de qui il s'inspire.", "Les machines, puis le modèle : ce sur quoi tout le reste repose.",
           "De l'adresse publique jusqu'au chat : chaque étage ajouté au-dessus du modèle.", "Un lien public attire tout le monde : ce qui empêche d'entrer, de fuiter, d'abuser.",
           "Le voir tourner, le mettre à jour sans le couper, savoir ce qu'il coûte.", "Ce qui m'a surpris, ce qu'il faudrait à grande échelle, comment le refaire, et ce que le lab ne fait pas."],
    "en": ["Why this lab, what it looks like, and who inspired it.", "The machines, then the model: what everything else rests on.",
           "From the public address up to the chat: each layer added on top of the model.", "A public link attracts everyone: what keeps people from getting in, leaking data or abusing it.",
           "Watching it run, updating it without downtime, knowing what it costs.", "What surprised me, what large scale would need, how to rebuild it, and what the lab doesn't do."],
}
PILE = ["Kubernetes", "OpenTofu", "Envoy Gateway", "cert-manager", "LiteLLM", "llama.cpp", "Qwen3", "Open WebUI", "PostgreSQL + pgvector", "Redis", "Prometheus", "Grafana"]
def fil_conducteur(langue, contenu):
    """Sous le titre des chapitres 4 à 16 : la frise des étages, celui du chapitre en évidence, les précédents marqués comme faits."""
    noms, titre, compact = ETAGES[langue]
    premier = {}                                        # étage → id de son premier chapitre (cible du lien)
    for ident, numero, _ in chapitres(contenu):
        premier.setdefault(ETAGE_DU_CHAPITRE.get(int(numero)), ident)

    def frise(m):
        etage = ETAGE_DU_CHAPITRE.get(int(m.group(2)))
        if etage is None:
            return m.group(0)
        items = "".join(
            f'<li class="{"ici" if k == etage else "fait" if k < etage else "avenir"}"{" aria-current=" + chr(34) + "step" + chr(34) if k == etage else ""}>'
            f'<a href="#{premier[k]}">{esc(nom)}</a></li>' for k, nom in enumerate(noms))
        return (m.group(0) + f'\n  <nav class="fil" aria-label="{esc(titre)}"><ol>{items}</ol>'
                f'<p class="compact">{esc(compact.format(etage + 1, len(noms), noms[etage]))}</p></nav>')
    return MOTIF_CHAPITRE.sub(frise, contenu)


ROMAINS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]
MOTIF_CHAPITRE = re.compile(r'<section id="([a-z0-9-]+)">\s*<h2><span class="num">(\d+)</span>(.*?)</h2>', re.S)


def chapitres(contenu):
    """[(id, numéro, titre)] dans l'ordre de l'article ; source unique des trois sommaires."""
    return [(m.group(1), m.group(2), re.sub(r"<[^>]+>", "", m.group(3)).strip()) for m in MOTIF_CHAPITRE.finditer(contenu)]


def navigation(langue, contenu, minutes):
    """Sommaire tiré des titres, en trois formes : cartes en tête d'article, marge sur grand écran, panneau sur téléphone.
    Insère aussi les séparateurs de partie. Renvoie (contenu, marge, tiroir)."""
    c = LANGUES[langue]
    chap = {i: (n, t) for i, n, t in chapitres(contenu)}
    dans_parties = [i for _, ids in c["parties"] for i in ids]
    assert sorted(dans_parties) == sorted(chap), f"parties incomplètes ou en trop ({langue}) : {set(dans_parties) ^ set(chap)}"
    if 'id="essentiel"' not in contenu:
        contenu = contenu.replace('<aside class="essentiel"', '<aside class="essentiel" id="essentiel"', 1)
    haut = f'<a href="#haut">{esc(c["vers_haut"])}</a><a href="#essentiel">{esc(c["lat_haut"])}</a>'
    if f'id="{c["ancre_essayer"]}"' in contenu:
        haut += f'<a href="#{c["ancre_essayer"]}">{esc(c["lat_essayer"])}</a>'
    blocs, liste = "", ""
    for k, (nom, ids) in enumerate(c["parties"]):
        etiquette = f'{c["partie"]} {ROMAINS[k]}'
        items = "".join(f'<li><a href="#{i}"><span class="n">{chap[i][0]}</span><span>{chap[i][1]}</span></a></li>' for i in ids)
        blocs += f'<div class="partie"><p class="partie-titre"><span>{etiquette}</span>{esc(nom)}</p><ol>{items}</ol></div>'
        courts = "".join(f'<li><a href="#{i}"><span class="n">{chap[i][0]}</span><span>{esc(c["courts"][i])}</span></a></li>' for i in ids)
        liste += f'<p class="lat-partie">{ROMAINS[k]} · {esc(nom)}</p><ol>{courts}</ol>'
        contenu = contenu.replace(f'<section id="{ids[0]}">',
                                  f'<div class="partie-sep"><span>{etiquette}</span>{esc(nom)}<p>{esc(ACCROCHES[langue][k])}</p></div>\n<section id="{ids[0]}">', 1)
    sommaire = (f'<nav class="sommaire" id="sommaire" aria-label="{c["sommaire"]}">'
                f'<p class="etiquette">{c["sommaire"]} · {c["lecture_txt"].format(minutes)}</p><div class="parties">{blocs}</div></nav>')
    contenu, n = re.subn(r'<nav class="sommaire".*?</nav>', lambda _: sommaire, contenu, count=1, flags=re.S)
    assert n == 1, "bloc <nav class=\"sommaire\"> introuvable"
    marge = f'<nav class="sommaire-lateral" aria-label="{c["sommaire"]}"><div class="lat-haut">{haut}</div>{liste}</nav>'
    tiroir = (f'<details class="tiroir"><summary><span aria-hidden="true">☰</span><span class="courant">{c["sommaire"]}</span></summary>'
              f'<nav class="tiroir-panneau" aria-label="{c["sommaire"]}"><div class="lat-haut">{haut}</div>{liste}</nav></details>')
    return contenu, marge, tiroir


# Seul script de la page, autorisé par son empreinte dans la CSP. Facultatif : sommaires et ancres marchent sans lui.
SCRIPT = r"""(function(){
var sections=[].slice.call(document.querySelectorAll('main section[id]'));
var liens=[].slice.call(document.querySelectorAll('.sommaire-lateral a[href^="#"], .tiroir-panneau a[href^="#"]'));
var marge=document.querySelector('.sommaire-lateral');
var tiroir=document.querySelector('.tiroir');
var courant=document.querySelector('.tiroir .courant');
var neutre=courant?courant.textContent:'';
var actif=null,attente=0,versHaut=document.querySelector('.vers-haut'),barre=document.querySelector('nav.liens'),racine=document.documentElement;
function progression(){
// course fixe : hauteur du document moins la hauteur de la fenêtre AVEC barre d'adresse (clientHeight ne bouge pas quand elle se cache)
var course=racine.scrollHeight-racine.clientHeight,y=scrollY;
var p=course>0?y/course:1;if(y+innerHeight>=racine.scrollHeight-2)p=1;
barre.style.setProperty('--lu',Math.min(1,Math.max(0,p)).toFixed(4))}
function maj(){
attente=0;if(barre)progression();if(versHaut)versHaut.classList.toggle('cache',scrollY<600);var id=null,seuil=innerHeight*0.3;
for(var i=0;i<sections.length;i++){if(sections[i].getBoundingClientRect().top<seuil)id=sections[i].id;else break}
if(id===actif)return;actif=id;
liens.forEach(function(a){a.classList.toggle('actif',a.getAttribute('href')==='#'+id)});
var dansMarge=marge&&id&&marge.querySelector('a[href="#'+id+'"]');
if(dansMarge&&marge.offsetParent!==null)marge.scrollTop=dansMarge.offsetTop-marge.clientHeight/2;
if(courant){var a=id&&document.querySelector('.tiroir-panneau a[href="#'+id+'"]');
courant.textContent=a?a.textContent.replace(/^(\d+)/,'$1/'+sections.length+' · '):neutre}
}
addEventListener('scroll',function(){if(!attente)attente=requestAnimationFrame(maj)},{passive:true});
addEventListener('resize',function(){if(!attente)attente=requestAnimationFrame(maj)},{passive:true});
maj();
if(tiroir){tiroir.addEventListener('click',function(e){if(e.target.closest('.tiroir-panneau a'))tiroir.open=false});
tiroir.addEventListener('toggle',function(){var p=tiroir.querySelector('.tiroir-panneau'),a=p&&p.querySelector('a.actif');
if(tiroir.open&&a)p.scrollTop=a.offsetTop-p.clientHeight/2})}
var autre=document.querySelector('.langues a[data-chapitres]');
if(autre)autre.addEventListener('click',function(){
var ids=autre.getAttribute('data-chapitres').split(',');
var k=sections.map(function(s){return s.id}).indexOf(actif);
if(k>=0&&ids[k])autre.href=autre.href.split('#')[0]+'#'+ids[k]});
})();"""
EMPREINTE_SCRIPT = "'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode() + "'"


def page(langue, contenu, hote):
    c = LANGUES[langue]
    contenu = typographie_fr(contenu) if langue == "fr" else typographie_en(contenu)
    contenu = cartes(contenu)
    base = "https://" + hote
    url = base + c["chemin"]
    mots = len(re.sub(r"<[^>]+>", " ", contenu).split())
    minutes = max(5, round(mots / 220))
    contenu = re.sub(r"\{\{schema:([a-z-]+)\}\}", lambda m: SCHEMAS[m.group(1)](L[langue]), contenu)
    contenu, marge, tiroir = navigation(langue, contenu, minutes)
    contenu = fil_conducteur(langue, contenu)
    contenu = re.sub(r"(<h1>)(.+?[.!?])\s+(.+?)(</h1>)", lambda m: f'{m.group(1)}{m.group(2)} <span class="sous">{m.group(3)}</span>{m.group(4)}', contenu, count=1, flags=re.S)
    for long_, court in BOUTONS_COURTS[langue]:
        contenu = contenu.replace(f'>{long_}</a>', f'><span class="long">{long_}</span><span class="court" aria-hidden="true">{court}</span></a>', 1)
    pile = "".join(f"<li>{x}</li>" for x in PILE)
    contenu = re.sub(r'(<div class="actions">.*?</div>)', lambda m: m.group(1) + f'\n  <ul class="pile" aria-label="{c["pile"]}">{pile}</ul>', contenu, count=1, flags=re.S)
    autre_langue = next(l for l in LANGUES if l != langue)
    ids_autre = ",".join(i for i, _, _ in chapitres(open(os.path.join(ICI, autre_langue + ".html"), encoding="utf-8").read()))
    nav = ""
    for texte, cible, externe in c["nav"]:
        classe = ' class="soutenir"' if "ko-fi" in cible else (' class="auteur"' if "meurillon" in cible else "")
        courant = ' aria-current="page"' if cible == c["chemin"] else ""
        cible_ext = ' target="_blank" rel="noopener noreferrer"' if externe else ""
        ico, _, libelle = texte.partition(" ")   # sur téléphone : sans émoji, libellé court, une seule rangée
        court = COURTS_NAV[langue].get(cible)
        etiquette = (f'<span class="long">{esc(libelle)}</span><span class="court" aria-hidden="true">{esc(court)}</span>' if court else esc(libelle))
        nav += f'<li><a href="{cible}"{classe}{courant}{cible_ext}><span class="ico" aria-hidden="true">{ico} </span>{etiquette}</a></li>'
    autre_texte, autre_url = c["autre_langue"]
    # Sélecteur FR | EN sans JavaScript ; lang= sur chaque libellé pour les lecteurs d'écran.
    langues = "".join(
        f'<a href="{LANGUES[l]["chemin"]}" hreflang="{l}" lang="{l}" title="{esc(LANGUES[l]["titre_langue"])}"'
        f'{" aria-current=" + chr(34) + "true" + chr(34) if l == langue else " data-chapitres=" + chr(34) + ids_autre + chr(34)}>'
        f'<span aria-hidden="true">{l.upper()}</span><span class="lecteur">{esc(LANGUES[l]["nom_langue"])}</span></a>'
        for l in LANGUES)
    jsonld = {"@context": "https://schema.org", "@type": "TechArticle", "headline": c["titre"], "description": c["description"],
              "inLanguage": langue, "datePublished": DATE, "dateModified": DATE, "url": url, "image": base + f"/article/apercu-{langue}.png",
              "author": {"@type": "Person", "url": "https://matthieu.meurillon.net/"}, "keywords": "LLM, inference, Kubernetes, LiteLLM, Open WebUI, llama.cpp, MLOps"}
    titre_page = c["titre"]
    externe = ' target="_blank" rel="noopener noreferrer"'
    liens_pied = " · ".join([f'<a href="{u}"{externe if e else ""}>{x}</a>' for x, u, e in c["nav"]]
                            + [f'<a href="https://github.com/Hidigoudi/chatbot-factory"{externe}>{"💻 Le code" if langue == "fr" else "💻 Code"}</a>'])
    return f"""<!doctype html>
<html lang="{langue}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titre_page)}</title>
<meta name="description" content="{esc(c["description"])}">
<link rel="canonical" href="{url}">
<link rel="alternate" hreflang="fr" href="{base}/article/">
<link rel="alternate" hreflang="en" href="{base}/article/en/">
<link rel="alternate" hreflang="x-default" href="{base}/article/">
<link rel="icon" href="/article/favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#2563eb">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Micro-lab">
<meta property="og:title" content="{esc(c["titre_court"])}">
<meta property="og:description" content="{esc(c["description"])}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{base}/article/apercu-{langue}.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:locale" content="{c["locale"]}">
<meta property="og:locale:alternate" content="{"en_US" if langue == "fr" else "fr_FR"}">
<meta property="article:published_time" content="{DATE}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(c["titre_court"])}">
<meta name="twitter:description" content="{esc(c["description"])}">
<meta name="twitter:image" content="{base}/article/apercu-{langue}.png">
<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>
<style>{CSS}</style>
</head>
<body id="haut">
<nav class="liens" aria-label="{"Liens du projet" if langue == "fr" else "Project links"}"><div class="barre"><ul>{nav}</ul>
<div class="langues" role="group" aria-label="{esc(c["groupe_langue"])}">{langues}</div></div></nav>
{marge}
<main>
{contenu}
</main>
{tiroir}
<noscript><style>.vers-haut.cache{{opacity:1;pointer-events:auto;transform:none}}</style></noscript>
<a class="vers-haut cache" href="#haut" aria-label="{esc(c["vers_haut_aria"])}" title="{esc(c["vers_haut_aria"])}">↑</a>
<footer>
<p class="liens-pied">{liens_pied}</p>
<p>{esc(c["pied"])}</p>
<p class="retour-haut"><a href="#haut">{esc(c["vers_haut"])}</a></p>
<p class="autre-langue"><a href="{autre_url}" hreflang="{"en" if langue == "fr" else "fr"}" lang="{"en" if langue == "fr" else "fr"}">{autre_texte}</a></p>
</footer>
<script>{SCRIPT}</script>
</body>
</html>
"""


def favicon():
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#2563eb"/>'
            '<circle cx="20" cy="22" r="6" fill="#fff"/><circle cx="44" cy="22" r="6" fill="#fff" opacity=".85"/><circle cx="32" cy="44" r="6" fill="#fff"/>'
            '<path d="M20 22 L32 44 L44 22" stroke="#fff" stroke-width="3" fill="none" opacity=".7"/></svg>')


HOTE_APERCU = [""]   # rempli par main() : adresse écrite en bas de l'image


def apercu(langue, sortie):
    """Aperçu 1200x630 pour les réseaux sociaux, qui n'affichent pas le SVG."""
    from PIL import Image, ImageDraw, ImageFont
    c = LANGUES[langue]
    img = Image.new("RGB", (1200, 630), "#0f172a")
    d = ImageDraw.Draw(img)
    for y in range(630):  # dégradé discret
        d.line([(0, y), (1200, y)], fill=(15 + y // 40, 23 + y // 30, 42 + y // 18))
    gras = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf"
    normal = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"
    if not os.path.exists(gras):
        gras = normal = None
    def police(chemin, taille):
        return ImageFont.truetype(chemin, taille) if chemin else ImageFont.load_default()
    d.rounded_rectangle([60, 56, 228, 94], radius=19, fill="#2563eb")
    d.text((80, 61), "MICRO-LAB", font=police(gras, 22), fill="#ffffff")
    titre = c["titre_court"]
    f = police(gras, 58)
    lignes, ligne = [], ""
    for mot in titre.split():
        essai = (ligne + " " + mot).strip()
        if d.textlength(essai, font=f) > 1060:
            lignes.append(ligne); ligne = mot
        else:
            ligne = essai
    lignes.append(ligne)
    y = 130
    for l in lignes[:3]:
        d.text((60, y), l, font=f, fill="#ffffff"); y += 72
    d.text((60, y + 18), c["apercu_sous"], font=police(normal, 28), fill="#a5b4fc")
    x, y2 = 60, 418
    fp = police(gras, 24)
    for puce in c["apercu_puces"]:
        w = d.textlength(puce, font=fp) + 32
        if x + w > 1140:                       # à la ligne plutôt que déborder
            x, y2 = 60, y2 + 62
        d.rounded_rectangle([x, y2, x + w, y2 + 48], radius=24, fill="#1e293b", outline="#334155", width=2)
        d.text((x + 16, y2 + 10), puce, font=fp, fill="#e2e8f0")
        x += w + 12
    d.text((60, 572), HOTE_APERCU[0] if "/" in HOTE_APERCU[0] else HOTE_APERCU[0] + "/article/", font=police(normal, 24), fill="#94a3b8")
    img.save(sortie, optimize=True)


def externaliser(html_page, hote, pages):
    """Variante hébergée hors du cluster (GitHub Pages) : article et images pointent vers `pages`, chat et supervision vers
    le cluster. CSP en balise <meta>, GitHub Pages ne permettant pas d'en-têtes."""
    cluster = "https://" + hote
    for avant, apres in ((f"{cluster}/article/en/", f"{pages}/en/"), (f"{cluster}/article/", f"{pages}/"),
                         ('href="/article/en/', f'href="{pages}/en/'), ('href="/article/', f'href="{pages}/'),
                         ('href="/status/', f'href="{cluster}/status/'), ('href="/"', f'href="{cluster}/"')):
        html_page = html_page.replace(avant, apres)
    csp = (f"default-src 'none'; script-src {EMPREINTE_SCRIPT}; style-src 'unsafe-inline'; img-src 'self' data:; "
           "base-uri 'none'; form-action 'none'")
    return html_page.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{csp}">', 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hote", required=True)
    parser.add_argument("--pages", help="adresse d'un hébergement statique (ex. GitHub Pages) : produit aussi article/pages/")
    args = parser.parse_args()
    hote = args.hote
    base = "https://" + hote
    HOTE_APERCU[0] = hote
    pages = (args.pages or "").rstrip("/")
    for langue, c in LANGUES.items():
        contenu = open(os.path.join(ICI, langue + ".html"), encoding="utf-8").read()
        texte = page(langue, contenu, hote)
        open(os.path.join(ICI, c["fichier"]), "w", encoding="utf-8").write(texte)
        apercu(langue, os.path.join(ICI, f"apercu-{langue}.png"))
        if pages:
            dossier = os.path.join(ICI, "pages", "" if langue == "fr" else "en")
            os.makedirs(dossier, exist_ok=True)
            open(os.path.join(dossier, "index.html"), "w", encoding="utf-8").write(externaliser(texte, hote, pages))
    if pages:
        HOTE_APERCU[0] = pages.split("://", 1)[-1]
        for langue in LANGUES:
            apercu(langue, os.path.join(ICI, "pages", f"apercu-{langue}.png"))
        HOTE_APERCU[0] = hote
        open(os.path.join(ICI, "pages", "favicon.svg"), "w").write(favicon())
        open(os.path.join(ICI, "pages", ".nojekyll"), "w").write("")   # GitHub Pages : servir les fichiers tels quels
        open(os.path.join(ICI, "pages", "sitemap.xml"), "w").write(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            + "".join(f'  <url><loc>{pages}{"/" if l == "fr" else "/en/"}</loc><lastmod>{DATE}</lastmod>'
                      f'<xhtml:link rel="alternate" hreflang="fr" href="{pages}/"/><xhtml:link rel="alternate" hreflang="en" href="{pages}/en/"/></url>\n'
                      for l in LANGUES) + "</urlset>\n")
        print("  pages/ : version GitHub Pages pour", pages)
    open(os.path.join(ICI, "favicon.svg"), "w").write(favicon())
    # empreinte du script, que site.sh injecte dans le script-src de nginx
    open(os.path.join(ICI, "csp-script.txt"), "w").write(EMPREINTE_SCRIPT + "\n")
    open(os.path.join(ICI, "sitemap.xml"), "w").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "".join(f'  <url><loc>{base}{c["chemin"]}</loc><lastmod>{DATE}</lastmod>'
                  f'<xhtml:link rel="alternate" hreflang="fr" href="{base}/article/"/><xhtml:link rel="alternate" hreflang="en" href="{base}/article/en/"/></url>\n'
                  for c in LANGUES.values()) + "</urlset>\n")
    open(os.path.join(ICI, "robots.txt"), "w").write(
        "User-agent: *\nAllow: /article/\nDisallow: /api/\nDisallow: /v1/\nDisallow: /c/\nDisallow: /auth\nDisallow: /status/\nDisallow: /static/\n"
        f"Sitemap: {base}/sitemap.xml\n")
    for nom in ("index.html", "index-en.html", "apercu-fr.png", "apercu-en.png", "favicon.svg", "sitemap.xml", "robots.txt"):
        print("  %-14s %7d octets" % (nom, os.path.getsize(os.path.join(ICI, nom))))


if __name__ == "__main__":
    main()
