"""Captures du lot B de J5 (Bloc-notes, Réglages) dans l'appli RÉELLE (Fenetre), hors écran.

- Flux et pages : relais d'essai du banc (tests_appli3/banc.py, copie ~/essais/mv3b, faux relevé) sur 127.0.0.1:8515.
- Bloc-notes : faux relais des notes (faux_relais/faux_notes_v3.py) sur 127.0.0.1:8516, avec des notes FICTIVES
  écrites au format 2.0 (reprise) + quelques notes v3 ; jeton de TEST. Aucune vraie note n'est lue ni écrite.
Thèmes pâle / vif × 1366×768 et 1440×900. Sortie : working/captures/app3_J5B/. Tout est arrêté à la fin.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J5B.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap5b_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "faux_relais")]

from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_notes_v3 as F  # noqa: E402
from app3 import page_blocnotes as B  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.requetes import Acces  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc import Banc  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J5B"
TAILLES = ((960, 700), (1366, 768), (1440, 900))      # 960 = largeur minimale de la fenêtre
JETON = "jeton-de-TEST-captures-5b"
NOTES_20 = [("18/12/2026 18:22:05", "pc-fixe", "Orbit : le sol du thème Dunes se répète au loin, essayer un "
                                                 "deuxième motif de grain mélangé selon la distance."),
            ("19/12/2026 08:10:44", "pc-portable", "monitoring : dans l'onglet Batterie, ajouter la pente en %/h "
                                                   "sous la courbe, comme dans la 2.0."),
            ("20/12/2026 12:31:02", "pc-portable", "Idée de prompt : faire relire les textes des agents par "
                                                   "l'ablation à l'aveugle avant de les élaguer."),
            ("21/12/2026 21:05:19", "pc-fixe", "famille : prévoir un message d'accueil pour les nouveaux membres.")]
NOTES_30 = [("Monitoring 3.0 : vérifier les captures en 1366 × 768 avant la publication.", "monitoring", False),
            ("Cartable : afficher la version installée à côté de la version GitHub.", "cartable", False),
            ("Relancer les tests e2e d'Orbit après la mise à jour de Chromium.", "Orbit", True),
            ("Devis : la page Debug doit voir un certificat bientôt expiré.", "devis_serv", False)]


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


def preparer_notes(dossier):
    txt = dossier / "notes_monitoring_FICTIF.txt"
    txt.write_text("".join(f"\n--- {h} · {q} ---\n{t}\n" for h, q, t in NOTES_20), encoding="utf-8")
    s = F.demarrer(8516, dossier / "relais_notes", str(txt), JETON)
    ops = []
    for i, (t, p, fait) in enumerate(NOTES_30):
        ops.append({"op": "creer", "id": f"n3-fictive{i:04d}", "texte": t, "projet": p, "fait": fait})
    s.magasin.appliquer(ops, "pc-portable")
    s.magasin.envoyer("n3-fictive0000", "5f0c1e2a-1111-4c3b-9a01-000000000001", appareil="pc-portable",
                      sessions_connues={k: v[1] for k, v in F.SESSIONS.items()}, id_envoi="e-capture-J5B-01")
    return s


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    dossier = Path(tempfile.mkdtemp(prefix="cap5b_"))
    banc = Banc(dossier / "banc", port=8515, duree_vivant=900)
    notes = None
    faites = []
    try:
        banc.lancer_vivant()
        banc.lancer_relais()
        notes = preparer_notes(dossier)
        app = QApplication.instance() or QApplication([])
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            for (l, h) in TAILLES:
                f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
                pn = f.pages["notes"]
                pn.acces = Acces(lambda: ("http://127.0.0.1:8516", JETON), pn)   # faux relais des notes
                pn.carnet = B.Carnet(dossier / f"carnet_{theme}_{l}.json")
                f.resize(l, h)
                f.show()
                f.demarrer_connexion()
                attendre(app, f.a_jour, 20)
                base = f"{theme}_{l}x{h}"

                def capt(nom):
                    tourner(app, .5)
                    f.grab().save(str(SORTIE / f"{base}_{nom}.png"))
                    faites.append(str(SORTIE / f"{base}_{nom}.png"))

                f.aller("notes", anime=False)
                attendre(app, lambda: pn.carnet.rev is not None, 15)
                attendre(app, lambda: pn.disc.count() > 1 or pn.discussions, 10)
                pn.choisir_note("n3-fictive0000")
                attendre(app, lambda: pn.disc.count() > 1, 10)
                capt("blocnotes")
                pn.b_fait.click()                             # après un clic sur « Fait » : rien n'a bougé
                attendre(app, lambda: not pn.carnet.attente, 10)
                capt("blocnotes_apres_fait")
                pn.b_fait.click()
                attendre(app, lambda: not pn.carnet.attente, 10)
                if l == 960:                                  # la page seule à 904 px (sonde du relecteur)
                    pn.resize(904, pn.height())
                    tourner(app, .4)
                    pn.grab().save(str(SORTIE / f"{theme}_page904_blocnotes.png"))
                    faites.append(str(SORTIE / f"{theme}_page904_blocnotes.png"))
                    f.resize(l, h)
                pn.choisir_projet("Orbit")
                pn.choisir_note(sorted(i for i, n in pn.carnet.vue().items() if n.get("projet") == "Orbit")[0])
                pn.zone.setPlainText("Nouvelle idée en cours d'écriture…")
                capt("blocnotes_orbit")
                pn.zone.clear()
                f.aller("reglages", anime=False)
                capt("reglages")
                f.arreter_connexion()
                f.acces.arreter()
                pn.acces.arreter()
                f.close()
                f.deleteLater()
                tourner(app, .3)
    finally:
        if notes is not None:
            notes.shutdown()
            notes.server_close()
        banc.arreter()
    print("\n".join(faites))


if __name__ == "__main__":
    main()
