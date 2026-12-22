"""Lot P (0.9.8, 07/12/2026) : signature de l'appareil envoyée au relais et registre installations.log.

    cd ~/Projet/monitoring/working && PYTHONDONTWRITEBYTECODE=1 venv/bin/python -m pytest -q -p no:cacheprovider \
        tests_appli/test_lotP_signature.py

- en-têtes X-Monitoring-Appareil / -Version / -Utilisateur reçus par le faux relais sur TOUTES les routes
  (GET, POST, téléchargement du test de vitesse), filtrage des caractères, calcul une seule fois ;
- rien envoyé au cloud WebDAV ;
- MiseAJour.exe : ligne « installé … sur … le … » et « construction lancée sur … » dans installations.log, jamais
  bloquant ;
- syntaxe Python 3.9 des fichiers touchés (ast, feature_version).
"""
import ast
import os
import re
import socket
import sys
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))
sys.path.insert(0, str(ICI / "maj"))

import faux_relais  # noqa: E402
from app import VERSION, client  # noqa: E402
import logique  # noqa: E402  (working/maj)
import construction  # noqa: E402

JETON = faux_relais.JETON
A, V, U = "X-Monitoring-Appareil", "X-Monitoring-Version", "X-Monitoring-Utilisateur"


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def relais():
    port = port_libre()
    serveur = faux_relais.demarrer(port, "ok", duree=0.2)
    yield f"http://127.0.0.1:{port}", serveur
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def signature_fixe(monkeypatch):
    """Signature recalculée avec un environnement connu (COMPUTERNAME / USERNAME façon Windows)."""
    monkeypatch.setattr(client, "_signature", None)
    monkeypatch.setenv("COMPUTERNAME", "PC-FIXE")
    monkeypatch.setenv("USERNAME", "Louis")
    yield
    client._signature = None


def _dernieres(serveur, n=None):
    sig = serveur.monde.__dict__.get("signatures", [])
    return sig if n is None else sig[-n:]


# ---------------------------------------------------------------------------------------------- filtrage
def test_filtrer_nom():
    assert client.filtrer_nom("PC-FIXE") == "pc-fixe"
    assert client.filtrer_nom("Mon-PC") == "mon-pc"
    assert client.filtrer_nom("PC de Loüis\r\nX-Pirate: 1") == "pc-de-lo-is--x-pirate--1"
    assert client.filtrer_nom("a" * 100) == "a" * 64
    assert client.filtrer_nom("  ") == ""
    assert client.filtrer_nom(None) == ""
    assert client.filtrer_nom("serveur.local_1") == "serveur.local_1"


def test_filtrer_version():
    assert client.filtrer_version("1.2 (J10)") == "1.2 (J10)"
    assert client.filtrer_version("1.2 été") == "1.2 -t-"
    assert client.filtrer_version("1.0\r\nX-Pirate: 1") == "1.0--X-Pirate- 1"
    assert client.filtrer_version("1.2/rc:1") == "1.2-rc-1"
    assert client.filtrer_version("1.2+git_3") == "1.2+git_3"
    assert len(client.filtrer_version("9" * 100)) == 40
    assert re.fullmatch(r"[A-Za-z0-9 ._()+-]*", client.filtrer_version("ÀÉ\t\x00\u2028z,;/:\"'"))


