"""J5 : reprise du jeton de tension_servs (relais.json) dans l'écran de premier lancement."""
import json, os, sys
from pathlib import Path
import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config  # noqa: E402


def test_lire_et_chercher(tmp_path):
    (tmp_path / "Desktop" / "tension_servs").mkdir(parents=True)
    f = tmp_path / "Desktop" / "tension_servs" / "relais.json"
    f.write_text(json.dumps({"adresse": "http://100.64.0.10:8095", "jeton": "abc123"}), encoding="utf-8-sig")
    assert config.lire_relais_json(f) == {"adresse": "http://100.64.0.10:8095", "jeton": "abc123"}
    chemin, d = config.chercher_relais_json([tmp_path / "x.json", f])
    assert chemin == str(f) and d["jeton"] == "abc123"


def test_illisible_ou_sans_jeton(tmp_path):
    (tmp_path / "a.json").write_text("{pas du json")
    (tmp_path / "b.json").write_text(json.dumps({"adresse": "x"}))
    assert config.lire_relais_json(tmp_path / "a.json") is None
    assert config.lire_relais_json(tmp_path / "b.json") is None
    assert config.chercher_relais_json([tmp_path / "a.json", tmp_path / "b.json"]) == (None, None)


def test_bouton_remplit_les_champs(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path / "conf"))
    from app.fenetre import EcranPremier, creer_application
    creer_application(["t"])
    f = tmp_path / "relais.json"
    f.write_text(json.dumps({"adresse": "http://1.2.3.4:8095", "jeton": "secret-de-test"}))
    e = EcranPremier()
    e.preparer(dict(config.DEFAUTS), True)
    e.reprendre_jeton(str(f))
    # 03/12/2026 : seul le jeton est repris ; l'adresse (ancienne, serveur Windows) est ignorée et signalée
    assert e.relais.text() == config.DEFAUTS["relais"] and e.jeton.text() == "secret-de-test"
    assert "secret" not in e.info_reprise.text() and "Jeton repris de" in e.info_reprise.text()
    assert "1.2.3.4" in e.info_reprise.text()
    e.relais.setText("")
    e.reprendre_jeton(str(f))                                     # champ vide : l'adresse du fichier sert
    assert e.relais.text() == "http://1.2.3.4:8095"
    assert not (tmp_path / "conf" / "config.json").exists()      # rien d'écrit avant « Se connecter »
