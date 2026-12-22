"""Faux relais, bloc-notes (18/12/2026) : POST /v2/note {"texte"} -> note ajoutée à la suite d'un fichier d'ESSAI.

Codes et messages du vrai relais (travailleur serveur, 18/12) : 200 {"ok": true, "horodatage" (heure locale sans
fuseau), "taille"} ; 400 « Note vide » / « Demande illisible (JSON UTF-8 attendu) » ; 401 (faux_relais) ;
413 « Note trop longue (8000 caractères au plus) » / « Demande trop longue (64 Ko au plus) » ; 429 (trop de notes : plus de LIMITE notes en FENETRE_S s, ou mode « trop ») ;
500 {"erreur": "Écriture impossible"} (mode « ecriture », ou fichier impossible à écrire).
Fichier d'essai : MONITORING_NOTES_ESSAI, sinon <dossier temporaire>/monitoring_notes_essai.txt (jamais le vrai).
« taille » = taille du fichier en octets après l'ajout (supposé : le contrat ne la précise pas).
Route d'essai sans jeton : POST /_note/normal | ecriture | trop | reinitialiser.
"""
import json
import os
import tempfile
import threading
import time
from datetime import datetime

NOTE_MAX = 8000
CORPS_MAX = 64 * 1024
LIMITE, FENETRE_S = 30, 60          # comme le vrai relais : 30 notes par minute au plus
MODES = ("normal", "ecriture", "trop")
FICHIER = os.environ.get("MONITORING_NOTES_ESSAI") or os.path.join(tempfile.gettempdir(), "monitoring_notes_essai.txt")
_verrou = threading.Lock()
_etat = {"mode": "normal", "envois": [], "notes": []}


def changer(nom):
    if nom == "reinitialiser":
        with _verrou:
            _etat.update(mode="normal", envois=[], notes=[])
        return True
    if nom in MODES:
        _etat["mode"] = nom
        return True
    return False


def notes():
    """Notes reçues depuis le démarrage (tests)."""
    return list(_etat["notes"])


def post(brut, longueur, appareil=None):
    """(code, objet JSON) pour POST /v2/note."""
    if longueur > CORPS_MAX:
        return 413, {"erreur": "Demande trop longue (64 Ko au plus)"}
    try:
        corps = json.loads(brut.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return 400, {"erreur": "Demande illisible (JSON UTF-8 attendu)"}
    texte = corps.get("texte") if isinstance(corps, dict) else None
    if not isinstance(texte, str) or not texte.strip():
        return 400, {"erreur": "Note vide"}
    if len(texte) > NOTE_MAX:
        return 413, {"erreur": "Note trop longue (8000 caractères au plus)"}
    with _verrou:
        now = time.monotonic()
        _etat["envois"] = [t for t in _etat["envois"] if now - t < FENETRE_S]
        if _etat["mode"] == "trop" or len(_etat["envois"]) >= LIMITE:
            return 429, {"erreur": "Trop de notes : 30 par minute au plus, réessaie dans un instant"}
        if _etat["mode"] == "ecriture":
            return 500, {"erreur": "Écriture impossible"}
        horodatage = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        try:
            with open(FICHIER, "a", encoding="utf-8") as f:
                f.write(f"--- {horodatage} · {appareil or 'inconnu'}\n{texte.rstrip()}\n\n")
            taille = os.path.getsize(FICHIER)
        except OSError:
            return 500, {"erreur": "Écriture impossible"}
        _etat["envois"].append(now)
        _etat["notes"].append({"horodatage": horodatage, "texte": texte, "appareil": appareil})
        return 200, {"ok": True, "horodatage": horodatage, "taille": taille}