def test_filtrer_version_acceptee_par_le_relais():
    """Correcteur lot P (C1) : ce que l'appli envoie passe toujours le filtre du relais (sinon version ignorée)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tension_servs"))
    try:
        import monitoring_appareils
    finally:
        sys.path.pop(0)
    for v in ("1.2/rc:1", "1.2, test", "1.2 béta", "1.2 (J10)", "0.9.7 (J10)", "ÀÉ 1.2\t\r\n"):
        f = client.filtrer_version(v)
        assert monitoring_appareils.version(f) == f, (v, f)


def test_calculer_signature_windows():
    sig = client.calculer_signature({"COMPUTERNAME": "PC-PORTABLE", "USERNAME": "Élève 12"}, hote="autre",
                                    version="0.9.8 (J10)")
    assert sig == {A: "pc-portable", V: "0.9.8 (J10)", U: "-l-ve-12".strip("-")}


def test_calculer_signature_sans_computername_ni_utilisateur():
    sig = client.calculer_signature({}, hote="Serveur-Debian.lan", version="0.9.8")
    assert sig == {A: "serveur-debian.lan", V: "0.9.8"}              # pas d'utilisateur : en-tête absent
    assert client.calculer_signature({}, hote="", version="")[A] == "inconnu"
    assert client.calculer_signature({}, hote="", version="")[V] == "inconnue"


def test_signature_calculee_une_fois(monkeypatch, signature_fixe):
    appels = []
    vraie = client.calculer_signature
    monkeypatch.setattr(client, "calculer_signature", lambda *a, **k: appels.append(1) or vraie(*a, **k))
    s1 = client.signature_appareil()
    s1["Authorization"] = "x"                                       # copie : l'original n'est pas touché
    s2 = client.signature_appareil()
    assert len(appels) == 1
    assert "Authorization" not in s2
    assert s2 == {A: "pc-fixe", V: client.filtrer_version(VERSION), U: "louis"}


# ---------------------------------------------------------------------------------------------- en-têtes reçus
def test_entetes_recus_get(relais, signature_fixe):
    url, serveur = relais
    client.lire_etat(url, JETON)
    s = _dernieres(serveur, 1)[0]
    assert s["chemin"] == "/v2/etat" and s["methode"] == "GET"
    assert s[A] == "pc-fixe" and s[U] == "louis" and s[V] == client.filtrer_version(VERSION)


def test_entetes_recus_toutes_routes(relais, signature_fixe):
    url, serveur = relais
    avant = len(_dernieres(serveur))
    client.lire_batterie(url, JETON, 6)
    client.lire_conso(url, JETON, 6)
    client.lire_journal(url, JETON, "devis", n=5)
    client.lire_incidents(url, JETON, 7)
    client.lire_historique(url, JETON, 7)
    client.lire_sauvegardes(url, JETON)
    client.envoyer_action(url, JETON, "orbit", "relancer")           # POST
    client.mesurer_vitesse(url, JETON, essais=1, ko_essai=16, ko_max=32, pause=0)   # _telecharger compris
    recues = _dernieres(serveur)[avant:]
    assert len(recues) >= 9
    assert any(r["methode"] == "POST" for r in recues)
    assert any(r["chemin"].startswith("/v2/vitesse?ko=16") for r in recues)
    for r in recues:
        assert (r[A], r[U], r[V]) == ("pc-fixe", "louis", client.filtrer_version(VERSION)), r


def test_entetes_meme_jeton_faux(relais, signature_fixe):
    """Un 401 n'empêche pas de savoir quel PC a essayé (le relais peut le journaliser)."""
    url, serveur = relais
    with pytest.raises(client.ErreurRelais):
        client.lire_etat(url, "faux-jeton")
    assert _dernieres(serveur, 1)[0][A] == "pc-fixe"


def test_utilisateur_absent_si_inconnu(relais, monkeypatch):
    url, serveur = relais
    monkeypatch.setattr(client, "_signature", None)
    monkeypatch.setenv("COMPUTERNAME", "PC-PORTABLE")
    monkeypatch.delenv("USERNAME", raising=False)
    try:
        client.lire_etat(url, JETON)
    finally:
        client._signature = None
    s = _dernieres(serveur, 1)[0]
    assert s[A] == "pc-portable" and s[U] is None


def test_rien_vers_le_cloud():
    """Le client WebDAV n'utilise pas la signature (aucun en-tête X-Monitoring- dans cloud_client.py)."""
    texte = (ICI / "app" / "cloud_client.py").read_text(encoding="utf-8")
    assert "X-Monitoring" not in texte and "signature_appareil" not in texte


# ---------------------------------------------------------------------------------------------- registre
def test_noter_registre(tmp_path):
    reg = tmp_path / "installations.log"
    assert logique.noter_registre(str(reg), "installé 0.9.8 (J10) sur pc-fixe", quand=0)
    assert logique.noter_registre(str(reg), "construction lancée sur pc-portable\r\nX")
    lignes = reg.read_bytes().decode("utf-8").split("\r\n")
    assert lignes[0].startswith("installé 0.9.8 (J10) sur pc-fixe le ") and lignes[0].count("/") == 2
    assert lignes[1].startswith("construction lancée sur pc-portable X le ")
    assert lignes[2] == ""


