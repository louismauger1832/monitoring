"""Client du relais (contrat v2, ~/Projet/monitoring/working/contrat_api.md + jalons/J1/etat.md § 5).

Sans Qt et sans dépendance (urllib) : testable seul.
  - lire_etat()      GET  /v2/etat           état NORMALISÉ (toutes les clés présentes, mesure impossible = None)
  - envoyer_action() POST /v2/action         ordre On / Off / Relancer -> {"id_action", "duree_max_s", ...}
  - lire_journal()   GET  /v2/journal/<svc>  lignes déjà masquées par le relais
  - lire_batterie()  GET  /v2/batterie?h=    courbe, repères, phases, prévision (calculs de batterie_historique)
  - lire_conso()     GET  /v2/conso?h=       watts dans le temps
Toute erreur lève ErreurRelais avec un message en français (jamais d'exception brute vers l'interface).
"""
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

DELAI_S = 8          # contrat : délai 8 s
NIVEAUX = ("ok", "attention", "panne")
ETATS_PASTILLE = ("normal", "modif", "relance", "gardien", "eteint")     # contrat v2, statut.py
SENS = ("on", "off", "relancer")
# Q3 (décisions de Louis, J2) : les 4 sites On / Off / Relancer ; « Relancer » seul sur ces services.
SERVICES_RELANCER = ("devis-gardien", "cloud-ensemble", "tailscale-orbit", "tailscale-famille", "tailscale-cloud")
JAMAIS = ("terminal", "relais")
# contrat v2 § 5.3 : journaux de la liste blanche (fichier côté serveur), dans l'ordre d'affichage
JOURNAUX = ("devis", "devis-gardien", "site-familial", "orbit", "relais", "tailscale-orbit", "tailscale-famille",
            "tailscale-cloud", "cloud-ensemble",
            "orbit-gardien", "famille-gardien", "cloud-gardien", "devis-ordres")   # B7 : gardiens (liste du relais)
PERIODES_BATTERIE = (6, 12, 24, 72, 168)


def _secondes(x):
    """1.5 -> « 1,5 » ; 8 -> « 8 » (B7 : virgule française)."""
    return f"{x:g}".replace(".", ",")


class ErreurRelais(Exception):
    """genre ∈ hors_ligne | delai | jeton | http | format | refus | occupe | requete | introuvable ;
    message lisible par Louis ; code HTTP s'il y en a un."""

    def __init__(self, genre, message, code=None):
        super().__init__(message)
        self.genre = genre
        self.message = message
        self.code = code


# ---------------------------------------------------------------------------------------------- signature (lot P)
# Lot P (1.2, 07/12/2026) : à CHAQUE requête au relais, l'appli dit quel PC l'envoie et quelle version y tourne
# (Louis : que Claude sache quel PC il utilise, pc-fixe ou pc-portable, et la version de chacun). Noms d'en-têtes =
# contrat figé avec le relais. Rien n'est envoyé au cloud WebDAV (cloud_client.py n'utilise pas cette fonction).
ENTETE_APPAREIL = "X-Monitoring-Appareil"
ENTETE_VERSION = "X-Monitoring-Version"
ENTETE_UTILISATEUR = "X-Monitoring-Utilisateur"
_HORS_NOM = re.compile(r"[^a-z0-9._-]")
_HORS_VERSION = re.compile(r"[^A-Za-z0-9 ._()+-]")  # même motif que le relais (monitoring_appareils)
_signature = None


def filtrer_nom(texte, longueur=64):
    """Nom de machine / d'utilisateur : minuscules, seuls [a-z0-9._-] (autres caractères → « - »), 64 car. max."""
    t = _HORS_NOM.sub("-", str(texte or "").strip().lower())
    return t.strip("-")[:longueur]


def filtrer_version(texte, longueur=40):
    """Version : seuls [A-Za-z0-9 ._()+-] comme au relais (accents, « / », « : », « , », retours à la ligne… → « - »),
    40 car. max."""
    return _HORS_VERSION.sub("-", str(texte or "").strip())[:longueur].strip()


def calculer_signature(environ=None, hote=None, version=None):
    """En-têtes de signature (dict) ; X-Monitoring-Utilisateur seulement s'il est connu. Sans effet de bord."""
    env = os.environ if environ is None else environ
    if hote is None:
        try:
            hote = socket.gethostname()
        except OSError:
            hote = ""
    if version is None:
        try:
            from . import VERSION as version
        except ImportError:
            version = ""
    sig = {ENTETE_APPAREIL: filtrer_nom(env.get("COMPUTERNAME") or hote) or "inconnu",
           ENTETE_VERSION: filtrer_version(version) or "inconnue"}
    utilisateur = filtrer_nom(env.get("USERNAME") or "")
    if utilisateur:
        sig[ENTETE_UTILISATEUR] = utilisateur
    return sig


