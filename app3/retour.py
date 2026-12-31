"""Retour à la 2.0 (J7, 31/12/2026) : où est la version gardée sur ce PC. Bibliothèque standard seulement, sans Qt :
importé par la 3.0 (Réglages › Retour à la 2.0) ET par MiseAJour.exe (`--revenir 2`), une seule recherche pour les deux.

Chaque installation par MiseAJour.exe DÉPLACE l'appli remplacée dans %LOCALAPPDATA%\\Monitoring\\anciennes\\
Monitoring_AAAAMMJJ_HHMMSS (jamais supprimée). La 2.0 remplacée par la 3.0 y est donc entière, avec son version.txt.
Retenue : le dossier complet (Monitoring.exe ET version.txt, ce dernier écrit en dernier par toute copie) de numéro
majeur demandé, le plus haut numéro d'abord, puis le plus récent. Les copies partielles (Monitoring_echec_…,
Monitoring_interrompu_…) et les liens sont écartés. Python 3.9.
"""
import os
import re
import time

NOM_EXE = "Monitoring.exe"
FICHIER_SECOURS = "Revenir a la 2.0.cmd"         # posé à côté de Monitoring.exe par construire_exe.py
NOM_DOSSIER = re.compile(r"Monitoring_(\d{8})_(\d{6})(?:_\d+)?")


def anciennes_par_defaut():
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Monitoring", "anciennes")


def installee_par_defaut():
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", "Monitoring")


def numeros(v):
    """« 2.0 » -> (2, 0) ; « 0.9.7 (J10) » -> (0, 9, 7) ; illisible -> ()."""
    m = re.match(r"\s*(\d+(?:\.\d+)*)", v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def lire_version(dossier):
    try:
        with open(os.path.join(dossier, "version.txt"), encoding="utf-8") as f:
            return f.read().strip()[:40] or None
    except (OSError, ValueError):
        return None


def _date(nom, chemin):
    """Heure de rangement : celle du nom du dossier (Monitoring_20261231_101500), sinon celle du dossier."""
    m = NOM_DOSSIER.fullmatch(nom)
    if m:
        try:
            return time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S"))
        except (ValueError, OverflowError):
            pass
    try:
        return os.path.getmtime(chemin)
    except OSError:
        return 0.0


def trouver(anciennes=None, majeur=2):
    """{"chemin", "version", "quand"} de la version gardée de numéro majeur `majeur`, ou None."""
    anciennes = anciennes or anciennes_par_defaut()
    try:
        noms = os.listdir(anciennes)
    except OSError:
        return None
    vus = []
    for n in noms:
        if not NOM_DOSSIER.fullmatch(n):
            continue                                # Monitoring_echec_…, Monitoring_interrompu_…, autres
        p = os.path.join(anciennes, n)
        if os.path.islink(p) or not os.path.isdir(p) or not os.path.isfile(os.path.join(p, NOM_EXE)):
            continue
        v = lire_version(p)
        nums = numeros(v)
        if not nums or nums[0] != majeur:
            continue
        vus.append((nums, _date(n, p), n, p, v))
    if not vus:
        return None
    nums, quand, _n, p, v = max(vus)
    return {"chemin": p, "version": v, "quand": quand}


def deja_en(majeur, installee=None):
    """Vrai si l'appli installée est déjà de ce numéro majeur (retour inutile)."""
    nums = numeros(lire_version(installee or installee_par_defaut()))
    return bool(nums) and nums[0] == majeur
