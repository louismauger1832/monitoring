"""Captures des onglets Processus (Utilisateur, Root, Historique) et Claude (J3 lot P) dans l'appli RÉELLE (Fenetre),
hors écran, contre le banc J3 (relais d'essai ~/essais/mv3s, jeton de TEST, fausse base, faux journaux Claude) :
thèmes pâle / vif × 1366×768 (compacte) et 1440×900, UNE fenêtre à la fois, + la confirmation d'arrêt (« Annuler »
sous le curseur, « Confirmer l'arrêt » à côté), la fiche avec les courbes du groupe et leur infobulle, l'Historique
centré sur un pic cohérent (base du banc corrigée), Claude « lecture en cours » et « ≈ » (réponses du contrat posées
dans la vraie page, comme test_claude.py). Sortie : working/captures/app3_J3P/.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J3P.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc_j3 import BancJ3  # noqa: E402
sys.path.append(str(ICI.parent / "tests_serveur"))
from banc_v3 import GROUPES  # noqa: E402
from test_claude import reponse  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J3P"
TAILLES = ((1366, 768), (1440, 900))


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def attendre(app, cond, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    banc = BancJ3(Path(tempfile.mkdtemp(prefix="banc3p_cap_")))
    faites = []
    try:
        banc.tout_lancer()
        banc.attendre_claude_complet()
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            for (l, h) in TAILLES:
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                attendre(app, f.a_jour, 15)
                base = f"{theme}_{l}x{h}"
                pp = f.pages["processus"]
                f.aller("processus", anime=False)
                attendre(app, lambda: pp.releve is not None, 15)
                tourner(app, 2.5)          # 2e relevé : CPU mesuré sur 2 s
                pp.demander_tri("cpu", garder_sens=True)
                cle = next(k for k in pp._ordre if pp._proc[k].get("nom") == "cible_essai")
                pp.choisir(cle)
                attendre(app, lambda: pp.fiche_donnees is not None, 10)
                tourner(app, 1.0)
                if l == 1366:
                    pp.clic_arreter()      # 1er clic seulement : la confirmation (rien n'est envoyé)
                    tourner(app, .3)
                    f.grab().save(str(SORTIE / f"{base}_processus_confirmer.png"))
                    faites.append(f"{base}_processus_confirmer.png")
                    pp.annuler_arret()
                # un processus d'un groupe présent dans la fausse base : courbes du groupe non vides + infobulle
                # (creer_historique ne remplit que les 10 premiers groupes : on essaie jusqu'à trouver une courbe)
                for k in [k for k in pp.lignes_visibles() if pp._proc[k].get("unite") in GROUPES[:10]]:
                    pp.choisir(k)
                    pp.tableau.montrer(k)
                    if attendre(app, lambda: pp.fiche_donnees is not None and pp.fiche.g_cpu.series
                                and pp.fiche.g_cpu.series[0].ts, 10):
                        break
                assert pp.fiche.g_cpu.series and pp.fiche.g_cpu.series[0].ts, "aucun groupe du banc avec historique"
                tourner(app, 1.0)
                pp.fiche.g_cpu.survoler(pp.fiche.g_cpu.width() * 0.7)
                tourner(app, 0.4)
                f.grab().save(str(SORTIE / f"{base}_processus.png"))
                faites.append(f"{base}_processus.png")
                pp.fiche.g_cpu.quitter()
                pp.sous.choisir("root")
                racine = next((k for k in pp._ordre if pp._proc[k].get("user") == "root"
                               and pp._proc[k].get("nom") == "systemd"), None)
                if racine:
                    pp.choisir(racine)
                    attendre(app, lambda: pp.fiche_donnees is not None, 10)
                tourner(app, .5)
                f.grab().save(str(SORTIE / f"{base}_processus_root.png"))
                faites.append(f"{base}_processus_root.png")
                pp.sous.choisir("historique")
                pp.periodes.choisir(str(7 * 86400))
                attendre(app, lambda: pp.hist["evenements"] is not None and pp.g_hist_cpu.series, 15)
                tourner(app, .5)
                pic = next((l_["cle"] for l_ in pp.tableau_ev.lignes if l_["cellules"]["type"] == "Pic"), None)
                if pic:
                    pp.tableau_ev.choisir(pic)
                tourner(app, .5)
                g = pp.g_hist_cpu
                if pic and g.xlim:                    # souris sur le pic : infobulle « Processeur / Maximum »
                    det = pp._lignes_ev[pic].get("detail") or {}
                    g.survoler(g.X((det.get("debut") or g.xlim[0]) + 20, g.zone()))
                    tourner(app, .4)
                f.grab().save(str(SORTIE / f"{base}_processus_historique.png"))
                faites.append(f"{base}_processus_historique.png")
                g.quitter()
                pp.sous.choisir("utilisateur")
                pc = f.pages["claude"]
                f.aller("claude", anime=False)
                attendre(app, lambda: pc.rep is not None and not pc.partiel(), 20)
                d = next((l_["cle"] for l_ in pc.tableau.lignes if l_["cle"][0] == "d"), None)
                if d:
                    pc.choisir(d)
                tourner(app, .5)
                f.grab().save(str(SORTIE / f"{base}_claude.png"))
                faites.append(f"{base}_claude.png")
                # réponses du contrat posées dans la vraie page : lecture partielle, puis tokens estimés (« ≈ »)
                pc._minuteur.stop()
                pc._a_ranger = True
                pc._recu(200, reponse(partiel=True))
                tourner(app, .3)
                f.grab().save(str(SORTIE / f"{base}_claude_lecture_en_cours.png"))
                faites.append(f"{base}_claude_lecture_en_cours.png")
                pc._recu(200, reponse())
                pc.choisir(("d", "aaaa1111"))
                tourner(app, .3)
                f.grab().save(str(SORTIE / f"{base}_claude_estime.png"))
                faites.append(f"{base}_claude_estime.png")
                f.arreter_connexion()
                f.close()
                f.deleteLater()
                tourner(app, .2)
    finally:
        banc.arreter()
    print("\n".join(str(SORTIE / n) for n in faites))


if __name__ == "__main__":
    main()
