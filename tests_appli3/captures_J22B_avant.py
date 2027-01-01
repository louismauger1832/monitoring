"""Captures « AVANT » du lot B de J22 (correction C9 du relecteur) : les mêmes écrans et tailles que captures_J22B.py,
mais avec le code d'AVANT le lot B (working/archive/j22_lotB_20270101/ : page_claude, page_blocnotes, page_systeme,
page_reglages, client, requetes, faux relais des notes), posé dans une copie jetable de app3/ (jamais dans working/).
Un écran qui n'existait pas avant (Système › Entretien, Réglages › Connecteurs) est remplacé par l'écran le plus
proche de l'ancien code (Système › État, Réglages) et le nom du fichier le dit (« _pas_avant »).
Sortie : working/captures/app3_J22B/avant/avant_<thème>_<taille>_<écran>.png.

    QT_QPA_PLATFORM=offscreen timeout 15m venv/bin/python tests_appli3/captures_J22B_avant.py
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap22b_avant_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
TRAVAIL = ICI.parent
ARCHIVE = TRAVAIL / "archive" / "j22_lotB_20270101"
COPIE = Path(tempfile.mkdtemp(prefix="app3_avant_j22b_"))
shutil.copytree(TRAVAIL / "app3", COPIE / "app3", ignore=shutil.ignore_patterns("__pycache__"))
for nom in ("page_claude.py", "page_blocnotes.py", "page_systeme.py", "page_reglages.py", "client.py", "requetes.py"):
    shutil.copy2(ARCHIVE / nom, COPIE / "app3" / nom)
(COPIE / "faux").mkdir()
for nom in ("faux_notes_v3.py", "notes_v3.py"):
    shutil.copy2(ARCHIVE / nom, COPIE / "faux" / nom)
sys.path[:0] = [str(COPIE), str(COPIE / "faux"), str(ICI), str(TRAVAIL / "tests_appli"), str(TRAVAIL),
                 str(TRAVAIL / "faux_relais")]   # app/ (2.0) pour capture_calme ; app3 vient de COPIE

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
import capture_calme  # noqa: E402,F401  avant tout grab() (textes qui roulent : pas de texte fantôme)
import app3  # noqa: E402
assert str(Path(app3.__file__).resolve()).startswith(str(COPIE)), "le code d'avant doit venir de la copie jetable"
import faux_notes_v3 as F  # noqa: E402
from app3 import reglages, requetes  # noqa: E402
from app3 import page_blocnotes as B  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
import captures_J22B as N  # noqa: E402  (mêmes notes, même faux transport Claude / Système)

SORTIE = TRAVAIL / "captures" / "app3_J22B" / "avant"
PORT_NOTES = N.PORT_NOTES
JETON = N.JETON


def preparer_notes(dossier):
    txt = dossier / "notes_FICTIF.txt"
    txt.write_text("", encoding="utf-8")
    s = F.demarrer(PORT_NOTES, dossier / "relais_notes", str(txt), JETON)
    a_ranger = getattr(B, "A_RANGER", "À ranger")
    ops = [{"op": "creer", "id": f"n3-fictive{i:04d}", "texte": t, "projet": (a_ranger if p == N.B.A_RANGER else p),
            "fait": f, "cree": f"2026-12-{20 + i:02d}T10:00:00"} for i, (t, p, f) in enumerate(N.NOTES)]
    s.magasin.appliquer(ops, "pc-portable")
    s.magasin.appliquer([{"op": "modifier", "id": "n3-fictive0005", "champs": {"supprimee": True}, "base": 0}], "x")
    return s                             # l'ancien faux relais n'a pas de retour d'agent : rien à imiter


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    dossier = Path(tempfile.mkdtemp(prefix="cap22b_avant_"))
    reglages.ecrire(cloud="https://cloud.exemple.invalid", utilisateur_cloud="louis")
    notes = preparer_notes(dossier)
    faites = []
    try:
        for th in ("pale", "vif"):
            theme_ui.appliquer(app, th)
            for (l, h) in N.TAILLES:
                routeur = N.Routeur()
                f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": JETON, "theme": th})
                f.acces._faire = routeur
                f.etat.connexion_changee("en_ligne", {})
                pn = f.pages["notes"]
                pn.carnet = B.Carnet(dossier / f"carnet_{th}_{l}.json")
                f.resize(l, h)
                f.show()
                base = f"avant_{th}_{l}x{h}"

                def capt(nom):
                    N.tourner(.5)
                    chemin = SORTIE / f"{base}_{nom}.png"
                    f.grab().save(str(chemin))
                    faites.append(str(chemin))

                f.aller("claude", anime=False)
                pc = f.pages["claude"]
                N.attendre(lambda: pc.rep is not None, 10)
                capt("claude_replie")                       # l'ancien code ouvrait les discussions d'office
                if hasattr(pc, "basculer"):
                    pc.basculer(("d", "d0000000"))
                capt("claude_deplie")
                f.aller("notes", anime=False)
                N.attendre(lambda: pn.carnet.rev is not None, 15)
                if hasattr(pn, "choisir_note"):
                    pn.choisir_note("n3-fictive0003")
                capt("blocnotes_projets_pas_finie")
                if hasattr(B, "FINALISES"):
                    pn.choisir_onglet(B.FINALISES)
                if hasattr(pn, "choisir_note"):
                    pn.choisir_note("n3-fictive0002")     # la note faite (l'ancien relais n'a pas de retour)
                capt("blocnotes_finalises_retour")
                if hasattr(pn, "choisir_projet") and hasattr(B, "CORBEILLE"):
                    pn.choisir_projet(B.CORBEILLE)
                capt("blocnotes_corbeille")
                f.aller("systeme", anime=False)
                ps = f.pages["systeme"]
                ps.montrer("etat")
                N.attendre(lambda: ps.vues["etat"].rep is not None, 10)
                capt("systeme_etat")
                if "maintenance" in ps.vues:
                    ps.montrer("maintenance")
                    capt("systeme_maintenance")
                else:
                    capt("systeme_maintenance_pas_avant")
                f.aller("reglages", anime=False)
                pr = f.pages["reglages"]
                if hasattr(pr, "montrer_vue"):
                    pr.montrer_vue("general")
                capt("reglages_general")
                capt("reglages_connecteurs_pas_avant")
                f.arreter_connexion()
                f.acces.arreter()
                f.close()
                f.deleteLater()
                N.tourner(.3)
    finally:
        notes.shutdown()
        notes.server_close()
    print("\n".join(faites))


if __name__ == "__main__":
    main()