def signature_appareil():
    """Signature calculée une fois (machine, version, utilisateur), réutilisée par toutes les requêtes au relais.
    Renvoie une copie (l'appelant peut la compléter sans toucher à l'original)."""
    global _signature
    if _signature is None:
        _signature = calculer_signature()
    return dict(_signature)


# ---------------------------------------------------------------------------------------------- transport
def _url(relais, chemin):
    base = relais.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = "http://" + base
    return base + chemin


def _requete(relais, jeton, chemin, delai=DELAI_S, corps=None, quoi="cette route"):
    """(objet JSON, durée en ms). Les codes d'erreur deviennent des ErreurRelais au genre précis."""
    donnees = None
    entetes = signature_appareil()
    entetes.update({"Authorization": f"Bearer {jeton.strip()}", "Accept": "application/json"})
    if corps is not None:
        donnees = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        entetes["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(_url(relais, chemin), data=donnees, headers=entetes,
                                 method="POST" if corps is not None else "GET")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=delai) as rep:
            brut = rep.read()
    except urllib.error.HTTPError as e:
        texte = _erreur_json(e)
        suite = f" : {texte}" if texte else "."
        if e.code == 401:
            raise ErreurRelais("jeton", "Le relais refuse le jeton" + suite, 401) from None
        if e.code == 404:
            raise ErreurRelais("introuvable", texte or f"Ce relais ne connaît pas {quoi} (relais pas à jour ?).",
                               404) from None
        if e.code == 403:
            raise ErreurRelais("refus", texte or "Action interdite depuis Monitoring.", 403) from None
        if e.code == 409:
            raise ErreurRelais("occupe", texte or "Une action est déjà en cours sur cette cible.", 409) from None
        if e.code == 400:
            raise ErreurRelais("requete", texte or "Demande refusée par le relais (400).", 400) from None
        raise ErreurRelais("http", f"Le relais répond {e.code}" + suite, e.code) from None
    except (socket.timeout, TimeoutError):
        raise ErreurRelais("delai", f"Le relais ne répond pas (plus de {_secondes(delai)} s).") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise ErreurRelais("delai", f"Le relais ne répond pas (plus de {_secondes(delai)} s).") from None
        raise ErreurRelais("hors_ligne", "Relais injoignable (serveur éteint, Tailscale coupé ?).") from None
    except (OSError, ValueError) as e:
        raise ErreurRelais("hors_ligne", f"Relais injoignable ({type(e).__name__}).") from None
    ms = (time.perf_counter() - t0) * 1000
    try:
        return json.loads(brut.decode("utf-8")), ms
    except (UnicodeDecodeError, ValueError):
        raise ErreurRelais("format", "Réponse du relais illisible (pas du JSON).") from None


def _erreur_json(e):
    try:
        d = json.loads(e.read().decode("utf-8"))
        return str(d.get("erreur", "")) if isinstance(d, dict) else ""
    except Exception:
        return ""


# ---------------------------------------------------------------------------------------------- lectures
def lire_etat(relais: str, jeton: str, delai: float = DELAI_S):
    """(etat normalisé, durée de l'aller-retour en ms)."""
    try:
        brut, ms = _requete(relais, jeton, "/v2/etat", delai, quoi="/v2/etat")
    except ErreurRelais as e:
        if e.genre == "introuvable":   # même message qu'en J1 (404 = relais pas à jour)
            raise ErreurRelais("http", "Ce relais ne connaît pas encore /v2/etat (relais pas à jour ?).", 404) from None
        raise
    return normaliser(brut), ms


def envoyer_action(relais, jeton, cible, sens, delai=DELAI_S):
    """POST /v2/action -> {"ok", "id_action", "cible", "sens", "duree_max_s"} (202).
    403 -> genre refus, 409 -> occupe, 400 -> requete, 401 -> jeton."""
    if sens not in SENS:
        raise ErreurRelais("requete", f"Sens inconnu : {sens}")
    brut, _ = _requete(relais, jeton, "/v2/action", delai, corps={"cible": cible, "sens": sens},
                       quoi="/v2/action (actions)")
    brut = _d(brut)
    if not _s(brut.get("id_action")):
        raise ErreurRelais("format", "Réponse du relais sans numéro d'ordre (id_action).")
    return {"ok": bool(brut.get("ok", True)), "id_action": brut["id_action"], "cible": _s(brut.get("cible")) or cible,
            "sens": _s(brut.get("sens")) or sens, "duree_max_s": _n(brut.get("duree_max_s")) or 120}


