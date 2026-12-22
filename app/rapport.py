"""Rapport de la semaine (J9 lot C, choix 10 de Louis, 04/12/2026).

Chaque lundi (ou à la première ouverture de Monitoring dans la semaine, à partir du lundi 8 h) et à la demande (bouton
« Rapport de la semaine » de la page Incidents) : une page de synthèse des 7 derniers jours, posée sur la fenêtre,
et un PDF dans Documents\\Monitoring\\ ; bulle « Rapport de la semaine prêt » (clic : ouvre le rapport). Réglage
« rapport_semaine » (Paramètres, coché par défaut).

Sources (relais, toutes lues dans un fil, jamais dans celui de l'interface) : /v2/incidents?jours=7 (disponibilité,
arrêts), /v2/historique?jours=7 (relances, actions), /v2/sauvegardes, /v2/batterie?h=168, /v2/etat (disque, appareils)
et, si le relais les connaît (lot A de la v0.8), /v2/disque et /v2/majsys ; sinon la ligne affiche « — ».
`collecter` (réseau), `resumer` (chiffres) et `composer_html` (mise en page) sont séparés : les deux derniers sont purs
et testés sans écran. Le PDF passe par QPdfWriter + QTextDocument (QtGui, inclus dans PySide6-Essentials, vérifié).
"""
import html
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QMarginsF, QObject, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
from PySide6.QtWidgets import QFrame, QHBoxLayout, QTextBrowser, QVBoxLayout, QWidget

from . import VERSION, client, config, formats as F, theme
from .widgets import DOUX, Bouton, BoutonRond, Verre, alpha, anim_valeur, texte

B = QFont.Weight.Bold
TITRE = "Rapport de la semaine"
HEURE_LUNDI = 8                  # le lundi, pas avant 8 h
JOURS = 7
MAX_LIGNES = 6                   # arrêts / relances listés (le PDF tient en général sur une page)
GENRES_INCIDENT = {"panne": "Panne", "travaux": "Travaux", "arret_volontaire": "Arrêt voulu", "pc_eteint": "PC éteint"}
ETATS_SAUV = {"ok": "à jour", "vieille": "trop vieille", "absente": "absente", "erreur": "en échec",
              "desactivee": "désactivée (voulu)", "inconnue": "inconnue"}


# ---------------------------------------------------------------------------------------------- dossier, semaine
def dossier_rapports() -> Path:
    """Documents\\Monitoring (Windows, OneDrive compris) ; MONITORING_RAPPORTS pour les essais."""
    if os.environ.get("MONITORING_RAPPORTS"):
        return Path(os.environ["MONITORING_RAPPORTS"])
    from PySide6.QtCore import QStandardPaths
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(docs or Path.home() / "Documents") / "Monitoring"


def _court(chemin):
    """« Documents\\Monitoring » plutôt que le chemin complet (en-tête de la vue)."""
    return "\\".join(Path(chemin).parts[-2:])


def semaine(maintenant):
    """« 2026-S49 » (semaine ISO) : un rapport automatique par semaine."""
    a, s, _ = maintenant.isocalendar()
    return f"{a}-S{s:02d}"


def nom_pdf(maintenant):
    return f"Rapport_semaine_{maintenant.strftime('%Y-%m-%d')}.pdf"


# ---------------------------------------------------------------------------------------------- collecte (réseau)
def _optionnel(relais, jeton, chemin):
    """Route du lot A (/v2/disque, /v2/majsys) : dict, ou None si le relais ne la connaît pas / erreur."""
    try:
        brut, _ = client._requete(relais, jeton, chemin, quoi=chemin)
    except client.ErreurRelais:
        return None
    return brut if isinstance(brut, dict) else None


def collecter(relais, jeton, etat=None):
    """Toutes les données du rapport (à appeler dans un fil). Une route en erreur vaut None (ligne « — »)."""
    d = {"heure": datetime.now().isoformat(timespec="seconds"), "erreurs": {}}

    def lire(cle, f):
        try:
            d[cle] = f()
        except client.ErreurRelais as e:
            d[cle] = None
            d["erreurs"][cle] = e.message
        except Exception as e:  # noqa: BLE001  un rapport ne plante jamais
            d[cle] = None
            d["erreurs"][cle] = type(e).__name__
    if etat is None:
        lire("etat", lambda: client.lire_etat(relais, jeton)[0])
    else:
        d["etat"] = etat
    lire("incidents", lambda: client.lire_incidents(relais, jeton, JOURS))
    lire("historique", lambda: client.lire_historique(relais, jeton, JOURS))
    lire("sauvegardes", lambda: client.lire_sauvegardes(relais, jeton))
    lire("batterie", lambda: client.lire_batterie(relais, jeton, JOURS * 24))
    d["disque"] = _optionnel(relais, jeton, "/v2/disque")
    d["majsys"] = _optionnel(relais, jeton, "/v2/majsys")
    return d


