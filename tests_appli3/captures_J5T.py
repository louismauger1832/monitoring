"""Captures de l'onglet Terminal (J5 lot T) dans la VRAIE fenêtre, hors écran, pâle / vif × 1366×768 et 1440×900.

Relais d'essai du banc (banc.py, jeton de TEST, faux relevé) sur 127.0.0.1:8514 ; faux serveurs ssh d'essai
(faux_ssh3.py, compte et clé d'essai) sur 8510-8513. Jamais le vrai compte ni un vrai secret.
Trois onglets : « discussion Monitoring » (démo ANSI, curseur), « claude /rc » (historique), « serveur 2 »
(connexion perdue). Sortie : working/captures/app3_J5T/.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J5T.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_capT_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from banc import Banc  # noqa: E402
from faux_ssh3 import COMPTE, FauxSSH, cle_essai  # noqa: E402
import app3.page_terminal as pt  # noqa: E402
from app3.terminal import sessions as mod_sessions, ssh  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J5T"
TAILLES = ((1366, 768), (1440, 900), (904, 700))     # 904 : page étroite (bouton « Sessions (n)… »)


def attendre(app, cond, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin and not cond():
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()
    return cond()


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    tmp = Path(os.environ["MONITORING_DOSSIER"])
    cle, pem = cle_essai()
    fichier = tmp / "id_essai"
    fichier.write_text(pem)
    os.chmod(fichier, 0o600)
    banc = Banc(tmp / "banc", port=8514, duree_vivant=900)
    serveurs = []
    faites = []
    try:
        banc.lancer_vivant()
        banc.lancer_relais()
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            for (l, h) in TAILLES:
                f1 = FauxSSH(cle, ports=(8510, 8511, 8512, 8513), tmux=True)     # onglets 1 et 2 : tmux
                f2 = FauxSSH(cle, ports=(8510, 8511, 8512, 8513))
                serveurs += [f1, f2]
                cibles = []
                for f in (f1, f2):
                    hotes = tmp / f"hotes_{f.port}"
                    ssh.garder_hote("127.0.0.1", f.port, f.cle_hote, hotes)
                    cibles.append(ssh.Cible("127.0.0.1", f.port, COMPTE, (str(fichier),), str(hotes), object()))
                pt.cible_par_defaut = lambda conf, c=cibles[0]: c
                mod_sessions._GESTIONNAIRE[:] = []
                fen = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                fen.resize(l, h)
                fen.show()
                fen.demarrer_connexion()
                attendre(app, fen.a_jour, 20)
                fen.aller("terminal", anime=False)
                p = fen.pages["terminal"]
                g = p.gestion
                attendre(app, lambda: p.vue.isVisible(), 3)
                s1 = g.liste[0]
                p.connecter()
                s2 = p.nouvel_onglet()
                g.renommer(s2, "claude /rc")
                p._cible = cibles[1]
                s3 = p.nouvel_onglet()
                p._cible = None
                g.renommer(s1, "discussion Monitoring")
                attendre(app, lambda: all(s.etat == "connecte" for s in (s1, s2, s3)), 15)
                s2.envoyer(b"beaucoup\r")
                f2.couper()
                attendre(app, lambda: s3.etat == "perdu", 8)
                g.choisir(s1)
                attendre(app, lambda: p.vue.session is s1, 2)
                attendre(app, lambda: s1.taille == p.vue.colonnes_lignes(), 3)
                s1.envoyer(b"ansi\r")
                attendre(app, lambda: "CURSEUR PLACÉ" in s1.texte_ecran(), 5)
                s1.envoyer(b"ls")
                fen.activateWindow()
                p.vue.setFocus()
                attendre(app, lambda: False, 0.6)
                p.vue.curseur_visible = True
                p.vue.update()
                attendre(app, lambda: False, 0.1)
                nom = SORTIE / f"terminal_{theme}_{l}x{h}_ansi.png"
                fen.grab().save(str(nom))
                faites.append(nom)
                g.choisir(s3)
                attendre(app, lambda: False, 0.4)
                nom = SORTIE / f"terminal_{theme}_{l}x{h}_perdu.png"
                fen.grab().save(str(nom))
                faites.append(nom)
                # « Sessions du serveur… » puis une session retrouvée après une coupure (annonce par-dessus l'écran)
                g.choisir(s1)
                d = p.ouvrir_liste()
                attendre(app, lambda: d.liste.count() >= 2, 8)
                attendre(app, lambda: False, 0.3)
                nom = SORTIE / f"terminal_{theme}_{l}x{h}_sessions.png"
                d.grab().save(str(nom))
                faites.append(nom)
                d.reject()
                f1.couper()
                attendre(app, lambda: s1.etat == "perdu", 8)
                s1.connecter()
                attendre(app, lambda: s1.etat == "connecte" and bool(s1.annonce), 10)
                attendre(app, lambda: False, 0.6)
                nom = SORTIE / f"terminal_{theme}_{l}x{h}_retrouvee.png"
                fen.grab().save(str(nom))
                faites.append(nom)
                # × sur l'onglet 2 (tmux) : note brève + compteur « 1 détachée » sur le bouton
                attendre(app, lambda: s2.etat == "perdu", 3)
                s2.connecter()
                attendre(app, lambda: s2.etat == "connecte", 10)
                p.fermer(s2)
                attendre(app, lambda: p.n_detachees == 1, 8)
                attendre(app, lambda: False, 0.4)
                nom = SORTIE / f"terminal_{theme}_{l}x{h}_laissee.png"
                fen.grab().save(str(nom))
                faites.append(nom)
                g.tout_fermer()
                fen.arreter_connexion()
                fen.close()
                fen.deleteLater()
                for f in (f1, f2):
                    f.arreter()
                attendre(app, lambda: False, 0.3)
    finally:
        for f in serveurs:
            f.arreter()
        banc.arreter()
    for n in faites:
        print(n)


if __name__ == "__main__":
    main()