NOTE_MAX = 8000      # bloc-notes (18/12/2026) : 8000 caractères au plus (au-delà, le relais répond 413)


def envoyer_note(relais, jeton, texte, delai=DELAI_S):
    """Bloc-notes : POST /v2/note {"texte"} -> {"ok", "horodatage", "taille"} (200). Le relais ajoute la note à la suite
    du fichier texte que Claude lit. Erreurs traduites : vide (400), jeton (401), trop_long (413),
    trop_de_notes (429), ecriture (500) ; hors_ligne / delai / introuvable comme les autres routes."""
    t = texte if isinstance(texte, str) else str(texte or "")
    if not t.strip():
        raise ErreurRelais("vide", "La note est vide.", 400)
    if len(t) > NOTE_MAX:
        raise ErreurRelais("trop_long", f"Note trop longue : {NOTE_MAX} caractères au plus ({len(t)} ici).", 413)
    try:
        brut, _ = _requete(relais, jeton, "/v2/note", delai, corps={"texte": t}, quoi="le bloc-notes (/v2/note)")
    except ErreurRelais as e:
        if e.code == 400:      # « Note vide » ou « Demande illisible (JSON UTF-8 attendu) »
            if "vide" in e.message.lower():
                raise ErreurRelais("vide", "Le relais refuse une note vide.", 400) from None
            raise ErreurRelais("requete", f"Le relais refuse la note : {e.message}", 400) from None
        if e.code == 413:
            raise ErreurRelais("trop_long", f"Note trop longue : {NOTE_MAX} caractères au plus.", 413) from None
        if e.code == 429:
            raise ErreurRelais("trop_de_notes", "Trop de notes envoyées d'un coup : attends une minute.", 429) from None
        if e.code == 500:
            raise ErreurRelais("ecriture", "Le serveur n'a pas pu écrire la note.", 500) from None
        raise
    b = _d(brut)
    if b.get("ok") is not True:
        raise ErreurRelais("format", "Réponse du relais inattendue (note peut-être pas écrite).")
    return {"ok": True, "horodatage": _s(b.get("horodatage")), "taille": _n(b.get("taille"))}


def lire_journal(relais, jeton, service, n=200, source=None, delai=DELAI_S):
    q = {"n": int(n)}
    if source:
        q["source"] = source
    chemin = f"/v2/journal/{urllib.parse.quote(service, safe='')}?{urllib.parse.urlencode(q)}"
    brut, _ = _requete(relais, jeton, chemin, delai, quoi=f"le journal « {service} »")
    b = _d(brut)
    return {"service": _s(b.get("service")) or service, "source": _s(b.get("source")),
            "fichier": _s(b.get("fichier")), "heure": _s(b.get("heure")),
            "lignes": [x if isinstance(x, str) else str(x) for x in _l(b.get("lignes"))],
            "masquees": _n(b.get("masquees")) or 0, "tronque": bool(b.get("tronque")),
            "lignes_coupees": _n(b.get("lignes_coupees")) or 0}   # B3 (A8) : lignes coupées à 500 caractères


def lire_batterie(relais, jeton, h=24, delai=DELAI_S):
    brut, _ = _requete(relais, jeton, f"/v2/batterie?h={int(h)}", delai, quoi="/v2/batterie")
    return normaliser_batterie(brut, h)


def lire_conso(relais, jeton, h=24, delai=DELAI_S):
    brut, _ = _requete(relais, jeton, f"/v2/conso?h={int(h)}", delai, quoi="/v2/conso")
    return normaliser_conso(brut, h)


# ---------------------------------------------------------------------------------------------- normalisation
def _d(x):
    return x if isinstance(x, dict) else {}


def _l(x):
    return x if isinstance(x, list) else []


def _s(x):
    return x if isinstance(x, str) else None


def _n(x):
    """Nombre (int / float, pas bool) ou None."""
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _b(x):
    return x if isinstance(x, bool) else None


def _mesure(x):
    x = _d(x)
    return {"code": _n(x.get("code")), "ms": _n(x.get("ms"))} if x else {"code": None, "ms": None}


def _occupe(x):
    x = _d(x)
    u, t = _n(x.get("utilise")), _n(x.get("total"))
    return {"utilise": u, "total": t}


def _action_en_cours(cible, a):
    a = _d(a)
    # écart E1 accepté au J2 : etape ∈ en_attente | pris (« attente » toléré) ; absent = inconnu
    etape = {"en_attente": "attente", "attente": "attente", "pris": "pris"}.get(a.get("etape"))
    return {"cible": cible, "sens": _s(a.get("sens")), "debut": _s(a.get("debut")),
            "id_action": _s(a.get("id_action")), "source": _s(a.get("source")), "etape": etape}


