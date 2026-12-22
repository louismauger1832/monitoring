"""Page Cloud (J3) hors écran contre le faux Nextcloud WebDAV : connexion (mauvais / bon mot de passe), liste,
entrer dans un dossier, envoyer (comme un dépôt depuis l'Explorateur), télécharger, nouveau dossier, 401 en cours.
Captures dans CAPTURES_CLOUD si la variable est posée."""
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_webdav  # noqa: E402
from app import cloud as page_cloud, cloud_client as cc, config, theme  # noqa: E402
from app.fenetre import creer_application  # noqa: E402

CAPT = os.environ.get("CAPTURES_CLOUD")


def attendre(cond, max_s=8.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def capture(w, nom):
    if CAPT:
        Path(CAPT).mkdir(parents=True, exist_ok=True)
        attendre(lambda: False, 0.9)
        w.grab().save(str(Path(CAPT) / f"{nom}.png"))


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture
def monde(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path / "conf"))
    monkeypatch.setattr(cc, "keyring", None)
    cc._memoire.clear()
    monkeypatch.setattr(page_cloud, "dossier_telechargements", lambda: Path(tmp_path / "dl").mkdir(exist_ok=True) or tmp_path / "dl")
    racine = tmp_path / "cloud"
    (racine / "Photos").mkdir(parents=True)
    (racine / "Documents").mkdir()
    (racine / "Documents" / "Facture été 2026.pdf").write_bytes(b"%PDF" + b"x" * 5000)
    (racine / "Lisez-moi.md").write_text("bonjour", encoding="utf-8")
    srv = faux_webdav.demarrer(str(racine))
    conf = dict(config.DEFAUTS, cloud=f"http://127.0.0.1:{srv.server_port}", utilisateur_cloud="louis")
    yield conf, racine, tmp_path
    srv.shutdown()


def fenetre_page(conf, theme_nom="sombre", taille=(1100, 760)):
    theme.choisir(theme_nom)
    QApplication.instance().setStyleSheet(theme.feuille_de_style())
    p = page_cloud.PageCloud(conf)
    p.resize(*taille)
    p.show()
    return p


def test_connexion_refusee_puis_acceptee_et_liste(monde):
    conf, racine, _ = monde
    p = fenetre_page(conf)
    assert p.c_cnx.isVisible() and not p.c_fichiers.isVisible()
    capture(p, "cloud_sombre_connexion")
    p.e_mdp.setText("faux")
    p._se_connecter()
    assert attendre(lambda: "refusé" in p.l_cnx.text())
    capture(p, "cloud_sombre_connexion_refusee")
    p.e_mdp.setText("mdp-essai")
    p._se_connecter()
    assert attendre(lambda: p.c_fichiers.isVisible() and p.liste.count() == 3)
    noms = [p.liste.item(i).text().split("\n")[0] for i in range(3)]
    assert noms == ["Documents", "Photos", "Lisez-moi.md"]
    assert cc.lire_mot_de_passe("louis") == "mdp-essai"
    assert "mdp" not in (Path(os.environ["MONITORING_DOSSIER"]) / "config.json").read_text()
    capture(p, "cloud_sombre_liste")
    p.close()


def test_dossier_envoi_telechargement_nouveau_dossier(monde, tmp_path):
    conf, racine, base = monde
    cc.garder_mot_de_passe("louis", "mdp-essai")
    p = fenetre_page(conf)
    assert attendre(lambda: p.liste.count() == 3)
    p._double_clic(p.liste.item(0))                        # Documents
    assert attendre(lambda: p.chemin == "Documents/" and p.liste.count() == 1)
    assert "Documents" in p.l_chemin.text() and p.b_haut.isEnabled()
    local = tmp_path / "Rapport.txt"
    local.write_text("x" * 300_000)
    p.envoyer([str(local)])                                # comme un dépôt depuis l'Explorateur
    assert attendre(lambda: (racine / "Documents" / "Rapport.txt").exists() and p.liste.count() == 2, 10)
    assert (racine / "Documents" / "Rapport.txt").read_text() == "x" * 300_000
    p.liste.item(0).setSelected(True)                      # Facture été 2026.pdf
    assert p.b_telecharger.isEnabled()
    p._telecharger_selection()
    assert attendre(lambda: (base / "dl" / "Facture été 2026.pdf").exists(), 10)
    assert attendre(lambda: "téléchargé" in p.v_trans.itemAt(1).widget().etat.text())
    capture(p, "cloud_sombre_transferts")
    p._parent()
    assert attendre(lambda: p.chemin == "" and p.liste.count() == 3)
    from PySide6.QtWidgets import QInputDialog
    import app.cloud as m
    m.QInputDialog.getText = staticmethod(lambda *a, **k: ("Vacances", True))
    p._nouveau_dossier()
    assert attendre(lambda: (racine / "Vacances").is_dir() and p.liste.count() == 4)
    p.close()


def test_glisser_vers_explorateur_telecharge_en_temporaire(monde):
    conf, _, _ = monde
    cc.garder_mot_de_passe("louis", "mdp-essai")
    p = fenetre_page(conf)
    assert attendre(lambda: p.liste.count() == 3)
    e = p.liste.item(2).data(page_cloud.ROLE_ELEMENT)      # Lisez-moi.md
    chemins = p._telecharger_pour_glisser([e])
    assert len(chemins) == 1 and Path(chemins[0]).read_text() == "bonjour"
    p.close()


def test_mot_de_passe_revoque_revient_a_la_connexion(monde):
    conf, _, _ = monde
    cc.garder_mot_de_passe("louis", "ancien")
    p = fenetre_page(conf)
    assert attendre(lambda: p.c_cnx.isVisible() and "refusé" in p.l_cnx.text())
    assert cc.lire_mot_de_passe("louis") is None
    p.close()


def test_cloud_injoignable(monde):
    conf, _, _ = monde
    cc.garder_mot_de_passe("louis", "mdp-essai")
    p = fenetre_page(dict(conf, cloud="http://127.0.0.1:9"))
    assert attendre(lambda: "injoignable" in p.l_etat.text())
    p.close()


@pytest.mark.parametrize("theme_nom,taille", [("clair", (1000, 700)), ("sombre", (1000, 700))])
def test_captures_clair_et_petite_fenetre(monde, theme_nom, taille):
    conf, _, _ = monde
    cc.garder_mot_de_passe("louis", "mdp-essai")
    p = fenetre_page(conf, theme_nom, taille)
    assert attendre(lambda: p.liste.count() == 3)
    assert p.contenu.width() <= p.viewport().width() + 1   # pas de débordement horizontal
    capture(p, f"cloud_{theme_nom}_{taille[0]}x{taille[1]}")
    p.close()
    theme.choisir("sombre")
