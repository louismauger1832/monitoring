"""1.6 (22/12/2026) : mise à jour depuis GitHub par update.xml (faux dépôt local, aucun appel à Internet)."""
import hashlib
import http.server
import io
import json
import os
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import VERSION, adresses, config, maj_github as G, mise_a_jour as M  # noqa: E402


def zip_de(version, extra=(), sans=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nom, contenu in (("MiseAJour.exe", "maj"), ("Monitoring/Monitoring.exe", "appli"),
                             ("Monitoring/_internal/x.dll", "x" * 5000), ("Monitoring/version.txt", version + "\r\n"),
                             *extra):
            if nom not in sans:
                z.writestr(nom, contenu)
    return b.getvalue()


def xml_de(version, url, contenu, sha=None, taille=None, points=("Tuiles", "Moins d'onglets")):
    return (f"<?xml version='1.0' encoding='utf-8'?><monitoring><version>{version}</version><date>2026-12-23</date>"
            f'<fichier url="{url}" taille="{taille or len(contenu)}" sha256="{sha or hashlib.sha256(contenu).hexdigest()}"/>'
            "<nouveautes>" + "".join(f"<point>{p}</point>" for p in points) + "</nouveautes></monitoring>").encode()


@pytest.fixture
def depot(monkeypatch):
    fichiers = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            c = fichiers.get(self.path)
            self.send_response(200 if c is not None else 404)
            self.end_headers()
            self.wfile.write(c or b"")

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_address[1]}"
    monkeypatch.setattr(G, "DEPOT", base)
    monkeypatch.setattr(G.lire, "__defaults__", (base + "/u.xml", 5, base))

    def publier(version, contenu=None, **k):
        contenu = zip_de(version) if contenu is None else contenu
        chemin = f"/releases/download/v{version}/Monitoring-{version}.zip"
        fichiers[chemin] = contenu
        fichiers["/u.xml"] = xml_de(version, base + chemin, contenu, **k)
    publier.base, publier.fichiers = base, fichiers
    yield publier
    s.shutdown()


def test_lire_telecharger_verifier(depot, tmp_path):
    depot("9.1")
    info = G.lire()
    assert info["version"] == "9.1" and info["nouveautes"] == ["Tuiles", "Moins d'onglets"]
    vus = []
    base = G.telecharger(info, str(tmp_path / "g"), vus.append)
    assert G.complet(base, "9.1") and vus[-1] == 1.0
    assert sorted(os.listdir(tmp_path / "g")) == ["9.1"]                   # ni .zip ni .part laissés
    depot.fichiers.clear()
    assert G.telecharger(info, str(tmp_path / "g")) == base                # déjà là : pas retéléchargé


@pytest.mark.parametrize("cas", ["sha", "court", "long", "incomplet", "sortie", "etranger", "autre_version"])
def test_fichier_refuse_rien_de_pose(depot, tmp_path, cas):
    z = zip_de("9.1")
    if cas == "sha":
        depot("9.1", z, sha="0" * 64)
    elif cas == "court":
        depot("9.1", z, taille=len(z) + 10)
    elif cas == "long":
        depot("9.1", z, taille=len(z) - 10)
    elif cas == "incomplet":
        depot("9.1", zip_de("9.1", sans=("MiseAJour.exe",)))
    elif cas == "sortie":
        depot("9.1", zip_de("9.1", extra=(("Monitoring/../../mal.txt", "x"),)))
    elif cas == "etranger":
        depot("9.1", zip_de("9.1", extra=(("autre.exe", "x"),)))
    else:
        depot("9.1", zip_de("9.0"))
    with pytest.raises(G.ErreurGithub):
        G.telecharger(G.lire(), str(tmp_path / "g"))
    assert not G.complet(str(tmp_path / "g" / "9.1"), "9.1") and not (tmp_path / "mal.txt").exists()
    assert not [n for n in os.listdir(tmp_path / "g") if n.endswith(".zip")]


def test_xml_refuse():
    d = "https://github.com/x/y"
    z = b"abc"
    bon = f"{d}/releases/download/v9.1/Monitoring-9.1.zip"
    assert G.analyser(xml_de("9.1", bon, z), d)["taille"] == 3
    for brut in (b"", b"pas du xml", b"<monitoring/>", xml_de("9.1", "https://ailleurs.example/a.zip", z),
                 xml_de("9.1", bon.replace("https", "http"), z), xml_de("../9", bon, z), xml_de("9.1", bon, z, sha="abc"),
                 b'<!DOCTYPE a [<!ENTITY b "c">]>' + xml_de("9.1", bon, z), b" " * (G.XML_MAX + 1)):
        with pytest.raises(G.ErreurGithub):
            G.analyser(brut, d)
    assert G.URL_XML.startswith("https://github.com/")


def test_pas_de_version_publiee_ou_pas_internet(depot, monkeypatch):
    with pytest.raises(G.ErreurGithub, match="Aucune version"):
        G.lire()
    with pytest.raises(G.ErreurGithub, match="injoignable"):
        G.lire("http://127.0.0.1:1/u.xml", 2)