def _action_finie(a):
    a = _d(a)
    return {"id_action": _s(a.get("id_action")), "cible": _s(a.get("cible")), "sens": _s(a.get("sens")),
            "ok": _b(a.get("ok")), "message": _s(a.get("message")) or "", "debut": _s(a.get("debut")),
            "fin": _s(a.get("fin")), "duree_s": _n(a.get("duree_s"))}


def _presence(p):
    """v0.8 (J9 lot C) : tailscale.appareils[].presence, ou None (relais d'avant v0.8, champ abîmé)."""
    if not isinstance(p, dict):
        return None
    return {"suivi": _b(p.get("suivi")), "depuis": _s(p.get("depuis")), "approx": bool(p.get("approx")),
            "vu_en_ligne": _s(p.get("vu_en_ligne")), "passages_7j": _n(p.get("passages_7j")) or 0,
            "suivi_depuis": _s(p.get("suivi_depuis"))}


def normaliser(brut) -> dict:
    if not isinstance(brut, dict) or "version" not in brut:
        raise ErreurRelais("format", "Réponse du relais inattendue (pas un état v2).")
    resume = _d(brut.get("resume"))
    niveau = resume.get("niveau") if resume.get("niveau") in NIVEAUX else None
    sites = []
    for s in _l(brut.get("sites")):
        s = _d(s)
        if not _s(s.get("id")):
            continue
        p = s.get("pastille")
        pastille = None
        if isinstance(p, dict):
            pastille = {"etat": _s(p.get("etat")), "message": _s(p.get("message")) or "",
                        "depuis": _s(p.get("depuis")), "par": _s(p.get("par"))}       # E6 : "par": "gardien"
        sites.append({
            "id": s["id"], "nom": _s(s.get("nom")) or s["id"], "adresse": _s(s.get("adresse")),
            "local": _mesure(s.get("local")), "https": _mesure(s.get("https")), "pastille": pastille,
            "services": [x for x in _l(s.get("services")) if isinstance(x, str)],
            "pilotable": bool(s.get("pilotable")), "avertissement": _s(s.get("avertissement")) or "",
            "page_vide": _b(s.get("page_vide")),                                    # v2 (réserve 3 de J1)
            "pilotage": s.get("pilotage") if s.get("pilotage") in ("serveur", "acces") else None,
        })
    services = []
    for s in _l(brut.get("services")):
        s = _d(s)
        if not _s(s.get("nom")):
            continue
        services.append({
            "nom": s["nom"], "portee": s.get("portee") if s.get("portee") in ("utilisateur", "systeme") else None,
            "actif": _s(s.get("actif")), "demarrage": _s(s.get("demarrage")), "depuis": _s(s.get("depuis")),
            "memoire_mo": _n(s.get("memoire_mo")), "port": _n(s.get("port")),
            # contrat : jamais relançable pour terminal ni relais, quoi que dise la réponse
            "relancable": bool(s.get("relancable")) and s["nom"] not in JAMAIS,
        })
    ts = _d(brut.get("tailscale"))
    appareils = []
    for a in _l(ts.get("appareils")):
        a = _d(a)
        if not _s(a.get("nom")):
            continue
        appareils.append({
            "nom": a["nom"], "ip": _s(a.get("ip")), "os": _s(a.get("os")), "en_ligne": _b(a.get("en_ligne")),
            "role": _s(a.get("role")), "vu": _s(a.get("vu")),
            "publie": [x for x in _l(a.get("publie")) if isinstance(x, str)],
            "presence": _presence(a.get("presence")),                              # v0.8 (J9 lot C) ; None avant
        })
    ssh = _d(brut.get("ssh"))
    sy = _d(brut.get("systeme"))
    charge = [_n(x) for x in _l(sy.get("charge"))][:3]
    bat = sy.get("batterie")
    batterie = {"niveau": _n(bat.get("niveau")), "etat": _s(bat.get("etat"))} if isinstance(bat, dict) else None
    controles = []
    for c in _l(brut.get("controles")):
        c = _d(c)
        if not _s(c.get("id")):
            continue
        att = c.get("attendu")
        controles.append({"id": c["id"], "libelle": _s(c.get("libelle")) or c["id"],
                          "attendu": att if isinstance(att, (str, int)) and not isinstance(att, bool) else None,
                          "code": _n(c.get("code")), "ok": _b(c.get("ok"))})
    en_cours = {k: _action_en_cours(k, v) for k, v in _d(brut.get("actions_en_cours")).items()
                if isinstance(k, str) and isinstance(v, dict)}
    return {
        "version": brut.get("version"),
        "heure": _s(brut.get("heure")),
        "duree_mesure_ms": _n(brut.get("duree_mesure_ms")),
        "resume": {"niveau": niveau, "texte": _s(resume.get("texte")) or ""},
        "sites": sites,
        "services": services,
        "tailscale": {"appareils": appareils, "dns": _s(ts.get("dns")), "dns_ok": _b(ts.get("dns_ok")),
                      "serveur_principal": _s(ts.get("serveur_principal"))},
        "ssh": {"actif": _s(ssh.get("actif")), "port": _n(ssh.get("port")), "ecoute": _b(ssh.get("ecoute")),
                "sessions": _n(ssh.get("sessions"))},
        "systeme": {
            "nom": _s(sy.get("nom")), "demarre_depuis_s": _n(sy.get("demarre_depuis_s")),
            "charge": charge if len(charge) == 3 else [None, None, None], "coeurs": _n(sy.get("coeurs")),
            "fils": _n(sy.get("fils")),
            "ram_mo": _occupe(sy.get("ram_mo")), "swap_mo": _occupe(sy.get("swap_mo")),
            "disque_go": _occupe(sy.get("disque_go")), "temperature_c": _n(sy.get("temperature_c")),
            "conso_w": _n(sy.get("conso_w")), "batterie": batterie, "linger": _b(sy.get("linger")),
            "capot": _s(sy.get("capot")),
        },
        "sauvegardes": [{"site": _s(_d(x).get("site")) or "?", "taille_o": _n(_d(x).get("taille_o")),
                         "derniere": _s(_d(x).get("derniere"))} for x in _l(brut.get("sauvegardes"))],
        "controles": controles,
        "actions_en_cours": en_cours,
        "dernieres_actions": [_action_finie(a) for a in _l(brut.get("dernieres_actions")) if isinstance(a, dict)][:10],
    }


