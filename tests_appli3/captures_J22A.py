"""Captures du J22 lot A (Vue d'ensemble, Processus, Batterie › Statistiques, Sites › Logs du cloud, Tailscale) dans
l'appli RÉELLE (Fenetre), hors écran, avec le faux relais faux_j22a (transport remplacé : aucun réseau, aucun jeton
réel). Thèmes pâle (clair) et vif (sombre) × 1310×800 et 960×640. Une fenêtre par processus (voir captures_J7).
Sortie : working/captures/app3_J22A/<avant|apres>/.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/captures_J22A.py avant|apres
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_capJ22A_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "tests_appli")]

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import capture_calme  # noqa: E402,F401  (avant tout grab : pas de texte fantôme)
import faux_j22a as F  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402

SORTIE = ICI.parent / "captures" / "app3_J22A"
TAILLES = ((1310, 800), (960, 640))


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.01)


def survoler(app, w, pos):
    """Souris posée sur `pos` (coordonnées de w) : Enter + Move, comme un vrai survol."""
    from PySide6.QtGui import QEnterEvent
    QApplication.sendEvent(w, QEnterEvent(QPointF(pos), QPointF(w.mapToGlobal(pos)), QPointF(w.mapToGlobal(pos))))
    QApplication.sendEvent(w, QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(w.mapToGlobal(pos)),
                                          Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier))
    tourner(app, .3)


def main():
    if len(sys.argv) == 4:
        return capturer(sys.argv[1], sys.argv[2], tuple(int(x) for x in sys.argv[3].split("x")))
    import subprocess
    quand = sys.argv[1] if len(sys.argv) > 1 else "apres"
    for theme in ("pale", "vif"):
        for (l, h) in TAILLES:
            subprocess.run(["timeout", "300", sys.executable, "-B", __file__, quand, theme, f"{l}x{h}"], check=True)


def proteger_pages_lot_b():
    """Le lot B modifie en même temps Claude, Bloc-notes, Système, Réglages : une page à moitié écrite ne doit pas
    empêcher les captures du lot A (page vide à sa place, dit sur la sortie)."""
    from PySide6.QtWidgets import QWidget
    from app3 import fenetre as fen

    def sure(cls):
        def fabrique(*a, **k):
            try:
                return cls(*a, **k)
            except Exception as ex:               # noqa: BLE001 (capture seulement)
                print(f"page {cls.__name__} remplacée par une page vide ({type(ex).__name__})")
                w = QWidget()
                return w
        return fabrique
    for nom in ("PageBlocNotes", "PageClaude", "PageSysteme", "PageReglages"):
        if hasattr(fen, nom):
            setattr(fen, nom, sure(getattr(fen, nom)))


def capturer(quand, theme, taille):
    proteger_pages_lot_b()
    sortie = SORTIE / quand
    sortie.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    theme_ui.appliquer(app, theme)
    l, h = taille
    faux = F.FauxRelais()
    f = Fenetre({"relais": "http://127.0.0.1:1", "jeton": "jeton-de-test", "theme": theme})
    f.acces._faire = faux                   # transport factice : aucun réseau
    f.resize(l, h)
    f.show()
    f.etat.connexion_changee("en_ligne", {})
    f.etat.recevoir("complet", F.etat_flux())
    tourner(app, 1.0)
    base = f"{theme}_{l}x{h}"
    faites = []

    def capt(nom):
        tourner(app, .6)
        chemin = sortie / f"{base}_{nom}.png"
        f.grab().save(str(chemin))
        faites.append(str(chemin))

    # 1. Vue d'ensemble, puis survol du résumé « Tout va bien »
    f.aller("vue")
    tourner(app, 1.0)
    capt("1_vue")
    b = f.pages["vue"].bandeau
    survoler(app, b, QPoint(int(b.width() * 0.25), b.height() // 2))
    capt("1_vue_survol_resume")
    QApplication.sendEvent(b, QEvent(QEvent.Type.Leave))
    # 2. Processus
    f.aller("processus")
    tourner(app, 2.5)
    capt("2_processus")
    # 3. Batterie › Statistiques
    f.aller("batterie")
    f.pages["batterie"].filtrer({"vue": "stats"})
    tourner(app, 2.5)
    capt("3_batterie_stats")
    # 4. Sites › Logs (cloud)
    f.aller("sites")
    ps = f.pages["sites"]
    ps.filtrer({"vue": "logs"})
    tourner(app, .5)
    ps.choisir_site_logs("cloud")
    tourner(app, 1.5)
    capt("4_logs_cloud")
    # 5. Tailscale : au repos, puis survol d'une ligne, puis fiche « Modifier » ouverte
    f.aller("tailscale")
    tourner(app, 1.5)
    capt("5_tailscale")
    pt = f.pages["tailscale"]
    lignes = list(pt.appareils.lignes.values())
    if len(lignes) > 3:
        w = lignes[3]
        survoler(app, w, QPoint(w.width() // 2, w.height() // 2))
        capt("5_tailscale_survol")
        if hasattr(pt, "ouvrir_edition"):
            pt.ouvrir_edition(w.cle)
            tourner(app, .4)
            capt("5_tailscale_modifier")
    f.close()
    for c in faites:
        print(c)


if __name__ == "__main__":
    main()
