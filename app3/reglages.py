"""Réglages de l'appli 3.0 : le MÊME config.json que la 2.0 (%APPDATA%\\Monitoring\\config.json sous Windows).

Repris de la 2.0 : « relais » (adresse) et « jeton » (contrat : le jeton du relais vit dans ce fichier). Si « jeton »
est vide, il est cherché dans le coffre de la 2.0 (keyring, service « Monitoring-coffre », entrée « Jeton du relais »).
Propre à la 3.0 : « v3_theme » (pale | vif). La 2.0 garde les clés texte inconnues : les deux versions cohabitent.
Écriture : relire le fichier, ne changer que les clés voulues, tmp + os.replace (ce que la 2.0 a écrit reste).
Le jeton n'est jamais rendu par une fonction d'affichage : `resume_connexion()` dit seulement s'il est enregistré.
Hors Windows (essais) : MONITORING_DOSSIER si défini, sinon ~/.config/Monitoring.
"""
import json
import os
from pathlib import Path

RELAIS_DEFAUT = "http://100.64.0.10:8095"
THEMES = ("pale", "vif")
THEME_DEFAUT = "pale"
SERVICE_COFFRE = "Monitoring-coffre"
LIBELLE_JETON_COFFRE = "Jeton du relais"


def dossier() -> Path:
    if os.environ.get("MONITORING_DOSSIER"):
        return Path(os.environ["MONITORING_DOSSIER"])
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "Monitoring"
    return Path.home() / ".config" / "Monitoring"


def chemin() -> Path:
    return dossier() / "config.json"


def _brut() -> dict:
    try:
        d = json.loads(chemin().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def brut() -> dict:
    """config.json tel quel (clés de la 2.0 comprises) ; jamais affiché (il contient le jeton)."""
    return _brut()


def lire() -> dict:
    """{"relais", "jeton", "theme"} ; un fichier absent ou illisible donne les valeurs par défaut."""
    b = _brut()
    relais = b.get("relais") if isinstance(b.get("relais"), str) and b.get("relais").strip() else RELAIS_DEFAUT
    jeton = b.get("jeton").strip() if isinstance(b.get("jeton"), str) else ""
    if not jeton:
        jeton = _jeton_du_coffre(b)
    theme = b.get("v3_theme") if b.get("v3_theme") in THEMES else THEME_DEFAUT
    return {"relais": relais.strip(), "jeton": jeton, "theme": theme}


def _jeton_du_coffre(b, kr=None) -> str:
    """Valeur de l'entrée « Jeton du relais » du coffre de la 2.0 (keyring), ou ""."""
    if kr is None:
        try:
            import keyring as kr   # noqa: PLC0415  Windows : Gestionnaire d'identification
        except Exception:  # noqa: BLE001
            return ""
    try:
        liste = b.get("coffre_libelles")
        liste = json.loads(liste) if isinstance(liste, str) else liste
        for e in liste if isinstance(liste, list) else []:
            if isinstance(e, dict) and e.get("libelle") == LIBELLE_JETON_COFFRE and isinstance(e.get("id"), str):
                v = kr.get_password(SERVICE_COFFRE, e["id"])
                return v.strip() if isinstance(v, str) else ""
    except Exception:  # noqa: BLE001  coffre indisponible : pas de jeton, jamais de plantage
        return ""
    return ""


def ecrire(**cles) -> None:
    """Change seulement les clés données (relais, jeton, v3_theme) ; le reste du fichier (2.0) est gardé."""
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    b = _brut()
    b.update(cles)
    tmp = d / "config.json.v3.tmp"
    tmp.write_text(json.dumps(b, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, chemin())


def resume_connexion(conf) -> str:
    """Texte affichable : adresse + « jeton enregistré » (jamais le jeton)."""
    return f"{conf.get('relais') or '—'} · " + ("jeton enregistré" if conf.get("jeton") else "aucun jeton")