def _point_batterie(p):
    p = _d(p)
    return {"t": _s(p.get("t")), "pct": _n(p.get("pct")), "wh": _n(p.get("wh")), "w": _n(p.get("w")),
            "etat": _s(p.get("etat"))}


def normaliser_batterie(brut, h=24):
    b = _d(brut)
    m = b.get("maintenant")
    maintenant = None
    if isinstance(m, dict):
        maintenant = {"releve": _s(m.get("releve")), "pct": _n(m.get("pct")), "wh": _n(m.get("wh")),
                      "w": _n(m.get("w")), "etat": _s(m.get("etat"))}
    points = [x for x in (_point_batterie(p) for p in _l(b.get("points"))) if x["t"] and x["pct"] is not None]
    reperes = []
    for r in _l(b.get("reperes")):
        r = _d(r)
        if _s(r.get("t")) and _n(r.get("pct")) is not None:
            reperes.append({"lettre": _s(r.get("lettre")) or "", "t": r["t"], "pct": r["pct"],
                            "code": _s(r.get("code")) or "", "nom": _s(r.get("nom")) or "",
                            "texte": _s(r.get("texte")) or ""})
    phases = []
    for ph in _l(b.get("phases")):
        ph = _d(ph)
        if not (_s(ph.get("debut")) and _s(ph.get("fin"))):
            continue
        phases.append({"lettre": _s(ph.get("lettre")) or "", "debut": ph["debut"], "fin": ph["fin"],
                       "u0": _n(ph.get("u0")), "u1": _n(ph.get("u1")), "genre": _s(ph.get("genre")) or "",
                       "r": _n(ph.get("r")), "w": _n(ph.get("w"))})
    ex = _d(b.get("extremes"))

    def _ext(x):
        x = _d(x)
        return {"t": _s(x.get("t")), "pct": _n(x.get("pct"))} if x else None
    pv = b.get("prevision")
    prevision = None
    if isinstance(pv, dict) and _n(pv.get("r")) is not None:
        prevision = {"base": pv.get("base") if pv.get("base") in ("segment", "derniere_decharge") else "segment",
                     "r": _n(pv.get("r")), "w": _n(pv.get("w")), "u0": _n(pv.get("u0")), "t0": _s(pv.get("t0")),
                     "sur_s": _n(pv.get("sur_s")), "t_bas": _s(pv.get("t_bas")), "t_vide": _s(pv.get("t_vide")),
                     "t_plein": _s(pv.get("t_plein"))}
    return {"h": _n(b.get("h")) or h, "heure": _s(b.get("heure")), "seuil_bas": _n(b.get("seuil_bas")) or 3,
            "capacite_estimee_wh": _n(b.get("capacite_estimee_wh")), "maintenant": maintenant, "points": points,
            "trous": [{"debut": _s(_d(t).get("debut")), "fin": _s(_d(t).get("fin"))} for t in _l(b.get("trous"))
                      if _s(_d(t).get("debut")) and _s(_d(t).get("fin"))],
            "reperes": reperes, "phases": phases,
            "extremes": {"max": _ext(ex.get("max")), "min": _ext(ex.get("min"))}, "prevision": prevision}


