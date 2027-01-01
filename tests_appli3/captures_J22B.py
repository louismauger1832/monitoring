"""Captures du lot B de J22 (Claude, Bloc-notes, Système › Maintenance, Réglages › Connecteurs) dans l'appli RÉELLE
(Fenetre), hors écran, thèmes pâle (clair) et vif (sombre), 1366×768 et 960×700.

- Claude et Système : faux transport posé sur LE client commun de la fenêtre (données fictives des tests J22 B).
- Bloc-notes : faux relais des notes (faux_relais/faux_notes_v3.py) sur 127.0.0.1:8516, notes FICTIVES, jeton de
  TEST ; l'agent est imité par Magasin.retour_agent. Aucune vraie note, aucun vrai relais.
- Réglages : keyring en mémoire (MONITORING_COFFRE_ESSAI=memoire), config.json dans un dossier jetable.
Sortie : working/captures/app3_J22B/. Tout est arrêté à la fin (serveur des notes : thread de ce processus).

    QT_QPA_PLATFORM=offscreen timeout 15m venv/bin/python tests_appli3/captures_J22B.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap22b_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "faux_relais"), str(ICI.parent / "tests_appli")]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
import capture_calme  # noqa: E402,F401  avant tout grab() (textes qui roulent : pas de texte fantôme)
import faux_notes_v3 as F  # noqa: E402
from app3 import reglages, requetes  # noqa: E402
from app3 import page_blocnotes as B  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.page_systeme import KEYRING_ESSAI  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
import test_j22_b_claude as TC  # noqa: E402
import test_j22_b_systeme as TS  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J22B"
TAILLES = ((1366, 768), (960, 700))
JETON = "jeton-de-TEST-captures-22b"
PORT_NOTES = 8516
SESSION = "5f0c1e2a-1111-4c3b-9a01-000000000001"
NOTES = [("Monitoring : infobulle sur « Tout va bien » avec les sites et services.", "monitoring", False),
         ("Cartable : afficher la version installée à côté de la version GitHub.", "cartable", False),
         ("Relancer les tests e2e d'Orbit après la mise à jour de Chromium.", "Orbit", True),
         ("Cloud : refaire la page des journaux, plus aérée.", "cloud", False),
         ("Idée de prompt : faire relire les textes des agents à l'aveugle.", B.A_RANGER, False),
         ("Ancienne idée abandonnée.", "agentic_workflow", False)]


def tourner(s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def attendre(cond, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


class Routeur:
    """Faux transport du client commun : Claude et Système fictifs ; notes vers le faux relais des notes."""

    def __init__(self):
        self.systeme = TS.FauxSysteme()
        self.claude = TC.reponse(reprise_=TC.reprise())

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        if chemin.startswith("/v3/notes"):
            return requetes.faire(f"http://127.0.0.1:{PORT_NOTES}", JETON, methode, chemin, corps, delai)
        if chemin == "/v3/claude":
            import json
            return 200, json.loads(json.dumps(self.claude)), 100
        if chemin.startswith("/v3/systeme"):
            return self.systeme(relais, jeton, methode, chemin, corps, delai)
        return 404, {"erreur": "Route inconnue (captures)"}, 0


def preparer_notes(dossier):
    txt = dossier / "notes_FICTIF.txt"
    txt.write_text("", encoding="utf-8")
    s = F.demarrer(PORT_NOTES, dossier / "relais_notes", str(txt), JETON)
    ops = [{"op": "creer", "id": f"n3-fictive{i:04d}", "texte": t, "projet": p, "fait": f, "cree":
            f"2026-12-{20 + i:02d}T10:00:00"} for i, (t, p, f) in enumerate(NOTES)]
    s.magasin.appliquer(ops, "pc-portable")
    s.magasin.appliquer([{"op": "modifier", "id": "n3-fictive0005", "champs": {"supprimee": True}, "base": 0}], "x")
    s.magasin.retour_agent("n3-fictive0000", "Fait : infobulle ajoutée (sites, services, depuis quand). Subtilité : "
                           "« depuis ? » quand le relais ne connaît pas l'heure de démarrage.", SESSION, fait=True)
    s.magasin.retour_agent("n3-fictive0003", "Pas fini : la vue claire est faite, il reste la vue sombre et les "
                           "captures à 960 px.", SESSION, fait=False)
    return s


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    dossier = Path(tempfile.mkdtemp(prefix="cap22b_"))
    reglages.ecrire(cloud="https://cloud.exemple.invalid", utilisateur_cloud="louis")
    KEYRING_ESSAI.set_password("Monitoring-cloud", "louis", "mot-de-passe-FICTIF")
    notes = preparer_notes(dossier)
    faites = []
    try:
        for th in ("pale", "vif"):
            theme_ui.appliquer(app, th)
            for (l, h) in TAILLES:
                routeur = Routeur()
                f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": JETON, "theme": th})
                f.acces._faire = routeur
                f.etat.connexion_changee("en_ligne", {})
                pn = f.pages["notes"]
                pn.carnet = B.Carnet(dossier / f"carnet_{th}_{l}.json")
                f.resize(l, h)
                f.show()
                base = f"{th}_{l}x{h}"

                def capt(nom):
                    tourner(.5)
                    chemin = SORTIE / f"{base}_{nom}.png"
                    f.grab().save(str(chemin))
                    faites.append(str(chemin))

                # ---- Claude : replié, puis une discussion dépliée
                f.aller("claude", anime=False)
                pc = f.pages["claude"]
                attendre(lambda: pc.rep is not None, 10)
                capt("claude_replie")
                pc.basculer(("d", "d0000000"))
                capt("claude_deplie")
                # ---- Bloc-notes : Projets (note pas finie ouverte), Finalisés (retour de l'agent), Corbeille
                f.aller("notes", anime=False)
                attendre(lambda: pn.carnet.rev is not None, 15)
                attendre(lambda: pn.disc.count() > 1, 10)
                pn.choisir_note("n3-fictive0003")
                capt("blocnotes_projets_pas_finie")
                pn.choisir_onglet(B.FINALISES)
                pn.choisir_note("n3-fictive0000")
                capt("blocnotes_finalises_retour")
                pn.choisir_onglet(B.ONGLET_CORBEILLE)
                capt("blocnotes_corbeille")
                pn.choisir_onglet(B.PROJETS)
                # ---- Système : Maintenance, confirmation ouverte, puis sans programme root
                f.aller("systeme", anime=False)
                ps = f.pages["systeme"]
                ps.montrer("etat")
                attendre(lambda: ps.vues["etat"].rep is not None, 10)
                capt("systeme_etat")
                ps.montrer("maintenance")
                vm = ps.vues["maintenance"]
                attendre(lambda: vm.rep is not None, 10)
                capt("systeme_maintenance")
                vm.armer("redemarrer")
                capt("systeme_maintenance_confirmer")
                vm.annuler_confirmation()
                routeur.systeme.ar = TS.actions(installe=False)
                vm.t_demande = -1e9
                vm.tic()
                attendre(lambda: vm.actions is not None and not vm.actions["installe"], 10)
                capt("systeme_maintenance_sans_root")
                # ---- Réglages : Général, Connecteurs (relais, Nextcloud)
                f.aller("reglages", anime=False)
                pr = f.pages["reglages"]
                pr.montrer_vue("general")
                capt("reglages_general")
                pr.montrer_vue("connecteurs")
                capt("reglages_connecteurs_relais")
                pr.connecteurs.choisir("nextcloud")
                capt("reglages_connecteurs_nextcloud")
                pr.montrer_vue("general")
                f.arreter_connexion()
                f.acces.arreter()
                f.close()
                f.deleteLater()
                tourner(.3)
    finally:
        notes.shutdown()
        notes.server_close()
    print("\n".join(faites))


if __name__ == "__main__":
    main()