# ---------------------------------------------------------------------------------------------- chiffres (pur)
def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _batterie(bat, etat):
    if not bat and not etat:
        return None
    pts = (bat or {}).get("points") or []
    secondes, coupures, prec = 0.0, 0, None
    for p in pts:
        t = F.iso(p.get("t"))
        if t is None:
            continue
        if prec is not None and p.get("etat") == "decharge":
            dt = (t - prec[0]).total_seconds()
            if 0 < dt <= 900:                       # trou de relevés (PC éteint) : pas compté
                secondes += dt
            if prec[1] != "decharge":
                coupures += 1
        prec = (t, p.get("etat"))
    niveaux = [p["pct"] for p in pts if _num(p.get("pct")) is not None]
    actuel = (((etat or {}).get("systeme") or {}).get("batterie") or {}).get("niveau")
    if actuel is None and (bat or {}).get("maintenant"):
        actuel = bat["maintenant"].get("pct")
    return {"niveau": actuel, "min": min(niveaux) if niveaux else None, "max": max(niveaux) if niveaux else None,
            "heures_batterie": round(secondes / 3600, 1) if pts else None, "coupures": coupures if pts else None}


def _disque(etat, disque):
    sy = (etat or {}).get("systeme") or {}
    dg = sy.get("disque_go") or {}
    r = {"utilise": dg.get("utilise"), "total": dg.get("total"), "sante": None, "niveau": None, "details": []}
    if isinstance(disque, dict):
        res = disque.get("resume") if isinstance(disque.get("resume"), dict) else {}
        if disque.get("installe") is False:
            r["sante"] = res.get("texte") or "Relevé root non installé"
            r["niveau"] = "inconnu"
        else:
            r["sante"] = res.get("texte") or None
            r["niveau"] = res.get("niveau")
            for x in disque.get("disques") or []:
                if not isinstance(x, dict):
                    continue
                m = []
                if _num(x.get("usure_pct")) is not None:
                    m.append(f"usure {F.nombre(x['usure_pct'])} %")
                if _num(x.get("temperature_c")) is not None:
                    m.append(f"{F.nombre(x['temperature_c'])} °C")
                if _num(x.get("erreurs_media")) is not None:
                    m.append(f"{F.nombre(x['erreurs_media'])} erreur{'s' if x['erreurs_media'] > 1 else ''} média")
                if m:
                    r["details"].append((x.get("modele") or x.get("nom") or "disque") + " : " + ", ".join(m))
    return r


def _majsys(m):
    """Route /v2/majsys du lot A (format lu avec tolérance) -> {"texte", "niveau"} ou None."""
    if not isinstance(m, dict):
        return None
    res = m.get("resume") if isinstance(m.get("resume"), dict) else {}
    morceaux = []
    nb = _num(m.get("nb"))
    if nb is None and isinstance(m.get("paquets"), list):
        nb = len(m["paquets"])
    sec = m.get("nb_securite", m.get("securite"))           # lot A : nb_securite ; repli : securite
    sec = len(sec) if isinstance(sec, list) else _num(sec)
    if nb is not None:
        morceaux.append(f"{F.nombre(nb)} mise{'s' if nb > 1 else ''} à jour en attente")
    if sec:
        morceaux.append(f"dont {F.nombre(sec)} de sécurité")
    red = m.get("redemarrage")
    if red is True or (isinstance(red, dict) and red.get("requis") is True):
        morceaux.append("redémarrage demandé")
    texte_ = res.get("texte") or (", ".join(morceaux) if morceaux else None)
    if not texte_:
        return None
    niveau = res.get("niveau") or ("attention" if sec else "ok")
    if sec and niveau not in ("attention", "panne"):     # J9 C6 : orange dès 1 mise à jour de sécurité
        niveau = "attention"
    return {"texte": texte_, "niveau": niveau}