def _stats(x):
    x = _d(x)
    return {"moyenne": _n(x.get("moyenne")), "min": _n(x.get("min")), "max": _n(x.get("max")), "n": _n(x.get("n")) or 0}


def normaliser_conso(brut, h=24):
    b = _d(brut)
    i = _d(b.get("instantane"))
    return {"h": _n(b.get("h")) or h,
            "instantane": {"w": _n(i.get("w")), "etat": _s(i.get("etat")), "mesure": bool(i.get("mesure"))},
            "points": [{"t": _s(_d(p).get("t")), "w": _n(_d(p).get("w")), "etat": _s(_d(p).get("etat"))}
                       for p in _l(b.get("points")) if _s(_d(p).get("t"))],
            "decharge": _stats(b.get("decharge")), "charge": _stats(b.get("charge")),
            "energie_sortie_wh": _n(b.get("energie_sortie_wh")), "sans_mesure": _n(b.get("sans_mesure")) or 0}


# ---------------------------------------------------------------------------------------------- lectures dérivées
def appareil_du_site(site, appareils):
    """Appareil Tailscale qui publie le site : premier mot de l'adresse (orbit.tail….ts.net -> « orbit »)."""
    adr = (site.get("adresse") or "").replace("https://", "").replace("http://", "")
    hote = adr.split("/")[0].split(".")[0].lower()
    if not hote:
        return None
    return next((a for a in appareils or [] if (a.get("nom") or "").lower() == hote), None)


def etat_pastille(p):
    """État d'une pastille tel que l'appli le lit (correcteur J2 B1) : un gardien en --pastilles v1 écrit « relance »
    au lieu de « gardien » et « modif » au lieu de « eteint », avec "par": "gardien" ; on rend alors le vrai sens.
    Sans "par" (pastille de Claude) : inchangé."""
    if not p:
        return None
    e = p.get("etat")
    if p.get("par") == "gardien":
        return {"relance": "gardien", "modif": "eteint"}.get(e, e)
    return e


def etat_site(site, appareils=None, hors_ligne=False, dernieres_actions=None) -> str:
    """Ce que montre la pastille d'un site dans l'appli (contrat v2, mots de Louis) :
      reseau  : icône Tailscale (appareil sans réseau : l'appli n'atteint plus le relais, l'appareil Tailscale du
                site est hors ligne, ou le site répond en local mais pas par HTTPS) ;
      gardien : violet, un gardien agit (ordre de Monitoring ou relance automatique d'une panne) ;
      eteint  : gris, éteint par Louis (pastille eteint, ou dernier ordre réussi = Off pour le cloud sans pastille) ;
      panne   : rouge, ne répond pas en local (ou >= 500) sans annonce ;
      travaux : orange, Claude travaille (pastille modif ou relance) ;
      vide    : la page d'accueil répond 200 mais vide (page_vide, Orbit) ;
      ok      : vert.
    Même niveau que monitoring_etat.resume() côté serveur pour les anciens cas (test croisé C6)."""
    if hors_ligne:
        return "reseau"
    p = etat_pastille(site.get("pastille"))
    if p == "gardien":
        return "gardien"
    code = site["local"]["code"]
    repond = code is not None and code < 500
    if p == "eteint":
        return "eteint"
    if site.get("pastille") is None and dernieres_actions:
        der = next((a for a in dernieres_actions if a.get("cible") == site.get("id") and a.get("ok")), None)
        h = site["https"]["code"]
        if der and der.get("sens") == "off" and (h is None or h >= 500):
            return "eteint"           # cloud (pilotage « accès ») : publication coupée par Louis
    if p in ("modif", "relance"):
        return "travaux"              # annoncé par Claude : jamais rouge
    if not repond:
        return "panne"
    if site.get("page_vide") is True:
        return "vide"
    h = site["https"]["code"]
    app = appareil_du_site(site, appareils) if appareils else None
    if h is None or h >= 500 or (app is not None and app.get("en_ligne") is False):
        return "reseau"
    return "ok"


# niveau (ok / attention / panne) de chaque état, aligné sur resume() du serveur
NIVEAU_ETAT_SITE = {"panne": "panne", "travaux": "attention", "reseau": "attention", "vide": "attention",
                    "gardien": "attention", "eteint": "attention", "ok": "ok",
                    "https": "attention"}   # « https » : ancien nom (J1) de « reseau »


