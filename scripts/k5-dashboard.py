#!/usr/bin/env python3
"""Génère platform/06-supervision/dashboards/statut.json, le tableau de bord public de statut (Grafana).

    python3 -I scripts/k5-dashboard.py

Le JSON est versionné, non modifiable depuis l'interface. Requêtes sur des mesures agrégées uniquement, sans donnée personnelle.
"""
import json
import os

DS = {"type": "prometheus", "uid": "prometheus"}
_id = [0]


def prochain():
    _id[0] += 1
    return _id[0]


def etat(titre, expr, x, y, w=4, h=4, descr=""):
    """Tuile EN LIGNE / HORS LIGNE (1 = en ligne)."""
    return {
        "id": prochain(), "type": "stat", "title": titre, "description": descr, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": "A", "expr": expr, "instant": True}],
        "fieldConfig": {"defaults": {
            "noValue": "—",
            "mappings": [{"type": "value", "options": {
                "1": {"text": "EN LIGNE", "color": "green", "index": 0},
                "0": {"text": "HORS LIGNE", "color": "red", "index": 1}}}],
            "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "green", "value": 1}]}}, "overrides": []},
        "options": {"colorMode": "background", "graphMode": "none", "textMode": "value", "justifyMode": "center",
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}},
    }


def copies(titre, expr, attendu, x, y, w=4, h=4, descr=""):
    """Tuile « n / attendu » pour une brique en plusieurs exemplaires : verte au complet, orange s'il en manque, rouge à zéro."""
    return {
        "id": prochain(), "type": "stat", "title": titre, "description": descr, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": "A", "expr": "count(%s == 1) or vector(0)" % expr, "instant": True}],
        "fieldConfig": {"defaults": {
            "noValue": "—", "unit": "suffix: / %d" % attendu,
            "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "orange", "value": 1}, {"color": "green", "value": attendu}]}}, "overrides": []},
        "options": {"colorMode": "background", "graphMode": "none", "textMode": "value", "justifyMode": "center",
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}},
    }


def chiffre(titre, expr, x, y, w=4, h=4, unite="short", decimales=None, seuils=None, descr=""):
    pas = seuils or [{"color": "green", "value": None}]
    d = {"unit": unite, "noValue": "—", "thresholds": {"mode": "absolute", "steps": pas}}
    if decimales is not None:
        d["decimals"] = decimales
    return {
        "id": prochain(), "type": "stat", "title": titre, "description": descr, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": "A", "expr": expr, "instant": True}],
        "fieldConfig": {"defaults": d, "overrides": []},
        "options": {"colorMode": "value", "graphMode": "area", "textMode": "value", "justifyMode": "center",
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}},
    }


def courbe(titre, cibles, x, y, w=8, h=8, unite="short", descr="", empile=False):
    return {
        "id": prochain(), "type": "timeseries", "title": titre, "description": descr, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": l} for i, (e, l) in enumerate(cibles)],
        "fieldConfig": {"defaults": {"unit": unite, "custom": {
            "lineWidth": 2, "fillOpacity": 12, "showPoints": "never",
            "stacking": {"mode": "normal" if empile else "none"}}}, "overrides": []},
        "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
    }


TEXTE = """### Ce que vous regardez

Le tableau de bord **public** et **en lecture seule** du micro-lab d'inférence : de petits modèles open-weight (**Qwen3 4B et 0,6B**, quantifiés)
servis sur **CPU, sans GPU**, dans un cluster Kubernetes chez Infomaniak. Lents et parfois à côté de la plaque : c'est un laboratoire, pas un concurrent de ChatGPT.

- **Disponibilité** : des sondes testent le site toutes les 10 secondes, comme le ferait un visiteur (HTTPS et certificat compris).
- **Modèles** : vitesse de génération, requêtes en cours et en attente, lecture des questions.
- **API** : requêtes par code de réponse, latence, délai avant le premier mot.

Rafraîchie **toutes les 5 secondes**. La supervision est **isolée** du chat : s'il tombe, cette page continue de le montrer. Les mesures sont **agrégées** (aucune conversation, adresse IP,
adresse e-mail ni clé) et conservées 48 heures.
"""


def lien(titre, url, externe=False):
    return {"title": titre, "url": url, "type": "link", "icon": "external link" if externe else "dashboard", "targetBlank": externe,
            "asDropdown": False, "includeVars": False, "keepTime": False, "tags": [], "tooltip": ""}


# Même barre de liens que l'article et le chat. Adresses absolues : Grafana réécrit un lien relatif sous /status/
# (liens cassés constatés).
LIENS = [lien("💬 Le chat", "__BASE__/"), lien("📖 L'article", "__BASE__/article/"), lien("📊 État du service", "__BASE__/status/"),
         lien("☕ Soutenir", "https://ko-fi.com/hidigoudi", True), lien("🌐 L'auteur", "https://matthieu.meurillon.net/", True)]


def construire():
    p = []
    p.append({"id": prochain(), "type": "text", "title": "", "gridPos": {"x": 0, "y": 0, "w": 24, "h": 8},
              "options": {"mode": "markdown", "content": TEXTE}, "transparent": True})
    y = 8
    # Ligne 1 : ça répond ? Sondes externes, puis cibles internes
    p.append(etat("Chat", 'probe_success{sonde="chatbot"}', 0, y, 3, descr="Sonde HTTPS vers l'adresse publique du chat, certificat vérifié."))
    p.append(etat("API", 'probe_success{sonde="api"}', 3, y, 3, descr="Sans clé, l'API doit répondre 401 : elle est vivante et verrouillée."))
    p.append(etat("Article", 'probe_success{sonde="article"}', 6, y, 3, descr="Sonde HTTPS vers la page de l'article."))
    p.append(copies("Modèle 4B (copies)", 'up{job="llama",modele="qwen3-4b"}', 2, 9, y, 3, descr="Le modèle principal tourne en deux copies, une par machine. Avec une seule, le service continue, moitié moins vite."))
    p.append(etat("Modèle 0,6B", 'up{job="llama",modele="qwen3-0.6b"}', 12, y, 3, descr="Le modèle rapide (Qwen3-0.6B) répond à Prometheus."))
    p.append(etat("Embeddings", 'up{job="embeddings"}', 15, y, 3, descr="Le modèle qui transforme les textes en vecteurs (recherche dans les documents)."))
    p.append(copies("Passerelle (instances)", 'up{job="litellm"}', 2, 18, y, 3, descr="La passerelle d'API (clés, quotas, routage entre les modèles) tourne en deux instances. Avec une seule, le service continue."))
    p.append(etat("Supervision", 'up{job="prometheus"}', 21, y, 3, descr="Prometheus, qui collecte ces mesures, se surveille lui-même."))
    y += 4
    # Ligne 2 : chiffres clés
    p.append(chiffre("Certificat HTTPS (jours restants)", '(probe_ssl_earliest_cert_expiry{sonde="chatbot"} - time()) / 86400', 0, y, unite="d", decimales=0,
                     seuils=[{"color": "red", "value": None}, {"color": "orange", "value": 7}, {"color": "green", "value": 14}],
                     descr="Le certificat est renouvelé automatiquement ; une alerte se déclenche sous 14 jours."))
    p.append(chiffre("Alertes en cours", 'count(ALERTS{alertstate="firing"}) or vector(0)', 4, y,
                     seuils=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
                     descr="Règles d'alerte actuellement déclenchées : panne, saturation, certificat proche de l'expiration."))
    p.append(chiffre("Disponibilité du chat (48 h)", 'avg_over_time(probe_success{sonde="chatbot"}[48h]) * 100', 8, y, unite="percent", decimales=2,
                     seuils=[{"color": "red", "value": None}, {"color": "orange", "value": 99}, {"color": "green", "value": 99.9}],
                     descr="Part des sondes réussies depuis le démarrage de la supervision (48 heures au plus)."))
    p.append(chiffre("Générations en cours", "sum(llamacpp:requests_processing)", 12, y,
                     descr="Réponses en cours de génération, tous modèles confondus (10 emplacements en tout : 2 copies du 4B × 4, et 2 pour le 0,6B)."))
    p.append(chiffre("Requêtes en attente", "sum(llamacpp:requests_deferred)", 16, y,
                     seuils=[{"color": "green", "value": None}, {"color": "orange", "value": 2}, {"color": "red", "value": 5}],
                     descr="Requêtes qui attendent qu'un emplacement de calcul se libère."))
    p.append(chiffre("Requêtes API en cours", "sum(litellm_in_flight_requests)", 20, y, descr="Requêtes que la passerelle traite en ce moment."))
    y += 4
    # Courbes : modèles
    p.append(courbe("Vitesse de génération (jetons/s)", [("avg by (modele) (llamacpp:predicted_tokens_seconds)", "{{modele}}")], 0, y, unite="short",
                    descr="Débit moyen de génération par conversation, par modèle (moyenne des copies). Le petit modèle va plus vite : c'est l'intérêt de lui confier les questions simples."))
    p.append(courbe("Occupation des modèles", [("sum by (modele) (llamacpp:requests_processing)", "{{modele}} : en cours"), ("sum by (modele) (llamacpp:requests_deferred)", "{{modele}} : en attente")], 8, y,
                    descr="Le 4B traite 4 conversations à la fois par copie (une copie par nœud d'inférence), le 0,6B en traite 2 ; au-delà, elles attendent leur tour."))
    p.append(courbe("Lecture des questions (jetons/s)", [("avg by (modele) (llamacpp:prompt_tokens_seconds)", "{{modele}}")], 16, y,
                    descr="Vitesse à laquelle chaque modèle lit la question avant de répondre (étape de « prefill »)."))
    y += 8
    # Courbes : passerelle d'API
    p.append(courbe("Requêtes API par minute, par code de réponse", [("sum by (status_code) (rate(litellm_proxy_total_requests_metric_total[1m])) * 60", "{{status_code}}")], 0, y, unite="short",
                    descr="200 : réponse servie. 401 : clé absente ou invalide. 429 : quota dépassé, refus rapide et voulu."))
    p.append(courbe("Latence moyenne de l'API", [("sum(rate(litellm_request_total_latency_metric_sum[1m])) / sum(rate(litellm_request_total_latency_metric_count[1m]))", "latence moyenne")], 8, y, unite="s",
                    descr="Durée moyenne d'une requête complète, de la réception à la fin de la réponse."))
    p.append(courbe("Délai avant le premier mot", [("sum(rate(litellm_llm_api_time_to_first_token_metric_sum[1m])) / sum(rate(litellm_llm_api_time_to_first_token_metric_count[1m]))", "délai moyen")], 16, y, unite="s",
                    descr="Temps entre l'envoi de la question et l'arrivée du premier mot (TTFT) : c'est l'attente ressentie."))
    y += 8
    # Courbes : volumes de jetons, sondes
    p.append(courbe("Jetons par minute, côté modèles", [("sum by (modele) (rate(llamacpp:tokens_predicted_total[1m])) * 60", "{{modele}} : générés"), ("sum by (modele) (rate(llamacpp:prompt_tokens_total[1m])) * 60", "{{modele}} : lus")], 0, y,
                    descr="Un jeton vaut environ 0,6 mot en français (0,75 en anglais). « Lus » : la question et son contexte ; « générés » : la réponse."))
    p.append(courbe("Jetons par minute, côté API", [("sum by (model) (rate(litellm_input_tokens_metric_total[1m])) * 60", "{{model}} : entrée"), ("sum by (model) (rate(litellm_output_tokens_metric_total[1m])) * 60", "{{model}} : sortie")], 8, y,
                    descr="Les mêmes volumes, vus par la passerelle, par modèle réellement utilisé."))
    p.append(courbe("Temps de réponse des sondes", [("probe_duration_seconds", "{{sonde}}")], 16, y, unite="s",
                    descr="Durée d'une requête complète (DNS, TLS, réponse), mesurée depuis le cluster, par sonde."))
    y += 8
    return {
        "uid": "statut", "title": "État du micro-lab d'inférence", "tags": ["public", "lecture seule"],
        "timezone": "browser", "schemaVersion": 39, "version": 1, "editable": False, "graphTooltip": 1,
        "refresh": "5s", "time": {"from": "now-30m", "to": "now"},
        "timepicker": {"hidden": False, "refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
        "templating": {"list": []}, "annotations": {"list": []}, "panels": p, "links": LIENS,
    }


if __name__ == "__main__":
    ici = os.path.dirname(os.path.abspath(__file__))
    sortie = os.path.join(ici, "..", "platform", "06-supervision", "dashboards", "statut.json")
    os.makedirs(os.path.dirname(sortie), exist_ok=True)
    with open(sortie, "w", encoding="utf-8") as f:
        json.dump(construire(), f, ensure_ascii=False, indent=1)
    print("écrit :", os.path.normpath(sortie), "(%d panneaux)" % len(construire()["panels"]))