def test_noter_registre_jamais_bloquant(tmp_path):
    assert logique.noter_registre(str(tmp_path / "absent" / "installations.log"), "x") is False
    assert logique.noter_registre(str(tmp_path), "x") is False                         # dossier, pas fichier
    assert logique.noter_registre(None, "x") is False


def test_nom_machine():
    assert logique.nom_machine({"COMPUTERNAME": "PC-FIXE"}) == "pc-fixe"
    assert logique.nom_machine({}, hote="PC Élève") == "pc--l-ve"
    assert logique.nom_machine({}, hote="") == "inconnu"


def test_registre_du_partage(tmp_path):
    exe = tmp_path / "final" / "executable"
    (exe / "Monitoring").mkdir(parents=True)
    assert logique.registre_du_partage(str(exe / "Monitoring")) is None                # pas de 2_installer.cmd
    (exe / "2_installer.cmd").write_text("rem")
    assert logique.registre_du_partage(str(exe / "Monitoring")) == str(exe / "installations.log")
    assert logique.registre_du_partage(os.path.join(logique.PARTAGE, "Monitoring")) == \
        os.path.join(logique.PARTAGE, "installations.log")
    assert logique.registre_du_partage(None) is None


def test_preparer_passe_le_registre(monkeypatch, tmp_path):
    import types
    if "maj_monitoring" not in sys.modules:
        try:
            import tkinter  # noqa: F401
        except ImportError:                                 # tkinter absent de ce serveur (comme test_lotO_construction)
            faux = types.ModuleType("tkinter")
            faux.ttk = types.ModuleType("tkinter.ttk")
            monkeypatch.setitem(sys.modules, "tkinter", faux)
            monkeypatch.setitem(sys.modules, "tkinter.ttk", faux.ttk)
    import maj_monitoring
    exe = tmp_path / "executable"
    (exe / "Monitoring").mkdir(parents=True)
    (exe / "2_installer.cmd").write_text("rem")
    a = maj_monitoring.arguments(["--source", str(exe / "Monitoring"), "--cible", str(tmp_path / "cible"),
                                  "--journal", str(tmp_path / "maj.log")])
    travail, _, _ = maj_monitoring.preparer(a)
    assert travail.registre == str(exe / "installations.log")


class FauxSysteme(logique.Systeme):
    """Tout réussit tout de suite (pas de processus, pas de raccourci, pas de relance réelle)."""

    def pid_vivant(self, pid):
        return False

    def nom_present(self, nom=logique.NOM_EXE):
        return False

    def raccourcis(self, cible):
        return True, "faux"

    def lancer(self, exe, cwd):
        return None

    def demander_fermeture(self, pid):
        return True

    def retirer_demande(self):
        return None

    def fichier_libre(self, chemin):
        return True

    def dormir(self, s):
        return None


def _source(tmp_path, version="0.9.8 (J10)"):
    src = tmp_path / "partage" / "Monitoring"
    src.mkdir(parents=True)
    (src / logique.NOM_EXE).write_bytes(b"MZ")
    (src / "version.txt").write_text(version, encoding="utf-8")
    return src


def test_installation_note_le_registre(tmp_path):
    src = _source(tmp_path)
    reg = tmp_path / "partage" / "installations.log"
    m = logique.MiseAJour(str(src), str(tmp_path / "cible"), str(tmp_path / "anciennes"), systeme=FauxSysteme(),
                          registre=str(reg), machine="pc-fixe")
    assert m.executer() is True
    t = reg.read_text(encoding="utf-8")
    assert t.startswith("installé 0.9.8 (J10) sur pc-fixe le ")


def test_installation_reussit_si_registre_impossible(tmp_path):
    src = _source(tmp_path)
    evts = []
    m = logique.MiseAJour(str(src), str(tmp_path / "cible"), str(tmp_path / "anciennes"), systeme=FauxSysteme(),
                          rapporter=evts.append, registre=str(tmp_path / "nulle_part" / "x" / "installations.log"),
                          machine="pc-fixe")
    assert m.executer() is True
    assert evts[-1][0] == "fin"


def test_installation_sans_registre_n_ecrit_rien(tmp_path):
    src = _source(tmp_path)
    m = logique.MiseAJour(str(src), str(tmp_path / "cible"), str(tmp_path / "anciennes"), systeme=FauxSysteme())
    assert m.executer() is True
    assert not list(tmp_path.rglob("installations.log"))