def etat_service(svc) -> str:
    """ok | panne | arret | transition | inconnu."""
    a = svc.get("actif")
    if a == "active":
        return "ok"
    if a == "failed":
        return "panne"
    if a in ("inactive", "dead"):
        return "arret"
    if a in ("activating", "deactivating", "reloading"):
        return "transition"
    return "inconnu"


def sens_permis(cible, etat):
    """Sens permis sur une cible d'après l'état (Q3) : tuple vide si rien."""
    if cible in JAMAIS:
        return ()
    site = next((s for s in etat.get("sites", []) if s["id"] == cible), None)
    if site is not None:
        return SENS if site["pilotable"] else ()
    svc = next((s for s in etat.get("services", []) if s["nom"] == cible), None)
    if svc is not None and cible in SERVICES_RELANCER and svc["relancable"] and svc["portee"] != "systeme":
        return ("relancer",)
    return ()


def sens_permis_service(nom, etat):
    """Sens permis sur une ligne de la page Services (« Relancer » seul, Q3) : jamais les services d'un site comme
    « devis » ou « orbit », qui se pilotent par leur site."""
    svc = next((s for s in etat.get("services", []) if s["nom"] == nom), None)
    if svc is not None and nom in SERVICES_RELANCER and svc["relancable"] and svc["portee"] != "systeme":
        return ("relancer",)
    return ()


def lire_incidents(relais, jeton, jours=7, delai=DELAI_S):
    """J7 : GET /v2/incidents?jours= -> {"jours", "heure", "sites": [{id, nom, surveille_depuis, disponibilite,
    minutes_hors_ligne, nb, incidents: [{debut, fin, duree_min, action, cause}]}]} (champs absents tolérés)."""
    brut, _ = _requete(relais, jeton, f"/v2/incidents?jours={int(jours)}", delai, quoi="/v2/incidents")
    b = _d(brut)
    sites = []
    for s in _l(b.get("sites")):
        s = _d(s)
        sites.append({"id": _s(s.get("id")), "nom": _s(s.get("nom")) or _s(s.get("id")),
                      "surveille_depuis": _s(s.get("surveille_depuis")), "disponibilite": _n(s.get("disponibilite")),
                      "minutes_hors_ligne": _n(s.get("minutes_hors_ligne")) or 0, "nb": _n(s.get("nb")) or 0,
                      "incidents": [{"debut": _s(_d(i).get("debut")), "fin": _s(_d(i).get("fin")),
                                     "duree_min": _n(_d(i).get("duree_min")), "action": _s(_d(i).get("action")),
                                     "cause": _s(_d(i).get("cause"))} for i in _l(s.get("incidents"))]})
    return {"jours": _n(b.get("jours")) or jours, "heure": _s(b.get("heure")), "sites": sites}


# ---------------------------------------------------------------------------------------------- v0.7 (lot 1, 03/12/2026)
QUI = ("louis", "claude", "gardien", "programme", "relais")   # programme : v0.9 (J10 lot E), tâches programmées ; relais : J10 lot F
RESULTATS = ("ok", "echec", "en_cours", "info")
ETATS_SAUVEGARDE = ("ok", "vieille", "absente", "erreur", "desactivee", "inconnue")


def lire_historique(relais, jeton, jours=7, delai=DELAI_S):
    """GET /v2/historique?jours= -> {"jours", "heure", "nb", "compte": {louis, claude, gardien}, "evenements": [{quand,
    qui, site, cible, quoi, resultat, detail, duree_s, source}]} (champs absents ou abîmés tolérés)."""
    brut, _ = _requete(relais, jeton, f"/v2/historique?jours={int(jours)}", delai, quoi="/v2/historique")
    b = _d(brut)
    ev = []
    for e in _l(b.get("evenements")):
        e = _d(e)
        if not _s(e.get("quand")):
            continue
        qui = e.get("qui") if e.get("qui") in QUI else "gardien"
        ev.append({"quand": e["quand"], "qui": qui, "site": _s(e.get("site")), "cible": _s(e.get("cible")),
                   "quoi": _s(e.get("quoi")) or "Action", "detail": _s(e.get("detail")) or "",
                   "resultat": e.get("resultat") if e.get("resultat") in RESULTATS else "info",
                   "duree_s": _n(e.get("duree_s")), "source": _s(e.get("source"))})
    ev.sort(key=lambda e: e["quand"], reverse=True)      # du plus récent au plus ancien, quoi que rende le relais
    compte ={q: sum(1 for e in ev if e["qui"] == q) for q in QUI}
    return {"jours": _n(b.get("jours")) or jours, "heure": _s(b.get("heure")), "nb": _n(b.get("nb")) or len(ev),
            "compte": compte, "evenements": ev}


