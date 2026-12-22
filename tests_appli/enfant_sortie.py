"""Programme ENFANT du test test_sortie.py (J10 lot I) : la vraie appli (fenetre.main) dans un sous-processus.

    venv/bin/python tests_appli/enfant_sortie.py MODE PORT_RELAIS PORT_SSH DOSSIER_CONF
MODE : quitter (menu « Quitter » de l'icône) | maj (bouton « Mettre à jour », installeur factice) | refus (une fenêtre
refuse la fermeture : Qt 6 abandonne quit()) | bloque (la boucle Qt reste bloquée après quitter()) | croix (croix
de la fenêtre, option « Rester près de l'horloge » décochée) | ancien (ancienne
sortie : QApplication.quit() + sys.exit, témoin).
Avant le déclenchement : un fil NON daemon factice qui ne finit jamais et une session ssh connectée au faux serveur
ssh d'essai (127.0.0.1, jamais le vrai). Écrit « DECLENCHE <t> » sur stdout au moment de la sortie demandée.
"""
import os
import sys
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ICI, os.path.join(ICI, "tests_appli")]

MODE, PORT_RELAIS, PORT_SSH, DOSSIER = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
os.environ["MONITORING_DOSSIER"] = DOSSIER

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from app import fenetre, terminal_ssh as ts  # noqa: E402
import faux_ssh  # noqa: E402


class FauxKeyring:
    def __init__(self):
        self.d = {}

    def get_password(self, s, n):
        return self.d.get((s, n))

    def set_password(self, s, n, v):
        self.d[(s, n)] = v

    def delete_password(self, s, n):
        self.d.pop((s, n), None)


ts.keyring = None
app = fenetre.creer_application(["enfant"])


def dire(t):
    sys.stdout.write(t + "\n")
    sys.stdout.flush()


def preparer():
    # 1) fil non daemon qui ne finit jamais (Python attendrait sa fin à la sortie normale)
    threading.Thread(target=lambda: time.sleep(3600), daemon=False, name="fil-non-daemon-factice").start()
    # 2) session ssh connectée au faux serveur d'essai
    s = ts.SessionSSH(hote="127.0.0.1", port=PORT_SSH, cles=[], kr=FauxKeyring(),
                      chemin_hotes_=os.path.join(DOSSIER, "hotes_connus"))
    s.hote_inconnu.connect(lambda *_: s.confirmer_hote(True))
    s.besoin_mdp.connect(lambda *_: s.connecter(mdp=faux_ssh.MDP_ESSAI))
    app._session_essai = s
    s.connecter()
    debut = time.time()

    def attendre_ssh():
        if s.connecte:
            dire(f"SSH_CONNECTE {s.transport is not None and s.transport.is_alive()}")
            declencher()
        elif time.time() - debut > 15:
            dire("SSH_ECHEC")
            declencher()
        else:
            QTimer.singleShot(50, attendre_ssh)
    attendre_ssh()


def declencher():
    f = next(w for w in QApplication.topLevelWidgets() if isinstance(w, fenetre.Fenetre))
    if MODE == "refus":
        class Tetue(QWidget):
            def closeEvent(self, e):
                e.ignore()
        app._tetue = Tetue()
        app._tetue.show()
    dire(f"DECLENCHE {time.time():.3f}")
    if MODE in ("quitter", "refus"):
        f.zone_notif.quitter()
    elif MODE == "bloque":
        f.zone_notif.quitter()
        time.sleep(60)                                    # le fil de l'interface reste bloqué : la boucle ne finit pas
    elif MODE == "maj":
        lances = []
        f.maj_auto.installer = lambda: lances.append(1) or True          # pas de vrai partage ici
        f._mettre_a_jour()
    elif MODE == "croix":                                 # « Rester près de l'horloge » décoché, icône présente
        from PySide6.QtWidgets import QSystemTrayIcon
        f.zone_notif.tray = QSystemTrayIcon(f.zone_notif)
        app.setQuitOnLastWindowClosed(False)
        f.conf["garder_ouvert"] = False
        f.close()
    elif MODE == "ancien":
        f.zone_notif.quitter_vraiment = True
        QApplication.instance().quit()


QTimer.singleShot(1500, preparer)
if MODE == "ancien":
    f = fenetre.Fenetre()
    f.show()
    sys.exit(app.exec())                                  # ancienne sortie (avant J10 lot I)
fenetre.main()