def test_construction_note_le_registre(tmp_path, monkeypatch):
    """Enchainement (MiseAJour.exe --construire) : « construction lancée sur … » au début, puis « installé … »
    (faux partage et faux construire_exe.py du lot O)."""
    sys.path.insert(0, str(ICI / "tests_appli"))
    import test_lotO_construction as O
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LOCALAPPDATA"))
    e, fs, evts, racine, cible = O.monde(tmp_path, code="1.2", construite="0.9.7 (J10)", installee="0.9.7 (J10)")
    assert e.executer() is True, evts[-3:]
    lignes = (racine / "final" / "executable" / "installations.log").read_text(encoding="utf-8").splitlines()
    assert len(lignes) == 2
    assert lignes[0].startswith("construction lancée sur pc-fixe le ")
    assert lignes[1].startswith("installé 1.2 sur pc-fixe le ")


def test_construction_reussit_si_registre_impossible(tmp_path, monkeypatch):
    sys.path.insert(0, str(ICI / "tests_appli"))
    import test_lotO_construction as O
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LOCALAPPDATA"))
    e, fs, evts, racine, cible = O.monde(tmp_path, code="1.2")
    (racine / "final" / "executable" / "installations.log").mkdir()      # écriture impossible (c'est un dossier)
    assert e.executer() is True
    assert evts[-1][0] == "fin"


# ---------------------------------------------------------------------------------------------- Python 3.9
@pytest.mark.parametrize("fichier", ["app/client.py", "maj/logique.py", "maj/construction.py",
                                     "maj/maj_monitoring.py", "faux_relais/faux_relais.py"])
def test_syntaxe_python39(fichier):
    source = (ICI / fichier).read_text(encoding="utf-8")
    arbre = ast.parse(source, filename=fichier, feature_version=(3, 9))
    for n in ast.walk(arbre):
        ann = getattr(n, "annotation", None) or getattr(n, "returns", None)
        if ann is not None:
            assert not any(isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr) for x in ast.walk(ann)), \
                f"{fichier}:{n.lineno} annotation « | » (Python 3.10+)"


# ---------------------------------------------------------------------------------------------- nouvelle numérotation
# Louis (07/12/2026) : la 0.9.7 installée compte comme « 1.1 » ; ce lot sort en « 1.2 » (sans « (J10) »), puis
# 1.3… 1.9 → 2.0. Les comparaisons (appli et MiseAJour.exe) ne supposent ni suffixe « (Jn) » ni trois numéros.
@pytest.mark.parametrize("nouvelle, ancienne", [("1.2", "0.9.7 (J10)"), ("2.0", "1.9"), ("1.2", "1.1"),
                                                ("1.3", "1.2"), ("1.2", "0.9.8 (J10)")])
def test_numerotation_plus_recente(nouvelle, ancienne):
    from app import mise_a_jour
    assert mise_a_jour.version_plus_recente(nouvelle, ancienne)
    assert not mise_a_jour.version_plus_recente(ancienne, nouvelle)
    assert construction.plus_recente(nouvelle, ancienne)
    assert not construction.plus_recente(ancienne, nouvelle)


def test_numerotation_decisions():
    from app import mise_a_jour
    assert mise_a_jour.etat_versions("0.9.7 (J10)", "1.2", locale="0.9.7 (J10)") == ("1.2", True)
    assert mise_a_jour.etat_versions("1.2", "1.2", locale="0.9.7 (J10)") == ("1.2", False)
    assert mise_a_jour.etat_versions("1.2", "1.2", locale="1.2") == (None, False)
    assert construction.decider("0.9.7 (J10)", "0.9.7 (J10)", "1.2") == "construire"
    assert construction.decider("0.9.7 (J10)", "1.2", "1.2") == "installer"
    assert construction.decider("1.9", "1.9", "2.0") == "construire"
    assert construction.decider("1.2", "1.2", "1.2") == "rien"


def test_version_12_en_entete():
    sig = client.calculer_signature({"COMPUTERNAME": "PC-FIXE"}, version="1.2")
    assert sig[V] == "1.2"
    assert mise_a_jour_lire('VERSION = "1.2"\n') == "1.2"


def mise_a_jour_lire(texte):
    from app import mise_a_jour
    return mise_a_jour.lire_version_code(texte)