def resumer(d, maintenant=None):
    """Chiffres du rapport à partir de `collecter`. Pur."""
    maintenant = maintenant or F.iso(d.get("heure")) or datetime.now()
    etat = d.get("etat") or {}
    r = {"debut": maintenant - timedelta(days=JOURS), "fin": maintenant, "heure": maintenant}
    # disponibilité et arrêts
    inc = d.get("incidents")
    if inc:
        r["sites"] = [{"nom": s.get("nom") or s.get("id") or "?", "dispo": s.get("disponibilite"),
                       "nb": s.get("nb") or 0, "minutes": s.get("minutes_hors_ligne") or 0,
                       "surveille": bool(s.get("surveille_depuis"))} for s in inc.get("sites") or []]
        tous = [(s.get("nom") or s.get("id") or "?", i) for s in inc.get("sites") or [] for i in s.get("incidents") or []]
        tous.sort(key=lambda x: x[1].get("debut") or "", reverse=True)
        r["incidents"] = [{"site": n, "debut": i.get("debut"), "duree_min": i.get("duree_min"),
                           "cause": GENRES_INCIDENT.get(i.get("cause"), "Arrêt"), "action": i.get("action") or ""}
                          for n, i in tous]
        dispos = [s["dispo"] for s in r["sites"] if s["dispo"] is not None]
        r["dispo_min"] = min(dispos) if dispos else None
        r["arrets"] = sum(s["nb"] for s in r["sites"])
        r["minutes"] = sum(s["minutes"] for s in r["sites"])
    else:
        r["sites"], r["incidents"], r["dispo_min"], r["arrets"], r["minutes"] = None, [], None, None, None
    # relances et actions
    h = d.get("historique")
    if h:
        ev = h.get("evenements") or []
        r["actions"] = {"louis": h["compte"].get("louis", 0), "claude": h["compte"].get("claude", 0),
                        "gardien": h["compte"].get("gardien", 0),
                        "relances_auto": sum(1 for e in ev if e["qui"] == "gardien" and "relance" in e["quoi"].lower()
                                             and e["resultat"] != "en_cours"),
                        "echecs": sum(1 for e in ev if e["resultat"] == "echec"),
                        "notables": [e for e in ev if e["resultat"] == "echec" or
                                     ("relance" in e["quoi"].lower() and e["resultat"] != "en_cours")][:8]}
    else:
        r["actions"] = None
    # batterie, sauvegardes, disque, mises à jour
    r["batterie"] = _batterie(d.get("batterie"), etat)
    sv = d.get("sauvegardes")
    r["sauvegardes"] = None if not sv else {
        "texte": (sv.get("resume") or {}).get("texte") or "", "niveau": (sv.get("resume") or {}).get("niveau"),
        "elements": [{"nom": e["nom"], "etat": e["etat"], "age_h": e.get("age_h")} for e in sv.get("elements") or []]}
    r["disque"] = _disque(etat, d.get("disque"))
    r["majsys"] = _majsys(d.get("majsys"))
    # appareils Tailscale (présence v0.8)
    apps = ((etat.get("tailscale") or {}).get("appareils")) or []
    r["appareils"] = [(a["nom"], ((a.get("presence") or {}).get("passages_7j") or 0), a.get("en_ligne"))
                      for a in apps if a.get("role") != "serveur"]
    # verdict
    if r["arrets"] is None:
        r["verdict"] = ("inconnu", "Incidents indisponibles (relais pas à jour ou injoignable).")
    elif r["arrets"] == 0:
        r["verdict"] = ("ok", "Semaine calme : aucun arrêt des sites.")
    else:
        pire = r["dispo_min"]
        niveau = "panne" if pire is not None and pire < 98 else "attention"
        r["verdict"] = (niveau, f"{r['arrets']} arrêt{'s' if r['arrets'] > 1 else ''} sur la semaine, "
                                f"{_duree_min(r['minutes'])} hors ligne au total.")
    return r


def _duree_min(m):
    if m is None:
        return "—"
    m = int(round(m))
    if m >= 60:
        return f"{m // 60} h {m % 60:02d}"
    return f"{m} min"


# ---------------------------------------------------------------------------------------------- mise en page (pur)
def couleurs(t, pdf=False):
    """Couleurs du HTML (hex seulement : QTextDocument ne connaît pas rgba) : thème courant à l'écran, mélangées au
    fond de la vue (voile sombre ou fond clair) ; PDF = palette claire sur blanc (imprimable)."""
    if pdf:
        t = theme.theme_de("nuit", "clair")
    sombre = QColor(t["fond"]).lightnessF() < .5 and not pdf
    base = QColor("#ffffff") if pdf else (QColor("#070b1d") if sombre else QColor(t["fond"]))

    def hx(q):
        return QColor(q).name()

    def m(q, a):
        return melange_hex(q, a, base)
    return {"texte": hx(t["texte"]), "discret": m(t["texte"], .64), "bleu": hx(t["bleu"]),
            "ok": hx(t["vert_texte"]), "attention": hx(t["orange_texte"]), "panne": hx(t["rouge"]),
            "inconnu": hx(t["gris"]), "barre_ok": hx(t["vert"]),
            "carte": m(QColor("#ffffff"), .07) if sombre else ("#f4f6fc" if pdf else m(QColor("#ffffff"), .6)),
            "piste": m(t["texte"], .14 if sombre else .10)}


