"""Réglages de l'appli : %APPDATA%\\Monitoring\\config.json sous Windows (contrat, section « Côté appli »).

{"relais": "http://100.64.0.10:8095", "jeton": "...", "cloud": "https://cloud.tailnet-exemple.ts.net",
 "utilisateur_cloud": "louis", "theme": "sombre"}
Le jeton du relais vit dans ce fichier (contrat) ; le mot de passe du cloud ira dans keyring au J3, jamais ici.
Hors Windows (essais) : MONITORING_DOSSIER si défini, sinon ~/.config/Monitoring.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

EXEMPLE = "100.64.0.10"            # adresse mise à la place de la vraie dans les versions publiées sur GitHub
CLES_EXEMPLE = ("cloud", "tableau_agents")        # seules clés jamais reprises d'un exemple (relais, brouillon… : intacts)

DEFAUTS = {
    "relais": "http://100.64.0.10:8095",
    "jeton": "",
    "cloud": "https://cloud.tailnet-exemple.ts.net",
    "utilisateur_cloud": "louis",
    "theme": "sombre",
    # J8 lot 3 : page Paramètres (réglages déjà accessibles : cochés ; fonctions en option : décochées)
    "palette": "nuit",                  # theme.PALETTES ; le bouton soleil / lune règle "theme" (sombre / clair)
    "fond_anime": True, "fond_souris": True,   # v0.9 (J10 lot G) : taches du fond qui dérivent / suivent le curseur
    "fond_intensite": "normal",         # v0.9.1 (J10 lot H) : ampleur de la dérive : doux / normal / vif
    "forme_3d": True,                   # J10 lot L : dodécaèdre « cristal » qui tourne dans le fond (widgets.Fond)
    "lueur_souris": True,               # lot N : lueur qui suit le curseur (widgets.Fond, Paramètres › Graphismes)
    "garder_ouvert": True,              # la croix range Monitoring près de l'horloge
    "alertes": True,                    # alertes Windows (interrupteur général)
    "alerte_disque": True, "alerte_temperature": True, "alerte_ram": True, "alerte_sauvegarde": True,   # lues par le lot 1
    "alerte_ssh": True, "alerte_majsys": True, "alerte_disque_sante": True,   # v0.8 (J9 lot A) : page Système
    "alerte_certificat": True,          # v0.9 (J10 lot D) : certificat HTTPS d'un site (page Sites)
    "alerte_supervision": True,         # v0.9 (J10 lot F) : relance automatique d'un gardien par le relais
    "maj_auto": True,                   # vérification automatique des nouvelles versions
    "resume_matin": False, "raccourci": False, "compact": False,
    "compact_pos": "",                  # « x,y » de la fenêtre compacte
    "resume_dernier": "",               # date (AAAA-MM-JJ) du dernier résumé du matin montré
    "rapport_semaine": True, "rapport_dernier": "",   # v0.8 (J9 lot C) : rapport du lundi ; semaine ISO faite (2026-S49)
    "brouillon_note": "",               # bloc-notes (18/12/2026) : note pas encore envoyée, gardée à la fermeture
    "tableau_agents": "http://100.64.0.10:8489/",   # tableau de bord des agents (J8 lot 2 ; depuis J10 lot K : onglet Monitoring seulement)
}


def dossier() -> Path:
    if os.environ.get("MONITORING_DOSSIER"):
        return Path(os.environ["MONITORING_DOSSIER"])
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "Monitoring"
    return Path.home() / ".config" / "Monitoring"


def chemin() -> Path:
    return dossier() / "config.json"


def est_exemple(v) -> bool:
    """Adresse d'exemple (code publié sur GitHub) : jamais écrite dans config.json, jamais reprise."""
    try:
        h = urlsplit(v.strip()).hostname or "" if isinstance(v, str) else ""
    except ValueError:
        return False
    return h == EXEMPLE or "tailnet-exemple" in h.split(".")


def lire() -> dict:
    """Réglages complétés par les valeurs par défaut ; un fichier illisible ne fait jamais planter l'appli."""
    conf = dict(DEFAUTS)
    try:
        brut = json.loads(chemin().read_text(encoding="utf-8"))
        if isinstance(brut, dict):
            # J8 : les cases (booléens) sont gardées aussi ; une valeur du mauvais type garde le défaut
            conf.update({k: v for k, v in brut.items()
                         if not (k in CLES_EXEMPLE and est_exemple(v)) and (isinstance(v, bool) if isinstance(DEFAUTS.get(k), bool)
                             else isinstance(v, str) or (k not in DEFAUTS and isinstance(v, bool)))})
    except (OSError, ValueError):
        pass
    if conf.get("theme") not in ("sombre", "clair"):
        conf["theme"] = "sombre"
    if conf.get("fond_intensite") not in ("doux", "normal", "vif"):
        conf["fond_intensite"] = "normal"
    return conf


def ecrire(conf: dict) -> None:
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "config.json.tmp"
    conf = {k: v for k, v in conf.items() if not (k in CLES_EXEMPLE and est_exemple(v))}
    tmp.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, chemin())


def ancrer(conf: dict) -> None:
    """1.6 : écrit une fois dans config.json les adresses qui n'y sont pas encore, pour qu'une version publiée sur
    GitHub (adresses d'exemple dans le code) garde celles de ce PC."""
    try:
        brut = json.loads(chemin().read_text(encoding="utf-8"))
        if isinstance(brut, dict) and est_configure(brut) and \
                any(not brut.get(k) and not est_exemple(conf.get(k)) for k in CLES_EXEMPLE):
            ecrire(conf)
    except (OSError, ValueError):
        pass


def est_configure(conf: dict) -> bool:
    return bool(conf.get("relais", "").strip()) and bool(conf.get("jeton", "").strip())


# ---------------------------------------------------------------------------- J5 : reprendre le jeton de tension_servs
PARTAGE_RELAIS = r"\\100.64.0.10\Projet\tension_servs\distant\relais.json"


def emplacements_relais_json():
    """Où chercher le relais.json posé à côté de tension_servs.exe (le jeton ne passe jamais par Claude)."""
    maison = Path.home()
    bases = [maison / "Desktop", maison / "Bureau", maison / "Downloads", maison / "Documents", maison]
    od = os.environ.get("OneDrive")
    if od:
        bases += [Path(od) / "Desktop", Path(od) / "Bureau", Path(od) / "Documents"]
    sous = ["", "tension_servs", "distant", "tension_servs/distant"]
    liste = [b / s / "relais.json" for b in bases for s in sous]
    if os.name == "nt":
        from .adresses import relais_json              # 1.6 : serveur réglé sur ce PC
        liste.insert(0, Path(PARTAGE_RELAIS))
        liste.insert(0, Path(relais_json()))     # le partage du serveur d'abord : son adresse est à jour
    return liste


def lire_relais_json(chemin):
    """{"adresse", "jeton"} d'un relais.json, ou None s'il est illisible / incomplet."""
    try:
        d = json.loads(Path(chemin).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    adresse = str(d.get("adresse") or d.get("relais") or "").strip()
    jeton = str(d.get("jeton") or "").strip()
    return {"adresse": adresse, "jeton": jeton} if jeton else None


def chercher_relais_json(emplacements=None):
    """Premier relais.json lisible : (chemin, {"adresse", "jeton"}) ou (None, None)."""
    for c in emplacements if emplacements is not None else emplacements_relais_json():
        try:
            if Path(c).is_file():
                d = lire_relais_json(c)
                if d:
                    return str(c), d
        except OSError:
            continue
    return None, None
