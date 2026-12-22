"""J7 : page Incidents contre le faux relais."""
import os, socket, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import client, config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402


def attendre(c, s=8):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c():
            return True
        time.sleep(0.01)
    return c()


def test_client_et_page(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    so = socket.socket(); so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]; so.close()
    srv = faux_relais.demarrer(port, "ok", duree=0.9)
    r = f"http://127.0.0.1:{port}"
    d = client.lire_incidents(r, faux_relais.JETON, 30)
    assert d["jours"] == 30 and [s["id"] for s in d["sites"]] == ["devis", "site", "orbit", "cloud"]
    assert d["sites"][3]["disponibilite"] is None and d["sites"][0]["incidents"][0]["cause"] == "panne"
    creer_application(["t"])
    f = Fenetre(dict(config.DEFAUTS, relais=r, jeton=faux_relais.JETON)); f.resize(1280, 800); f.show()
    assert attendre(lambda: f.a_jour())
    f.aller("incidents")
    p = f.pages["incidents"]
    assert attendre(lambda: len(p.cartes_sites) == 4 and len(p._lignes) == 2)
    assert "99," in p.cartes_sites["devis"].dispo.text() and p.cartes_sites["cloud"].dispo.text() == "—"
    assert "pas encore installé" in p.cartes_sites["cloud"].sous.text()
    if os.environ.get("CAPTURES_J7"):
        attendre(lambda: False, 1.5); f.grab().save(os.environ["CAPTURES_J7"])
    f.minuteur.stop(); f.close(); srv.shutdown()