def test_choix_partage_ou_github(depot, tmp_path):
    f, c = tmp_path / "version.txt", tmp_path / "w" / "app" / "__init__.py"
    c.parent.mkdir(parents=True)
    m = M.MiseAJour(fichier=str(f), code=str(c), active=False, url_github=depot.base + "/u.xml")
    vus = []
    m.disponible.connect(vus.append)

    def etat(construite, code, github):
        f.write_text(construite)
        c.write_text(f'VERSION = "{code}"\n')
        depot(github)
        m.lire_github()
        m.choisir_source()
        return m.version, m.a_construire, m.depuis_github
    assert etat(VERSION, "9.1", VERSION) == ("9.1", True, False)           # GitHub pas encore à jour : construire
    assert etat(VERSION, "9.1", "9.1") == ("9.1", False, True)             # publiée : plus rien à construire
    assert etat("9.2", "9.2", "9.1") == ("9.2", False, False)              # partage plus récent
    assert vus == ["9.1", "9.1", "9.2"]


def test_installation_lance_le_maj_du_zip(depot, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    depot("9.1")
    lances = []

    class P:
        def __init__(self, cmd, **k):
            lances.append(cmd)
    monkeypatch.setattr(M.subprocess, "Popen", P)
    m = M.MiseAJour(fichier=str(tmp_path / "rien"), code=str(tmp_path / "rien.py"), active=False,
                    url_github=depot.base + "/u.xml")
    m.lire_github()
    m.choisir_source()
    assert m.installer() is True
    cmd = lances[0]
    source = Path(cmd[cmd.index("--source") + 1])
    assert source == tmp_path / "Monitoring" / "maj" / "github" / "9.1" / "Monitoring"
    assert (source / "Monitoring.exe").is_file() and "--construire" not in cmd and "--racine" not in cmd
    assert cmd[cmd.index("--nouvelle") + 1] == "9.1"
    # zip abîmé : rien n'est lancé, la raison est claire
    depot("9.2", zip_de("9.2"), sha="0" * 64)
    m.lire_github()
    m.choisir_source()
    assert m.installer() is False and "rien n'est installé" in m.raison and len(lances) == 1


def test_menage(tmp_path):
    for n in ("1.4", "9.9", "9.9.part", "autre"):
        (tmp_path / n).mkdir()
    (tmp_path / "1.4.zip").write_text("x")
    G.menage(str(tmp_path), M.version_plus_recente)
    assert sorted(os.listdir(tmp_path)) == ["9.9", "autre"]


def test_adresses_suivent_le_relais_du_pc(tmp_path, monkeypatch):
    conf = {"relais": "http://10.1.2.3:8095"}
    assert adresses.hote(conf) == "10.1.2.3"
    assert adresses.racine_partage(conf) == r"\\10.1.2.3\Projet\monitoring"
    m = M.MiseAJour(active=False, conf=conf)
    assert m.fichier.startswith(r"\\10.1.2.3\Projet") and m.code.startswith(r"\\10.1.2.3\Projet")
    from app import agents, terminal_ssh
    assert agents.adresse_tableau(conf) == "http://10.1.2.3:8489/"
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    config.ecrire(dict(conf, jeton="j" * 20))
    assert terminal_ssh.SessionSSH().hote == "10.1.2.3"
    config.ancrer(config.lire())                                            # adresses manquantes : écrites une fois
    brut = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert brut["relais"] == conf["relais"]
    if not config.est_exemple(config.DEFAUTS["cloud"]):                     # (copie publiée : rien à ancrer)
        assert brut["cloud"] == config.DEFAUTS["cloud"]
    cmd = M.commande_maj("x.exe", "9.1", 5, source=r"\\10.1.2.3\Projet\monitoring\final\executable\Monitoring", construire=True)
    assert cmd[cmd.index("--racine") + 1] == r"\\10.1.2.3\Projet\monitoring"


def test_section_parametres(depot, tmp_path, monkeypatch):
    from app.fenetre import Fenetre, creer_application
    creer_application(["t"])
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, relais="http://127.0.0.1:1", jeton="j" * 20))
    f.maj_auto.url_github = depot.base + "/u.xml"
    p = f.pages["parametres"]

    def attendre(c):
        fin = time.time() + 6
        while time.time() < fin and not c():
            QApplication.processEvents()
            time.sleep(.01)
        return c()
    depot("9.1")
    p.b_github.click()
    assert attendre(lambda: "9.1 disponible" in p.maj_etat.text()) and "Tuiles" in p.maj_points.text()
    assert "9.1 disponible" in p.s_maj.volet.entete.resume.text()
    depot(VERSION)
    p.b_github.click()
    assert attendre(lambda: "dernière version publiée" in p.maj_etat.text()) and p.maj_points.isHidden()
    depot.fichiers.clear()
    p.b_github.click()
    assert attendre(lambda: "Aucune version" in p.maj_etat.text()) and p.b_github.isEnabled()
    f.maj_auto.progres.emit(.42)
    assert "42 %" in p.maj_etat.text() and "42 %" in f.b_maj.text()
    f.zone_notif.quitter_vraiment = True
    f.close()