def melange_hex(q, a, base=None):
    """Couleur q à `a` d'opacité posée sur `base` (blanc par défaut) : hex opaque."""
    q, b = QColor(q), QColor(base or "#ffffff")
    return QColor(round(b.red() + (q.red() - b.red()) * a), round(b.green() + (q.green() - b.green()) * a),
                  round(b.blue() + (q.blue() - b.blue()) * a)).name()


def _e(x):
    return html.escape(str(x)) if x is not None else "—"


def _ton_dispo(d):
    if d is None:
        return "inconnu"
    return "ok" if d >= 99.5 else "attention" if d >= 98 else "panne"


def _barre(frac, coul, c, largeur=100):
    frac = max(0.0, min(1.0, frac or 0.0))
    p = int(round(frac * largeur))
    if p <= 0:
        cellules = f'<td width="{largeur}%" bgcolor="{c["piste"]}"></td>'
    elif p >= largeur:
        cellules = f'<td width="{largeur}%" bgcolor="{coul}"></td>'
    else:
        cellules = f'<td width="{p}%" bgcolor="{coul}"></td><td width="{largeur - p}%" bgcolor="{c["piste"]}"></td>'
    return (f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:3px"><tr style="font-size:3pt">'
            f'{cellules}</tr></table>')


def _section(titre, corps, c):
    return (f'<table width="100%" cellspacing="0" cellpadding="12" style="margin-top:10px" bgcolor="{c["carte"]}">'
            f'<tr><td><p style="margin:0;font-size:12pt;font-weight:600;color:{c["bleu"]}">{_e(titre)}</p>'
            f'{corps}</td></tr></table>')


def _chiffre(valeur, libelle, ton, c):
    return (f'<td width="25%" align="left"><p style="margin:0;font-size:18pt;font-weight:700;color:{c[ton]}">'
            f'{valeur}</p><p style="margin:0;font-size:9pt;color:{c["discret"]}">{libelle}</p></td>')


def _ligne_kv(cle, valeur, c, ton=None):
    coul = c[ton] if ton else c["texte"]
    return (f'<tr><td width="34%" style="color:{c["discret"]};padding:3px 0">{cle}</td>'
            f'<td style="color:{coul};padding:3px 0;font-weight:600">{valeur}</td></tr>')


