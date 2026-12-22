"""Bloc-notes (18/12/2026) : POST /v2/note (client.envoyer_note) et page « Bloc-notes » (app/bloc_notes.py), contre le
faux relais (faux_relais/faux_notes.py, fichier de notes d'ESSAI). Aucune donnée réelle, jeton de test."""
import json
import os
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MONITORING_NOTES_ESSAI", os.path.join(tempfile.mkdtemp(prefix="notes_essai_"), "notes.txt"))
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_notes  # noqa: E402
import faux_relais  # noqa: E402
from app import bloc_notes as BN, client, config, theme  # noqa: E402
from app.fenetre import PAGES, Fenetre, creer_application  # noqa: E402


def attendre(c, s=8):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c():
            return True
        time.sleep(0.01)
    return c()


def port_libre():
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    port = so.getsockname()[1]
    so.close()
    return port


@pytest.fixture(scope="module")
def relais():
    srv = faux_relais.demarrer(port_libre(), "ok")
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(autouse=True)
def remise_a_zero(relais):
    faux_notes.changer("reinitialiser")
    yield
    faux_notes.changer("reinitialiser")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or creer_application(["test"])


class Cnx:
    def __init__(self, relais, jeton=None):
        self.relais, self.jeton = relais, faux_relais.JETON if jeton is None else jeton


def mode(relais, nom):
    urllib.request.urlopen(urllib.request.Request(f"{relais}/_note/{nom}", data=b"", method="POST"), timeout=5).read()