# ------------------------------------------------------------------------------------------ corrections du relecteur
def test_bouton_github_n_attend_pas_le_partage(depot, tmp_path, monkeypatch):
    """Hors Tailscale : le partage met longtemps à répondre ; le clic installe quand même la version de GitHub."""
    depot("9.1")
    m = M.MiseAJour(fichier=str(tmp_path / "rien"), code=str(tmp_path / "rien.py"), active=True, url_github=depot.base + "/u.xml",
                    demande=str(tmp_path / "d"))
    monkeypatch.setattr(m, "lire_etat", lambda: (time.sleep(3), ("9.2", True))[1])
    lus, appels, fin = [], [], []
    monkeypatch.setattr(m, "installer_github", lambda: appels.append(m.version) or True)
    m.github_lu.connect(lambda i, e: lus.append(i))
    m.lance.connect(fin.append)
    m.verifier_github()
    limite = time.time() + 2
    while not lus and time.time() < limite:
        QApplication.processEvents()
        time.sleep(.01)
    m.installer_en_fond(github=True)
    limite = time.time() + 5
    while time.time() < limite and not (fin and time.time() > limite - 1.5):
        QApplication.processEvents()
        time.sleep(.01)
    assert appels == ["9.1"] and fin == [True]
    assert (m.version, m.a_construire, m.depuis_github) == ("9.1", False, True)      # le partage n'a rien changé après


def test_reponse_absurde_ou_erreur_imprevue_ne_bloque_rien(tmp_path, monkeypatch):
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(2)

    def portail():
        c, _ = s.accept()
        c.recv(4096)
        c.sendall(b"n'importe quoi\r\n\r\n")
        c.close()
    threading.Thread(target=portail, daemon=True).start()
    with pytest.raises(G.ErreurGithub, match="injoignable"):
        G.lire(f"http://127.0.0.1:{s.getsockname()[1]}/u.xml", 5)
    s.close()
    m = M.MiseAJour(fichier=str(tmp_path / "rien"), code=str(tmp_path / "rien.py"), active=False)
    recus = []
    m.github_lu.connect(lambda i, e: recus.append((i, e)))
    m.lance.connect(recus.append)

    def boum(*a, **k):
        raise KeyError("imprévu")
    monkeypatch.setattr(M.maj_github, "lire", boum)
    m.lire_github()
    monkeypatch.setattr(m, "installer", boum)
    m.installer_en_fond()
    limite = time.time() + 4
    while len(recus) < 2 and time.time() < limite:
        QApplication.processEvents()
        time.sleep(.01)
    assert recus[0][0] is None and "impossible" in recus[0][1] and recus[1] is False
    assert not m.occupe and "imprévue" in m.raison


def test_version_publiee_n_ecrit_jamais_ses_adresses_d_exemple(tmp_path, monkeypatch):
    from app import agents
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    monkeypatch.setattr(config, "DEFAUTS", dict(config.DEFAUTS, relais="http://100.64.0.10:8095",
                                                cloud="https://cloud.tailnet-exemple.ts.net",
                                                tableau_agents="http://100.64.0.10:8489/"))
    (tmp_path / "config.json").write_text(json.dumps({"relais": "http://100.1.2.3:8095", "jeton": "j" * 20}))
    conf = config.lire()
    assert agents.adresse_tableau(conf) == "http://100.1.2.3:8489/"
    config.ancrer(conf)
    config.ecrire(conf)
    brut = (tmp_path / "config.json").read_text(encoding="utf-8")
    assert "exemple" not in brut and "100.64.0.10" not in brut and "100.1.2.3" in brut
    vraies = {"relais": "http://100.1.2.3:8095", "jeton": "j", "cloud": "https://cloud.vrai.example", "tableau_agents": "http://h:1/"}
    config.ecrire(vraies)
    assert config.lire()["cloud"] == vraies["cloud"] and agents.adresse_tableau(config.lire()) == "http://h:1/"


def test_filtre_des_exemples_ne_touche_que_cloud_et_tableau(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    for relais in ("http://100.64.0.10:8095", "http://100.64.0.10.lan:8095"):
        conf = dict(config.DEFAUTS, relais=relais, jeton="j", brouillon_note="voir 100.64.0.10 et tailnet-exemple",
                    coffre_libelles="tailnet-exemple", cloud="https://cloud.tailnet-exemple.ts.net",
                    tableau_agents="http://100.64.0.10:8489/")
        config.ecrire(conf)
        lu, brut = config.lire(), json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
        assert all(lu[k] == conf[k] for k in ("relais", "brouillon_note", "coffre_libelles"))
        assert "cloud" not in brut and "tableau_agents" not in brut
    assert not config.est_exemple("http://100.64.0.10.lan:8489/")
