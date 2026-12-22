"""Tests du client WebDAV (J3) contre le faux Nextcloud local."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import cloud_client as cc  # noqa: E402
import faux_webdav  # noqa: E402


@pytest.fixture
def cloud(tmp_path):
    racine = tmp_path / "cloud"
    (racine / "Photos").mkdir(parents=True)
    (racine / "Documents").mkdir()
    (racine / "Documents" / "compte rendu été.txt").write_text("bonjour", encoding="utf-8")
    (racine / "Lisez-moi.md").write_text("x" * 1000, encoding="utf-8")
    srv = faux_webdav.demarrer(str(racine))
    yield cc.Cloud(f"http://127.0.0.1:{srv.server_port}", "louis", "mdp-essai"), racine, srv
    srv.shutdown()


def test_lister_racine_dossiers_dabord(cloud):
    c, _, _ = cloud
    el = c.lister("")
    assert [e.nom for e in el] == ["Documents", "Photos", "Lisez-moi.md"]
    assert el[0].dossier and el[0].chemin == "Documents/"
    assert el[2].taille == 1000 and el[2].modifie is not None


def test_lister_sous_dossier_accents(cloud):
    c, _, _ = cloud
    el = c.lister("Documents/")
    assert [(e.nom, e.chemin) for e in el] == [("compte rendu été.txt", "Documents/compte rendu été.txt")]


def test_mauvais_mot_de_passe(cloud):
    c, _, srv = cloud
    mauvais = cc.Cloud(f"http://127.0.0.1:{srv.server_port}", "louis", "faux")
    with pytest.raises(cc.ErreurCloud) as e:
        mauvais.tester()
    assert e.value.code == 401 and "refusé" in str(e.value)


def test_injoignable():
    c = cc.Cloud("http://127.0.0.1:9", "louis", "x")
    with pytest.raises(cc.ErreurCloud) as e:
        c.lister("")
    assert "injoignable" in str(e.value)


def test_telecharger_progression(cloud, tmp_path):
    c, _, _ = cloud
    vu = []
    dest = str(tmp_path / "recu.md")
    c.telecharger("Lisez-moi.md", dest, progression=lambda f, t: vu.append((f, t)))
    assert Path(dest).read_text() == "x" * 1000 and vu[-1] == (1000, 1000)
    assert not Path(dest + ".part").exists()


def test_envoyer_puis_relire(cloud, tmp_path):
    c, racine, _ = cloud
    src = tmp_path / "gros.bin"
    src.write_bytes(os.urandom(700_000))
    vu = []
    c.envoyer(str(src), "Photos/gros.bin", progression=lambda f, t: vu.append(f))
    assert (racine / "Photos" / "gros.bin").read_bytes() == src.read_bytes()
    assert vu[-1] == 700_000


def test_creer_dossier_et_existe_deja(cloud):
    c, racine, _ = cloud
    c.creer_dossier("Nouveau dossier")
    assert (racine / "Nouveau dossier").is_dir()
    with pytest.raises(cc.ErreurCloud) as e:
        c.creer_dossier("Nouveau dossier")
    assert e.value.code == 405


def test_adresse_sans_https():
    c = cc.Cloud("cloud.tailnet-exemple.ts.net/", "louis", "x")
    assert c.racine == "https://cloud.tailnet-exemple.ts.net/remote.php/dav/files/louis/"


def test_mot_de_passe_memoire_sans_keyring(monkeypatch):
    monkeypatch.setattr(cc, "keyring", None)
    assert cc.garder_mot_de_passe("essai", "abc") is False
    assert cc.lire_mot_de_passe("essai") == "abc"
    cc.oublier_mot_de_passe("essai")
    assert cc.lire_mot_de_passe("essai") is None