def composer_html(r, c, titre=True):
    """HTML (sous-ensemble de QTextDocument) du rapport `resumer`, aux couleurs `couleurs`. titre=False : à l'écran,
    le titre est déjà dans l'en-tête de la vue."""
    morceaux = [f'<html><body style="color:{c["texte"]};font-size:10.5pt">']
    debut, fin = r["debut"], r["fin"]
    morceaux.append((f'<p style="margin:0;font-size:22pt;font-weight:700">{TITRE}</p>' if titre else '')
                    + f'<p style="margin:2px 0 6px 0;font-size:10.5pt;color:{c["discret"]}">'
                    f'Du {debut.strftime("%d/%m")} au {fin.strftime("%d/%m/%Y")} · fait le '
                    f'{fin.strftime("%d/%m/%Y à %H:%M")} · Monitoring {_e(VERSION)}</p>')
    niveau, phrase = r["verdict"]
    morceaux.append(f'<p style="margin:4px 0 4px 0;font-size:13pt;font-weight:600;color:{c[niveau]}">'
                    f'{_e(phrase)}</p>')
    # 4 chiffres
    a = r["actions"]
    dmin = r["dispo_min"]
    morceaux.append('<table width="100%" cellspacing="0" cellpadding="8" style="margin-top:6px"><tr>'
                    + _chiffre(f"{F.nombre(dmin, 2)}&nbsp;%" if dmin is not None else "—", "disponibilité du site le plus bas",
                               _ton_dispo(dmin), c)
                    + _chiffre(_e(r["arrets"]) if r["arrets"] is not None else "—", "arrêts des sites",
                               "ok" if not r["arrets"] else "attention", c)
                    + _chiffre(_duree_min(r["minutes"]), "hors ligne au total",
                               "ok" if not r["minutes"] else "attention", c)
                    + _chiffre(_e(a["relances_auto"]) if a else "—", "relances par les gardiens", "texte"
                               if a else "inconnu", c)
                    + '</tr></table>')
    # disponibilité par site
    if r["sites"]:
        lignes = ['<table width="100%" cellspacing="0" cellpadding="4" style="margin-top:6px">']
        for s in r["sites"]:
            d = s["dispo"]
            ton = _ton_dispo(d)
            detail = (f'{s["nb"]} arrêt{"s" if s["nb"] > 1 else ""} · {_duree_min(s["minutes"])}' if s["nb"]
                      else ("aucun arrêt" if s["surveille"] else "pas encore surveillé"))
            lignes.append(f'<tr><td width="30%" style="font-weight:600">{_e(s["nom"])}</td>'
                          f'<td width="16%" align="right" style="color:{c[ton]};font-weight:700">'
                          f'{F.nombre(d, 2) + "&nbsp;%" if d is not None else "—"}</td>'
                          f'<td width="28%">{_barre((d or 0) / 100, c["barre_ok"] if ton in ("ok", "inconnu") else c[ton], c)}</td>'
                          f'<td style="color:{c["discret"]}">{_e(detail)}</td></tr>')
        lignes.append('</table>')
        corps = "".join(lignes)
    else:
        corps = f'<p style="color:{c["discret"]}">—</p>'
    morceaux.append(_section("Disponibilité des sites sur 7 jours", corps, c))
    # arrêts
    if r["incidents"]:
        lignes = ['<table width="100%" cellspacing="0" cellpadding="3" style="margin-top:6px">']
        for i in r["incidents"][:MAX_LIGNES]:
            deb = i["debut"] or ""
            quand = f"{deb[8:10]}/{deb[5:7]} {deb[11:16]}" if len(deb) >= 16 else "—"
            lignes.append(f'<tr><td width="16%">{quand}</td><td width="26%" style="font-weight:600">{_e(i["site"])}</td>'
                          f'<td width="16%" style="color:{c["attention"]}">{_e(i["cause"])}</td>'
                          f'<td style="color:{c["discret"]}">{_e(i["action"])}</td>'
                          f'<td width="12%" align="right">{_duree_min(i["duree_min"]) if i["duree_min"] is not None else "en cours"}</td></tr>')
        if len(r["incidents"]) > MAX_LIGNES:
            lignes.append(f'<tr><td colspan="5" style="color:{c["discret"]}">… et {len(r["incidents"]) - MAX_LIGNES} autres '
                          f'(page Incidents)</td></tr>')
        lignes.append('</table>')
        morceaux.append(_section("Arrêts", "".join(lignes), c))
    # serveur : batterie, sauvegardes, disque, mises à jour
    lignes = ['<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:6px">']
    b = r["batterie"]
    if b:
        t_bat = f'{F.nombre(b["niveau"])} % maintenant' if b["niveau"] is not None else "niveau inconnu"
        if b["min"] is not None:
            t_bat += f' · entre {F.nombre(b["min"])} et {F.nombre(b["max"])} %'
        if b["heures_batterie"] is not None:
            t_bat += (f' · {F.nombre(b["heures_batterie"], 1)} h sur batterie'
                      + (f' ({b["coupures"]} coupure{"s" if b["coupures"] > 1 else ""} du secteur)' if b["coupures"] else ""))
        ton = "panne" if (b["min"] or 100) < 10 else "attention" if (b["min"] or 100) < 25 else None
        lignes.append(_ligne_kv("Batterie", _e(t_bat), c, ton))
    else:
        lignes.append(_ligne_kv("Batterie", "—", c))
    sv = r["sauvegardes"]
    if sv:
        det = " · ".join(f'{e["nom"].split(" :")[0]} {ETATS_SAUV.get(e["etat"], e["etat"])}' for e in sv["elements"])
        lignes.append(_ligne_kv("Sauvegardes", _e(sv["texte"] or "—") + f'<br><span style="font-weight:400;color:'
                                f'{c["discret"]}">{_e(det)}</span>', c,
                                "ok" if sv["niveau"] == "ok" else "attention"))
    else:
        lignes.append(_ligne_kv("Sauvegardes", "—", c))
    dq = r["disque"]
    if dq["utilise"] is not None and dq["total"]:
        pct = 100 * dq["utilise"] / dq["total"]
        lignes.append(_ligne_kv("Disque · espace", f'{F.nombre(dq["utilise"])} / {F.nombre(dq["total"])} Go '
                                f'({F.nombre(pct)} %)', c, "panne" if pct >= 90 else "attention" if pct >= 80 else None))
    else:
        lignes.append(_ligne_kv("Disque · espace", "—", c))
    if dq["sante"]:
        sante = _e(dq["sante"]) + "".join(f'<br><span style="font-weight:400;color:{c["discret"]}">{_e(x)}</span>'
                                          for x in dq["details"])
        lignes.append(_ligne_kv("Disque · santé", sante, c, dq["niveau"] if dq["niveau"] in c else None))
    else:
        lignes.append(_ligne_kv("Disque · santé", "—", c))
    mj = r["majsys"]
    lignes.append(_ligne_kv("Mises à jour Debian", _e(mj["texte"]) if mj else "—", c,
                            (mj["niveau"] if mj["niveau"] in ("ok", "attention", "panne") else None) if mj else None))
    if r["appareils"]:
        txt = " · ".join(f"{n} {p} connexion{'s' if p > 1 else ''}" for n, p, _ in r["appareils"] if p)
        if txt:
            lignes.append(_ligne_kv("Appareils Tailscale", _e(txt), c))
    lignes.append('</table>')
    morceaux.append(_section("Serveur", "".join(lignes), c))
    # relances et actions
    if a:
        corps = (f'<p style="margin:6px 0 2px 0">Actions de Louis : <b>{a["louis"]}</b> · de Claude : <b>{a["claude"]}</b>'
                 f' · des gardiens : <b>{a["gardien"]}</b> · en échec : <b style="color:'
                 f'{c["panne"] if a["echecs"] else c["ok"]}">{a["echecs"]}</b></p>')
        if a["notables"]:
            corps += '<table width="100%" cellspacing="0" cellpadding="3">'
            for e in a["notables"][:MAX_LIGNES]:
                q = e["quand"] or ""
                ton = "panne" if e["resultat"] == "echec" else "ok" if e["resultat"] == "ok" else "texte"
                corps += (f'<tr><td width="16%">{q[8:10]}/{q[5:7]} {q[11:16]}</td>'
                          f'<td width="14%" style="color:{c["discret"]}">{_e(e["qui"])}</td>'
                          f'<td style="color:{c[ton]};font-weight:600">{_e(e["quoi"])}</td>'
                          f'<td style="color:{c["discret"]}">{_e(e["detail"])}</td></tr>')
            corps += '</table>'
    else:
        corps = f'<p style="color:{c["discret"]}">—</p>'
    morceaux.append(_section("Relances et actions", corps, c))
    morceaux.append(f'<p style="margin-top:10px;font-size:8.5pt;color:{c["discret"]}">Données du relais du serveur '
                    f'(gardiens, historique, relevés de batterie) ; « — » = information indisponible.</p>')
    morceaux.append('</body></html>')
    return "".join(morceaux)


