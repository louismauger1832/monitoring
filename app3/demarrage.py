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


CLE_CHOIX = "v3_demarrage_herite_retire"   # config.json : le retrait ci-dessous est fait (une seule fois par PC)


def retirer_herite(reg, conf_brute, ecrire):
    """Choix de Louis (tableau, 26/12/2026 : « garder le démarrage automatique avec Windows ? » → NON) : au PREMIER
    lancement d'une 3.x sur ce PC, la clé Run posée par la 2.0 est retirée ; ensuite plus jamais (la case de Réglages
    › Apparence la remet si Louis le veut, et ce choix-là est respecté).
    `conf_brute` : config.json tel quel ; `ecrire(**cles)` : reglages.ecrire. Rend l'état après coup (True / False /
    None si indisponible). Registre indisponible (essais, .pyw) : rien n'est marqué, le retrait se fera dans le .exe."""
    if conf_brute.get(CLE_CHOIX) is True or reg is None:
        return actif(reg)
    etat = regler(reg, False)
    if etat is False:
        try:
            ecrire(**{CLE_CHOIX: True})
        except OSError:                  # config.json non écrivable : l'appli démarre quand même, marque au prochain coup
            pass
    return etat

