"""Captures du lot A de J23 (Claude : lancer en Remote Control ; Système : paquets et « Vérifier maintenant » ;
Terminal : aide du clic droit) dans l'appli RÉELLE (Fenetre), hors écran, pâle (clair) et vif (sombre), 1366×768
et 960×700. Faux transport posé sur LE client commun (tests_appli3/faux_j23.py, données FICTIVES, aucun réseau).

    QT_QPA_PLATFORM=offscreen timeout 10m venv/bin/python tests_appli3/captures_J23A.py [avant|apres]
Sortie : working/captures/app3_J23A/<avant|apres>/.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_cap23a_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "faux_relais"), str(ICI.parent / "tests_appli")]

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
import capture_calme  # noqa: E402,F401  avant tout grab()
import faux_j23 as FJ  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402

QUAND = sys.argv[1] if len(sys.argv) > 1 else "apres"
SORTIE = ICI.parent / "captures" / "app3_J23A" / QUAND
TAILLES = ((1366, 768), (960, 700))
JETON = "jeton-de-TEST-captures-23a"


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
    def __init__(self):
        self.claude = FJ.FauxClaude()
        self.systeme = FJ.FauxSysteme(nb=0, age_h=50.0)

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        if chemin.startswith("/v3/claude"):
            return self.claude(relais, jeton, methode, chemin, corps, delai)
        if chemin.startswith("/v3/systeme"):
            return self.systeme(relais, jeton, methode, chemin, corps, delai)
        return 404, {"erreur": "Route inconnue (captures)"}, 0


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    faites = []
    for th in ("pale", "vif"):
        theme_ui.appliquer(app, th)
        for (l, h) in TAILLES:
            routeur = Routeur()
            f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": JETON, "theme": th})
            f.acces._faire = routeur
            f.etat.connexion_changee("en_ligne", {})
            f.resize(l, h)
            f.show()
            base = f"{th}_{l}x{h}"

            def capt(nom, w=None):
                tourner(.5)
                chemin = SORTIE / f"{base}_{nom}.png"
                (w or f).grab().save(str(chemin))
                faites.append(str(chemin))

            # ---- Claude
            f.aller("claude", anime=False)
            pc = f.pages["claude"]
            attendre(lambda: pc.rep is not None, 10)
            capt("claude")
            if hasattr(pc, "cocher"):
                pc.cocher(FJ.uuid(4))
                pc.cocher(FJ.uuid(5))
                capt("claude_coches")
                pc.choisir(("d", "d0000001"))
                m = pc.menu_discussion(("d", "d0000001"))
                tourner(.3)
                capt("claude_menu", m)
                m.close()
                pc.demander_arret(("d", "d0000001"))
                capt("claude_confirmer_arret")
                pc.annuler_confirmation()
                pc.cocher(FJ.uuid(6))
                pc.lancer()
                attendre(lambda: not pc.acces.en_vol("claude_lancer"), 5)
                capt("claude_apres_lancement")
                pc.choisir(("d", "d0000006"))
                capt("claude_echec_detail")
            # ---- Système : État, Entretien (listes vieilles de 50 h : « à vérifier »), après « Vérifier »
            f.aller("systeme", anime=False)
            ps = f.pages["systeme"]
            ps.montrer("etat")
            attendre(lambda: ps.vues["etat"].rep is not None, 10)
            capt("systeme_etat")
            ps.montrer("maintenance")
            vm = ps.vues["maintenance"]
            attendre(lambda: vm.rep is not None, 10)
            capt("systeme_entretien")
            if hasattr(vm, "b_verifier"):
                vm.verifier()
                attendre(lambda: vm.suivi_verif is not None, 5)
                capt("systeme_entretien_verification_en_cours")
                for _ in range(5):
                    if vm.suivi_verif is None:
                        break
                    vm.t_demande = -1e9
                    vm.tic()
                    attendre(lambda: vm.suivi_verif is None, 2)
                capt("systeme_entretien_apres_verifier")
                ps.montrer("etat")
                ps.vues["etat"].t_demande = -1e9
                ps.vues["etat"].tic()
                attendre(lambda: ((ps.vues["etat"].rep or {}).get("majsys") or {}).get("nb") == 3, 5)
                capt("systeme_etat_apres_verifier")
                ps.montrer("maintenance")
                routeur.systeme.ar = FJ.actions_root(verifier=False)
                vm.t_demande = -1e9
                vm.tic()
                attendre(lambda: "verifier" not in ((vm.rep or {}).get("actions_root") or {}).get("actions", {}), 10)
                capt("systeme_entretien_sans_mot_verifier")
            # ---- Terminal (ligne d'aide)
            f.aller("terminal", anime=False)
            capt("terminal")
            f.arreter_connexion()
            f.acces.arreter()
            f.close()
            f.deleteLater()
            tourner(.3)
    print("\n".join(faites))


if __name__ == "__main__":
    main()