# ---------------------------------------------------------------------------------------------- PDF
def exporter_pdf(r, chemin):
    """Écrit le PDF (A4, couleurs claires) ; rend le chemin. Fil de l'interface (QTextDocument), ~0,1 s."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(".pdf.tmp")
    w = QPdfWriter(str(tmp))
    w.setTitle(TITRE)
    w.setCreator(f"Monitoring {VERSION}")
    w.setResolution(300)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                QMarginsF(14, 14, 14, 14), QPageLayout.Unit.Millimeter))
    doc = QTextDocument()
    doc.setDefaultFont(theme.police(10))
    doc.setDocumentMargin(0)
    doc.setHtml(composer_html(r, couleurs(None, pdf=True)))
    # document paginé à la taille de la zone imprimable (en points) : sans ça, Qt ajoute 2 cm de marge et un numéro
    # de page minuscule
    # (unités du document = pixels à 96 ppp, comme à l'écran : 1 pt = 4/3 px)
    zone = w.pageLayout().paintRect(QPageLayout.Unit.Point)
    doc.setPageSize(QSizeF(zone.width() * 4 / 3, zone.height() * 4 / 3))
    doc.print_(w)
    del w                                            # ferme le fichier
    os.replace(tmp, chemin)
    return chemin


# ---------------------------------------------------------------------------------------------- page posée sur la fenêtre
class VueRapport(QWidget):
    """Rapport posé sur la fenêtre (voile + carte de verre, comme l'aperçu du cloud). `ouvrir(fenetre, cnx)`."""
    _pret = Signal(int, object, str)

    def __init__(self, fenetre):
        super().__init__(fenetre)
        self.f = fenetre
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self._k = 0.0
        self._jeton = 0
        self.resume = None              # chiffres du rapport affiché
        self.pdf = None                 # dernier PDF écrit
        self._theme = None
        self._pret.connect(self._recu)
        self.carte = Verre(self, padding=(0, 0, 0, 0), survol=False)
        v = QVBoxLayout(self.carte)
        o = Verre.OMBRE
        v.setContentsMargins(o[0] + 24, o[1] + 16, o[2] + 24, o[3] + 18)
        v.setSpacing(10)
        self.l_titre = texte(TITRE, 16, B, role="texte")
        self.l_info = texte("", 12.5, role="discret")
        bloc = QVBoxLayout()
        bloc.setSpacing(1)
        bloc.addWidget(self.l_titre)
        bloc.addWidget(self.l_info)
        self.b_pdf = Bouton("Exporter en PDF", "principal", "fichier", petit=True)
        self.b_pdf.clicked.connect(self.exporter)
        self.b_dossier = Bouton("Ouvrir le dossier", "fantome", "dossier", petit=True)
        self.b_dossier.clicked.connect(self.ouvrir_dossier)
        self.b_actualiser = BoutonRond("rafraichir", 36, "Refaire le rapport")
        self.b_actualiser.clicked.connect(lambda: self.charger())
        self.b_fermer = BoutonRond("croix", 36, "Fermer (Échap)")
        self.b_fermer.clicked.connect(self.fermer)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addLayout(bloc, 1)
        h.addWidget(self.b_pdf)
        h.addWidget(self.b_dossier)
        h.addWidget(self.b_actualiser)
        h.addWidget(self.b_fermer)
        v.addLayout(h)
        self.vue = QTextBrowser()
        self.vue.setFrameShape(QFrame.Shape.NoFrame)
        self.vue.setOpenLinks(False)
        self.vue.viewport().setAutoFillBackground(False)
        self.vue.setAutoFillBackground(False)
        self.vue.document().setDefaultFont(theme.police(13))
        v.addWidget(self.vue, 1)
        self.hide()

    # -------------------------------------------------------------- ouverture
    def ouvrir(self, donnees=None, resume=None):
        """donnees : résultat de `collecter` déjà prêt (rapport automatique) ; sinon lu maintenant."""
        self.setGeometry(self.parentWidget().rect())
        self._placer()
        self.raise_()
        self.show()
        self.setFocus()
        if self._k < 1.0:
            anim_valeur(self, self._k, 1.0, 260, DOUX, self._voile)
        if resume is not None:
            self._afficher(resume)
        elif donnees is not None:
            self._afficher(resumer(donnees))
        else:
            self.charger()

    def charger(self):
        cnx = getattr(self.f, "cnx", None)
        relais = getattr(cnx, "relais", "") or self.f.conf.get("relais", "")
        jeton = getattr(cnx, "jeton", "") or self.f.conf.get("jeton", "")
        self._jeton += 1
        num = self._jeton
        self.l_info.setText("Préparation du rapport…")
        self.vue.setHtml("")
        etat = getattr(self.f, "etat", None)

        def travail():
            try:
                self._pret.emit(num, collecter(relais, jeton, etat), "")
            except Exception as e:  # noqa: BLE001
                self._pret.emit(num, None, f"Rapport impossible ({type(e).__name__})")
        threading.Thread(target=travail, daemon=True).start()

    def _recu(self, num, d, erreur):
        if num != self._jeton or not self.isVisible():
            return
        if d is None:
            self.l_info.setText(erreur)
            return
        self._afficher(resumer(d))

    def _afficher(self, r):
        self.resume = r
        self.pdf = None
        self._rendre()
        self.l_info.setText(f"7 derniers jours, jusqu'au {r['fin'].strftime('%d/%m/%Y %H:%M')} · PDF rangé dans "
                            f"{_court(dossier_rapports())}")

    def _rendre(self):
        if self.resume is None:
            return
        self._theme = str(theme.courant()["nom"]) + theme.palette_courante()
        barre = self.vue.verticalScrollBar().value()
        self.vue.setHtml(composer_html(self.resume, couleurs(theme.courant()), titre=False))
        self.vue.verticalScrollBar().setValue(barre)

    def exporter(self):
        if self.resume is None:
            return None
        try:
            self.pdf = exporter_pdf(self.resume, dossier_rapports() / nom_pdf(self.resume["fin"]))
        except Exception as e:  # noqa: BLE001
            self.l_info.setText(f"PDF impossible : {type(e).__name__}")
            return None
        self.l_info.setText(f"PDF enregistré : {_court(self.pdf)}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pdf)))
        return self.pdf

    def ouvrir_dossier(self):
        try:
            dossier_rapports().mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(dossier_rapports())))

    def fermer(self):
        self._jeton += 1
        self.hide()
        self._k = 0.0

    # -------------------------------------------------------------- dessin
    def _placer(self):
        r = self.rect()
        mx, my = max(24, int(r.width() * .07)), max(20, int(r.height() * .05))
        self.carte.setGeometry(r.adjusted(mx, my, -mx, -my))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer()

    def _voile(self, v):
        self._k = v
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.fermer()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if not self.carte.geometry().contains(e.position().toPoint()):
            self.fermer()

    def paintEvent(self, e):
        t = theme.courant()
        if self.resume is not None and self._theme != str(t["nom"]) + theme.palette_courante():
            QTimer.singleShot(0, self._rendre)          # thème changé pendant l'affichage : couleurs du texte
        sombre = QColor(t["fond"]).lightnessF() < .5
        p = QPainter(self)
        p.fillRect(self.rect(), alpha(QColor("#02040c") if sombre else t["texte"], (.62 if sombre else .32) * self._k))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.carte.corps().translated(self.carte.pos().x(), self.carte.pos().y())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(QColor("#070b1d") if sombre else t["fond"], .93 * self._k))
        p.drawRoundedRect(r, theme.RAYON, theme.RAYON)
        p.end()


