"""1.7 (23/12/2026) : tuile « Accès devis » de la page Machine. Jetons d'essai seulement."""
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402

from app import acces_devis as A, adresses  # noqa: E402
from app.fenetre import creer_application  # noqa: E402
from app.pages import PageServeur  # noqa: E402

JETON = "jeton-d-essai-" + "x" * 60
SITES = [{"id": "site", "adresse": "https://autre.example"}, {"id": "devis", "adresse": "https://devis.example"}]


def attendre(cond, s=5):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(.01)
    return False


@pytest.fixture
def carte(tmp_path):
    creer_application(["t"])
    p = PageServeur()
    p.resize(900, 900)
    p.show()
    c = p.c_acces
    f = tmp_path / "t.txt"
    f.write_text(JETON + "\n", encoding="utf-8")
    c.fichier = str(f)
    c.set(SITES)
    c.volet.basculer(True, animer=False)
    attendre(lambda: False, .1)
    c.page = p
    yield c
    p.close()


def partout(c):
    """Tout ce qu'un autre programme ou un survol pourrait lire dans la page."""
    ws = [c.page, *c.page.findChildren(QWidget)]
    return " ".join([w.toolTip() + w.accessibleName() + w.accessibleDescription() for w in ws] +
                    [w.text() for w in ws if isinstance(w, QLabel)])


def test_adresse_et_jeton_masque(carte):
    c = carte
    assert c.l_adresse.val.text() == "https://devis.example" and c.l_jeton.val.text() == A.MASQUE
    assert JETON not in partout(c)
    c.b_adresse.click()
    assert QGuiApplication.clipboard().text() == "https://devis.example"
    c.set([])
    assert not c.b_adresse.isEnabled() and c.l_adresse.val.text() == "inconnue"


def test_afficher_puis_masquer(carte):
    c = carte
    c.affichage_ms = 300
    c.b_oeil.click()
    assert attendre(lambda: c.affiche) and c.l_jeton.val.text() == JETON
    c.page.resize(420, 900)                                    # trop étroit : coupé, mais jamais en infobulle
    attendre(lambda: False, .05)
    assert not c.l_jeton.val.toolTip()
    assert attendre(lambda: not c.affiche, 2) and JETON not in partout(c)


def test_copier_puis_vider(carte):
    c = carte
    c.presse_ms = 200
    presse = QGuiApplication.clipboard()
    c.b_jeton.click()
    assert attendre(lambda: presse.text() == JETON) and JETON not in partout(c)
    assert attendre(lambda: presse.text() == "", 2)
    c.b_jeton.click()
    assert attendre(lambda: presse.text() == JETON)
    presse.setText("autre chose")                              # copié depuis par Louis : gardé
    attendre(lambda: False, .4)
    assert presse.text() == "autre chose"


def test_panneau_ferme_ou_page_quittee(carte):
    c = carte
    c.b_oeil.click()
    assert attendre(lambda: c.affiche)
    c.volet.basculer(False, animer=False)
    assert not c.affiche and JETON not in partout(c)
    c.volet.basculer(True, animer=False)
    c.b_oeil.click()                                           # réponse arrivée après la fermeture : oubliée
    c.volet.basculer(False, animer=False)
    attendre(lambda: False, .3)
    assert not c.affiche and JETON not in partout(c)


def test_jeton_illisible(carte, tmp_path):
    c = carte
    for contenu in (None, "", "court", "a" * 600, "deux mots assez longs", "ligne1abcdef\nligne2abcdef"):
        f = tmp_path / "x.txt"
        f.unlink(missing_ok=True)
        if contenu is not None:
            f.write_text(contenu, encoding="utf-8")
        assert A.lire_jeton(str(f)) is None, contenu
    c.fichier = str(tmp_path / "absent.txt")
    c.b_jeton.click()
    assert attendre(lambda: "illisible" in c.info.text())
    assert adresses.jeton_devis({"relais": "http://10.1.2.3:8095"}).startswith("\\\\10.1.2.3\\Projet\\")


def test_message_et_boutons_reviennent_apres_fermeture(carte, monkeypatch):
    c = carte
    monkeypatch.setattr(A, "lire_jeton", lambda ch: (time.sleep(.4), JETON)[1])      # partage lent
    c.b_jeton.click()
    assert not c.b_jeton.isEnabled() and not c.b_oeil.isEnabled()                    # un seul fil à la fois
    c.volet.basculer(False, animer=False)
    c.volet.basculer(True, animer=False)
    assert c.info.text() == A.AIDE and c.b_jeton.isEnabled() and c.b_oeil.isEnabled()
    QGuiApplication.clipboard().clear()
    attendre(lambda: False, .6)
    assert QGuiApplication.clipboard().text() == "" and not c.affiche


def test_deux_copies_et_messages(carte):
    c = carte
    presse = QGuiApplication.clipboard()
    c.presse_ms = 500
    c.b_jeton.click()
    assert attendre(lambda: presse.text() == JETON)
    attendre(lambda: False, .3)
    presse.clear()
    c.b_jeton.click()                                          # la 1re minuterie ne vide pas la 2e copie
    assert attendre(lambda: presse.text() == JETON)
    attendre(lambda: False, .35)
    assert presse.text() == JETON and c.info.text().startswith("Jeton copié")
    assert attendre(lambda: presse.text() == "", 2) and c.info.text() == "Presse-papiers vidé."


@pytest.mark.parametrize("autre", [False, True])
def test_quitter_vide_le_presse_papiers(tmp_path, autre):
    """Copier puis « Quitter » ou « Mettre à jour » avant 30 s (vaut aussi pour le coffre de la page Admin)."""
    import subprocess
    code = f"""
import sys
sys.path.insert(0, {str(ICI)!r})
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from app.fenetre import creer_application
from app import admin, sortie
app = creer_application(["t"])
admin.copier_secret("secret-d-essai", 30000)
assert QGuiApplication.clipboard().text() == "secret-d-essai"
if {autre}:
    QGuiApplication.clipboard().setText("autre")
QTimer.singleShot(50, sortie.quitter)
app.exec()
print("RESTE[" + QGuiApplication.clipboard().text() + "]", flush=True)
import os; os._exit(0)
"""
    r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=30,
                       env=dict(os.environ, QT_QPA_PLATFORM="offscreen", MONITORING_DOSSIER=str(tmp_path)))
    assert ("RESTE[autre]" if autre else "RESTE[]") in r.stdout, r.stdout + r.stderr[-800:]
