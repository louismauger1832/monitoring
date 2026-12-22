"""Sortie fiable de l'appli (J10 lot I, 05/12/2026).

Retour de Louis : « le bouton mettre à jour ne marche pas car il ne ferme pas le monitoring.exe en arrière-plan ».
Causes trouvées (QApplication.quit() seul ne suffit pas) :
  - paramiko enregistre un `atexit` (_join_lingering_threads) qui attend la fin de chaque Transport ssh encore ouvert
    (terminal de la page Admin) : il peut attendre sans fin (paramiko issue 520) pendant la fin de Python ;
  - Qt 6 : quit() demande la fermeture de toutes les fenêtres et ABANDONNE la sortie si l'une la refuse ;
  - setQuitOnLastWindowClosed(False) (icône près de l'horloge) : fermer la fenêtre ne quitte jamais ;
  - fils en cours (lectures réseau du relais, cloud, ssh : tous « daemon ») et minuteurs encore actifs : rien ne
    doit pouvoir retenir le processus, même un fil non daemon ajouté un jour par erreur.
Donc : arrêt propre (minuteurs arrêtés, ssh déconnecté, icône cachée, quit()), puis sortie forcée garantie
(os._exit après flush) dès la fin de la boucle Qt, ou au plus tard après DELAI_S si la boucle ne rend pas la main.
La sortie forcée n'est « armée » que par main() (l'appli réelle) : les tests qui appellent quitter() ne tuent pas
pytest.
"""
import logging
import os
import sys
import threading

DELAI_S = 2.0
_arme = {"actif": False, "minuteur": None}


def armer(actif=True):
    """Appelé par fenetre.main() : quitter() finira par os._exit (jamais dans les tests unitaires)."""
    _arme["actif"] = bool(actif)


def est_arme():
    return _arme["actif"]


def vider_sorties():
    """Flush de stdout / stderr (None dans un .exe --windowed) et des journaux logging."""
    for flux in (sys.stdout, sys.stderr):
        try:
            if flux is not None:
                flux.flush()
        except Exception:   # noqa: BLE001
            pass
    try:
        logging.shutdown()
    except Exception:   # noqa: BLE001
        pass


def forcer(code=0):
    """Fin immédiate du processus : ni atexit (paramiko), ni attente des fils, ni destructeurs Qt."""
    vider_sorties()
    os._exit(code)


def _filet(delai):
    """Fil daemon : si la boucle Qt n'a pas rendu la main après `delai` s, le processus est arrêté quand même."""
    if _arme["minuteur"] is not None:
        return
    t = threading.Timer(delai, forcer, args=(0,))
    t.daemon = True
    t.name = "sortie-forcee"
    _arme["minuteur"] = t
    t.start()


def arret_propre(fenetre=None):
    """Arrête ce qui tourne : minuteurs Qt, sessions ssh, icône de la zone de notification. Ne lève jamais."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    try:
        from . import terminal_ssh
        sessions = list(terminal_ssh.SESSIONS)
    except Exception:   # noqa: BLE001
        sessions = []
    for s in sessions:
        try:
            if s.connecte or s.occupe or s.transport is not None:
                s.deconnecter()
        except Exception:   # noqa: BLE001
            pass
    app = QApplication.instance()
    racines = [fenetre] if fenetre is not None else []
    if app is not None:
        racines += [w for w in app.topLevelWidgets() if w is not fenetre]
    for r in racines:
        try:
            for t in r.findChildren(QTimer):
                t.stop()
        except Exception:   # noqa: BLE001
            pass
    zn = getattr(fenetre, "zone_notif", None)
    if zn is not None and getattr(zn, "tray", None) is not None:
        try:
            zn.tray.hide()
        except Exception:   # noqa: BLE001
            pass


def quitter(fenetre=None, delai=DELAI_S):
    """« Quitter » du menu de l'icône et bouton « Mettre à jour » : arrêt propre puis sortie garantie."""
    from PySide6.QtWidgets import QApplication
    if _arme["actif"]:
        _filet(delai)                      # armé AVANT l'arrêt propre : même s'il bloque, on sort
    arret_propre(fenetre)
    app = QApplication.instance()
    if app is not None:
        app.quit()


def fin_de_boucle(code=0):
    """Après app.exec() dans main() : sortie sans la fin normale de Python (atexit paramiko, fils non daemon)."""
    if _arme["actif"]:
        forcer(code)
    sys.exit(code)