def lire_sauvegardes(relais, jeton, delai=DELAI_S):
    """GET /v2/sauvegardes -> {"heure", "resume": {niveau, texte}, "elements": [{id, nom, dossier, derniere, age_h,
    controle, taille_o, nb, max_h, etat, detail}], "disque_externe": {present, detail}}."""
    brut, _ = _requete(relais, jeton, "/v2/sauvegardes", delai, quoi="/v2/sauvegardes")
    b = _d(brut)
    el = []
    for e in _l(b.get("elements")):
        e = _d(e)
        if not _s(e.get("id")):
            continue
        el.append({"id": e["id"], "nom": _s(e.get("nom")) or e["id"], "dossier": _s(e.get("dossier")),
                   "derniere": _s(e.get("derniere")), "age_h": _n(e.get("age_h")), "controle": _s(e.get("controle")),
                   "taille_o": _n(e.get("taille_o")), "nb": _n(e.get("nb")) or 0, "max_h": _n(e.get("max_h")),
                   "etat": e.get("etat") if e.get("etat") in ETATS_SAUVEGARDE else "inconnue",
                   "detail": _s(e.get("detail")) or ""})
    r = _d(b.get("resume"))
    de = _d(b.get("disque_externe"))
    return {"heure": _s(b.get("heure")), "elements": el,
            "resume": {"niveau": r.get("niveau") if r.get("niveau") in ("ok", "attention") else "ok",
                       "texte": _s(r.get("texte")) or ""},
            "disque_externe": {"present": _b(de.get("present")), "detail": _s(de.get("detail")) or ""}}


def _telecharger(relais, jeton, chemin, delai):
    """(octets reçus, secondes) d'une réponse binaire (test de vitesse) ; erreurs comme _requete."""
    entetes = signature_appareil()
    entetes["Authorization"] = f"Bearer {jeton.strip()}"
    req = urllib.request.Request(_url(relais, chemin), headers=entetes)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=delai) as rep:
            n = 0
            while True:
                bloc = rep.read(256 * 1024)
                if not bloc:
                    break
                n += len(bloc)
    except urllib.error.HTTPError as e:
        texte = _erreur_json(e)
        if e.code == 401:
            raise ErreurRelais("jeton", "Le relais refuse le jeton.", 401) from None
        if e.code == 404:
            raise ErreurRelais("introuvable", "Ce relais ne connaît pas le test de vitesse (relais pas à jour ?).",
                               404) from None
        if e.code == 409:
            raise ErreurRelais("occupe", texte or "Un test de vitesse est déjà en cours.", 409) from None
        raise ErreurRelais("http", f"Le relais répond {e.code}" + (f" : {texte}" if texte else "."), e.code) from None
    except (socket.timeout, TimeoutError):
        raise ErreurRelais("delai", f"Le relais ne répond pas (plus de {_secondes(delai)} s).") from None
    except urllib.error.URLError:
        raise ErreurRelais("hors_ligne", "Relais injoignable (serveur éteint, Tailscale coupé ?).") from None
    except (OSError, ValueError) as e:
        raise ErreurRelais("hors_ligne", f"Relais injoignable ({type(e).__name__}).") from None
    return n, time.perf_counter() - t0


def mesurer_vitesse(relais, jeton, essais=5, ko_essai=256, ko_max=4096, delai=20, pause=0.15):
    """Test de vitesse PC -> serveur (à lancer dans un fil) :
    - aller-retour : `essais` × GET /v2/vitesse?ko=0 -> min / moyenne / max en ms ;
    - débit : un premier téléchargement de `ko_essai` Ko, puis (s'il a pris moins d'1 s) un de `ko_max` Ko ; débit du
      plus gros en Mbit/s.
    -> {"heure", "ping_ms": {"min", "moy", "max"}, "pings": [...], "debit_mbit_s", "ko", "duree_s"}."""
    pings = []
    for i in range(max(1, essais)):
        _, ms = _requete(relais, jeton, "/v2/vitesse?ko=0", DELAI_S, quoi="le test de vitesse")
        pings.append(ms)
        if pause and i < essais - 1:
            time.sleep(pause)
    n, s = _telecharger(relais, jeton, f"/v2/vitesse?ko={int(ko_essai)}", delai)
    if s < 1.0 and ko_max > ko_essai:
        n, s = _telecharger(relais, jeton, f"/v2/vitesse?ko={int(ko_max)}", delai)
    debit = (n * 8 / 1e6) / s if s > 0 else None
    return {"heure": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "ping_ms": {"min": round(min(pings), 1), "moy": round(sum(pings) / len(pings), 1),
                        "max": round(max(pings), 1)},
            "pings": [round(p, 1) for p in pings], "debit_mbit_s": round(debit, 1) if debit is not None else None,
            "ko": n // 1024, "duree_s": round(s, 3)}