def post_brut(relais, corps, jeton=None):
    donnees = corps if isinstance(corps, bytes) else json.dumps(corps).encode()
    req = urllib.request.Request(f"{relais}/v2/note", data=donnees, method="POST",
                                 headers={"Authorization": f"Bearer {jeton or faux_relais.JETON}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# ---------------------------------------------------------------------------------------------- faux relais = contrat
def test_faux_relais_suit_le_contrat(relais):
    code, rep = post_brut(relais, {"texte": "première note\nsur deux lignes"})
    assert code == 200 and rep["ok"] is True and rep["horodatage"] and isinstance(rep["taille"], int)
    assert "première note\nsur deux lignes" in Path(faux_notes.FICHIER).read_text(encoding="utf-8")
    assert post_brut(relais, {"texte": "   "}) == (400, {"erreur": "Note vide"})
    assert post_brut(relais, b"pas du json") == (400, {"erreur": "Demande illisible (JSON UTF-8 attendu)"})
    assert post_brut(relais, {"texte": "x" * 8001}) == (413, {"erreur": "Note trop longue (8000 caractères au plus)"})
    assert post_brut(relais, {"texte": "x" * 8001})[0] == 413
    assert post_brut(relais, {"texte": "x" * 8000})[0] == 200
    assert post_brut(relais, {"texte": "a"}, jeton="faux")[0] == 401
    mode(relais, "trop")
    assert post_brut(relais, {"texte": "a"})[0] == 429
    mode(relais, "ecriture")
    assert post_brut(relais, {"texte": "a"}) == (500, {"erreur": "Écriture impossible"})


def test_faux_relais_limite_le_nombre_de_notes(relais):
    codes = [post_brut(relais, {"texte": f"n{i}"})[0] for i in range(faux_notes.LIMITE + 1)]
    assert codes[:-1] == [200] * faux_notes.LIMITE and codes[-1] == 429


# ---------------------------------------------------------------------------------------------- client
def test_client_envoie_la_note_avec_la_signature(relais):
    rep = client.envoyer_note(relais, faux_relais.JETON, "Penser à la batterie")
    assert rep["ok"] is True and rep["horodatage"] and rep["taille"] > 0
    assert faux_notes.notes()[-1]["texte"] == "Penser à la batterie"
    assert faux_notes.notes()[-1]["appareil"]                 # X-Monitoring-Appareil envoyé comme partout


@pytest.mark.parametrize("texte,genre", [("", "vide"), ("  \n ", "vide"), ("x" * 8001, "trop_long")])
def test_client_refuse_sans_appeler_le_relais(relais, texte, genre):
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_note(relais, faux_relais.JETON, texte)
    assert e.value.genre == genre and faux_notes.notes() == []


def test_client_traduit_les_codes(relais, monkeypatch):
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_note(relais, "jeton-faux", "a")
    assert e.value.genre == "jeton" and e.value.code == 401
    monkeypatch.setattr(client, "NOTE_MAX", 10 ** 6)          # pour atteindre le 413 du relais
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_note(relais, faux_relais.JETON, "x" * 8001)
    assert e.value.genre == "trop_long" and e.value.code == 413
    monkeypatch.undo()
    mode(relais, "trop")
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_note(relais, faux_relais.JETON, "a")
    assert e.value.genre == "trop_de_notes" and e.value.code == 429
    mode(relais, "ecriture")
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_note(relais, faux_relais.JETON, "a")
    assert e.value.genre == "ecriture" and e.value.code == 500
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_note(f"http://127.0.0.1:{port_libre()}", faux_relais.JETON, "a", delai=2)
    assert e.value.genre == "hors_ligne"


# ---------------------------------------------------------------------------------------------- page
@pytest.fixture
def page(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    theme.choisir("sombre")
    p = BN.PageBlocNotes(Cnx(relais), dict(config.DEFAUTS))
    p.resize(1000, 640)
    p.show()
    attendre(lambda: False, 0.05)
    yield p
    p.close()
    p.deleteLater()


def test_page_vide_bouton_desactive(page):
    assert page.zone.toPlainText() == "" and not page.b_envoyer.isEnabled()
    assert page.compteur.text() == "0 / 8000"
    page.zone.setPlainText("   \n")
    assert not page.b_envoyer.isEnabled()
    page.zone.setPlainText("Bonjour")
    assert page.b_envoyer.isEnabled() and page.compteur.text() == "7 / 8000"


def test_envoi_vide_la_zone_et_confirme(page):
    page.zone.setPlainText("Note de test\nligne 2")
    QTest.mouseClick(page.b_envoyer, Qt.MouseButton.LeftButton)
    assert attendre(lambda: not page.envoi_en_cours, 8)
    assert page.zone.toPlainText() == "" and not page.b_envoyer.isEnabled()
    assert page.message.text() == f"Envoyé à {datetime.now():%H:%M}" or page.message.text().startswith("Envoyé à ")
    assert page.message.property("ton") == "ok"
    assert faux_notes.notes()[-1]["texte"] == "Note de test\nligne 2"
    page.zone.setPlainText("suite")                          # écrire une autre note efface « Envoyé à »
    assert page.message.text() == ""


def test_ctrl_entree_envoie_entree_seule_non(page):
    page.zone.setFocus()
    QTest.keyClicks(page.zone, "abc")
    QTest.keyClick(page.zone, Qt.Key.Key_Return)
    assert page.zone.toPlainText() == "abc\n" and faux_notes.notes() == []
    QTest.keyClick(page.zone, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert attendre(lambda: faux_notes.notes() and not page.envoi_en_cours, 8)
    assert faux_notes.notes()[-1]["texte"] == "abc\n" and page.zone.toPlainText() == ""
    QTest.keyClicks(page.zone, "x")
    QTest.keyClick(page.zone, Qt.Key.Key_Enter, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.KeypadModifier)
    assert attendre(lambda: len(faux_notes.notes()) == 2 and not page.envoi_en_cours, 8)


def test_envoi_en_arriere_plan_sans_figer(page, monkeypatch):
    lent = []

    def envoyer_lent(relais, jeton, texte, delai=8):
        time.sleep(0.6)
        lent.append(texte)
        return {"ok": True, "horodatage": "2026-12-18T10:00:00", "taille": 10}

    monkeypatch.setattr(client, "envoyer_note", envoyer_lent)
    page.zone.setPlainText("lent")
    t0 = time.perf_counter()
    page.envoyer()
    assert time.perf_counter() - t0 < 0.1                    # la fenêtre ne fige pas
    assert page.envoi_en_cours and not page.b_envoyer.isEnabled() and page.zone.isReadOnly()
    assert page.b_envoyer.text() == "Envoi…"
    page.envoyer()                                            # double envoi ignoré
    assert attendre(lambda: not page.envoi_en_cours, 5)
    assert lent == ["lent"] and page.zone.toPlainText() == "" and not page.zone.isReadOnly()


@pytest.mark.parametrize("reglage,attendu", [("jeton", "Jeton refusé"), ("hors_ligne", "Pas de connexion"),
                                             ("trop", "Trop de notes"), ("ecriture", "pas pu écrire")])
def test_erreur_garde_le_texte(page, relais, reglage, attendu):
    if reglage == "jeton":
        page.cnx.jeton = "jeton-faux"
    elif reglage == "hors_ligne":
        page.cnx.relais = f"http://127.0.0.1:{port_libre()}"
    else:
        mode(relais, reglage)
    page.zone.setPlainText("à garder")
    page.envoyer()
    assert attendre(lambda: not page.envoi_en_cours, 12)
    assert page.zone.toPlainText() == "à garder" and page.b_envoyer.isEnabled()
    assert attendu in page.message.text() and page.message.property("ton") == "panne"


def test_trop_long_bloque_l_envoi(page):
    page.zone.setPlainText("x" * 8001)
    assert not page.b_envoyer.isEnabled() and page.compteur.text() == "8001 / 8000"
    assert "Trop long" in page.message.text() and page.compteur.property("ton") == "panne"
    page.envoyer()
    assert not page.envoi_en_cours and faux_notes.notes() == []
    page.zone.setPlainText("x" * 8000)
    assert page.b_envoyer.isEnabled() and page.message.text() == ""


def test_relais_pas_regle(page):
    page.cnx.jeton = ""
    page.zone.setPlainText("a")
    page.envoyer()
    assert not page.envoi_en_cours and "Relais pas encore réglé" in page.message.text()


def test_brouillon_garde_et_rendu(page, app):
    page.zone.setPlainText("brouillon non envoyé")
    assert attendre(lambda: config.lire().get("brouillon_note") == "brouillon non envoyé", 3)   # minuteur 0,8 s
    conf = config.lire()
    assert conf["relais"] == config.DEFAUTS["relais"]        # le reste des réglages est gardé
    p2 = BN.PageBlocNotes(page.cnx, conf)
    assert p2.zone.toPlainText() == "brouillon non envoyé" and p2.b_envoyer.isEnabled()
    p2.deleteLater()
    page.zone.setPlainText("dernier mot")
    app.aboutToQuit.emit()                                    # « Quitter » depuis l'icône : brouillon écrit tout de suite
    assert config.lire()["brouillon_note"] == "dernier mot"
    page.envoyer()
    assert attendre(lambda: not page.envoi_en_cours, 8)
    assert config.lire()["brouillon_note"] == ""             # envoyé : plus de brouillon


def test_onglet_bloc_notes_dans_la_fenetre(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    assert ("notes", "Bloc-notes", "crayon") in PAGES and PAGES[-1][0] == "parametres"
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON, theme="clair"))
    f.resize(1000, 700)
    f.show()
    assert attendre(f.a_jour, 10)
    p = f.pages["notes"]
    assert isinstance(p, BN.PageBlocNotes) and "notes" in f.nav.elements
    f.aller("notes")
    assert attendre(lambda: f.pile.currentWidget() is p, 3)
    assert f.titre.text() == "Bloc-notes"
    # barre latérale : le dernier onglet ne touche pas les boutons du bas, même à 960 × 640
    for taille in ((1000, 700), (960, 640)):
        f.resize(*taille)
        attendre(lambda: False, 0.2)
        # 1.6 : Paramètres est un bouton rond du bas ; le dernier menu est « Outils », même tout déroulé
        f.nav._ouvrir(set(f.nav.groupes), animer=False)
        dernier = max((x.geometry() for x in (*f.nav.groupes.values(), *f.nav.elements.values())
                       if x is not f.nav.b_reglages and not x.isHidden()), key=lambda g: g.bottom())
        assert dernier.bottom() < f.nav.b_theme.geometry().top(), taille
    p.zone.setPlainText("depuis la fenêtre")
    p.envoyer()
    assert attendre(lambda: not p.envoi_en_cours, 8)
    assert faux_notes.notes()[-1]["texte"] == "depuis la fenêtre" and p.message.text().startswith("Envoyé à ")
    f.close()


def test_messages_clairs_pour_chaque_erreur():
    E = client.ErreurRelais
    assert "relais pas à jour" in BN.message_erreur(E("introuvable", "x", 404))      # relais pas encore mis à jour
    assert "Pas de connexion" in BN.message_erreur(E("delai", "x"))
    assert "8000" in BN.message_erreur(E("trop_long", "x", 413))
    assert BN.message_erreur(E("autre", "Envoi impossible (OSError).")) == "Envoi impossible (OSError)."
