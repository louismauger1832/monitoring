"""Démarrage avec Windows (J7, 31/12/2026) : la MÊME valeur de registre que la 2.0 (app/zone_notif.py) :
HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run, nom « Monitoring », valeur `"…\\Monitoring.exe" --cache`.

La 2.0 l'a peut-être déjà posée (case « Démarrer avec Windows » de ses Paramètres) : la 3.0 la lit telle quelle (même
exe installé, même argument ; `--cache` = fenêtre réduite en 3.0) et peut la couper ou la remettre.
Une seule source de vérité : le registre (relu après chaque écriture, jamais une copie en mémoire).
Hors de l'appli installée (Linux, essais, `python -m app3`) : indisponible, sauf registre factice passé en argument
(tests). Python 3.9, bibliothèque standard.
"""
import os
import sys

CLE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOM_RUN = "Monitoring"


class RegistreWindows:
    """Accès réel (winreg, HKEY_CURRENT_USER) ; même interface que le faux registre des tests."""

    def lire(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_RUN) as k:
                return winreg.QueryValueEx(k, NOM_RUN)[0]
        except FileNotFoundError:
            return None

    def ecrire(self, valeur):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_RUN, 0, winreg.KEY_SET_VALUE) as k:
            if valeur is None:
                try:
                    winreg.DeleteValue(k, NOM_RUN)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(k, NOM_RUN, 0, winreg.REG_SZ, valeur)


def registre_par_defaut():
    """Le vrai registre, seulement dans le .exe installé sous Windows ; None sinon."""
    if os.name == "nt" and getattr(sys, "frozen", False):
        return RegistreWindows()
    return None


def commande(exe=None):
    """Valeur écrite : la même forme que la 2.0 (`"chemin\\Monitoring.exe" --cache`)."""
    return f'"{exe or sys.executable}" --cache'


def actif(reg):
    """True / False ; None si illisible ou indisponible."""
    if reg is None:
        return None
    try:
        return bool(reg.lire())
    except OSError:
        return None


def regler(reg, oui, exe=None):
    """Écrit puis RELIT : rend l'état réel (True / False), ou None si le registre refuse."""
    if reg is None:
        return None
    try:
        reg.ecrire(commande(exe) if oui else None)
    except OSError:
        return None
    return actif(reg)