def ouvrir(fenetre, donnees=None, resume=None):
    """Ouvre le rapport sur la fenêtre principale (créé au premier appel)."""
    vue = getattr(fenetre, "_rapport", None)
    if vue is None:
        vue = fenetre._rapport = VueRapport(fenetre)
    vue.ouvrir(donnees, resume)
    return vue


# ---------------------------------------------------------------------------------------------- rapport automatique
class RapportSemaine(QObject):
    """Une fois par semaine ISO, à partir du lundi 8 h (ou à la première mesure de la semaine si Monitoring était
    fermé) : collecte, PDF dans Documents\\Monitoring, bulle « Rapport de la semaine prêt ». Semaine faite gardée
    dans config.json (« rapport_dernier »). Créé par parametres.Options ; suit lui-même les mesures du sondeur."""
    pret = Signal(object, object, str)       # (resume, chemin du PDF ou None, erreur)

    def __init__(self, fenetre, horloge=None):
        super().__init__(fenetre)
        self.f = fenetre
        self.conf = fenetre.conf
        self.horloge = horloge or datetime.now
        self.dernier = None                      # (resume, pdf) du dernier rapport automatique
        self._bulle = 0.0
        self.pret.connect(self._montrer)
        sondeur = getattr(fenetre, "sondeur", None)
        if sondeur is not None:
            sondeur.recu.connect(lambda etat, *_: self.verifier(getattr(self.f, "etat", None) or etat))
        self._relie = False

    def a_faire(self, maintenant=None):
        maintenant = maintenant or self.horloge()
        if not self.conf.get("rapport_semaine", True):
            return False
        if self.conf.get("rapport_dernier") == semaine(maintenant):
            return False
        return not (maintenant.weekday() == 0 and maintenant.hour < HEURE_LUNDI)

    def verifier(self, etat):
        maintenant = self.horloge()
        if etat is None or not self.a_faire(maintenant):
            return False
        self.conf["rapport_dernier"] = semaine(maintenant)
        try:
            config.ecrire(self.conf)
        except OSError:
            pass
        relais, jeton = self.conf.get("relais", ""), self.conf.get("jeton", "")

        def travail():
            try:
                r = resumer(collecter(relais, jeton, etat), maintenant)
            except Exception as e:  # noqa: BLE001
                self.pret.emit(None, None, f"Rapport impossible ({type(e).__name__})")
                return
            self.pret.emit(r, None, "")
        threading.Thread(target=travail, daemon=True).start()
        return True

    def _montrer(self, r, _pdf, erreur):
        pdf = None
        if r is not None:
            try:                                          # QTextDocument : dans le fil de l'interface
                pdf = exporter_pdf(r, dossier_rapports() / nom_pdf(r["fin"]))
            except Exception as e:  # noqa: BLE001
                erreur = f"PDF impossible ({type(e).__name__})"
        self.dernier = (r, pdf)
        if r is None:
            return
        texte_ = r["verdict"][1] + ("\nPDF : " + str(pdf) if pdf else ("\n" + erreur if erreur else "")) \
            + "\nClic : ouvrir le rapport."
        zn = getattr(self.f, "zone_notif", None)
        if zn is not None and getattr(zn, "tray", None) is not None:
            from PySide6.QtWidgets import QSystemTrayIcon
            self._bulle = time.monotonic()
            if not self._relie:                           # clic sur la bulle : ouvre le rapport (en plus de la fenêtre)
                zn.tray.messageClicked.connect(self._bulle_cliquee)
                self._relie = True
            zn.tray.showMessage("Rapport de la semaine prêt", texte_, QSystemTrayIcon.MessageIcon.Information, 12000)

    def _bulle_cliquee(self):
        if self.dernier and self.dernier[0] is not None and time.monotonic() - self._bulle < 20:
            QTimer.singleShot(150, lambda: ouvrir(self.f, resume=self.dernier[0]))
