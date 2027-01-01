"""J22 lot B, n° 10 (01/01/2027) : Réglages › Connecteurs : une ligne par connecteur (Relais, Nextcloud WebDAV,
GitHub ; Shelly Cloud et API Tailscale « pas encore branché ») avec son état réel et son réglage ; la carte
« Connexion au relais » est déplacée (un seul exemplaire) ; aucun secret affiché ni pré-rempli.

Keyring factice, test WebDAV factice (aucun réseau). Échoue sur l'ancien code : pas de vue Connecteurs."""
import time

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QLabel, QLineEdit, QWidget

from conftest import attendre
from app3 import page_reglages as PR
from app3.etat import Etat
from app3.mise_a_jour import MiseAJour
from app3.ui import theme

JETON = "jeton-SECRET-de-test-" + "z" * 40
MDP = "mdp-SECRET-nextcloud-1234"


class FauxKeyring:
    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, v):
        self.d[(service, nom)] = v


def textes_visibles(page):
    """Tout texte montré par la page (libellés, champs, infobulles, textes dessinés)."""
    res = []
    for w in page.findChildren(QWidget):
        for attr in ("text", "toolTip", "placeholderText"):
            f = getattr(w, attr, None)
            if callable(f):
                try:
                    v = f()
                except TypeError:
                    continue
                if isinstance(v, str):
                    res.append(v)
        if hasattr(w, "_t") and isinstance(w._t, str):
            res.append(w._t)
    return res


@pytest.fixture(params=["pale", "vif"])
def reg(qapp, tmp_path, monkeypatch, request):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    theme.appliquer(qapp, request.param)
    kr = FauxKeyring()
    essais = []

    def tester(adresse, util, mdp):
        essais.append((adresse, util, mdp))
        return (mdp == MDP), ("joignable, identifiants acceptés" if mdp == MDP else "identifiants refusés (401)")
    e = Etat()
    e.connexion_changee("en_ligne", {})
    maj = MiseAJour(None, active=False, demarrer=False)
    p = PR.PageReglages({"relais": "http://127.0.0.1:8565", "jeton": JETON, "theme": request.param}, e, maj=maj,
                        registre=None, kr=kr, tester=tester)
    p.kr, p.essais, p.maj_ = kr, essais, maj
    p.resize(1300, 760)
    p.show()
    qapp.processEvents()
    yield p
    p.hide()
    p.deleteLater()
    qapp.processEvents()
    theme.appliquer(qapp, "pale")


def test_connexion_deplacee_pas_dupliquee(qapp, reg):
    assert reg.vue() == "general" and [b.texte for b in reg.sous.boutons.values()] == ["Général", "Connecteurs"]
    assert not reg.connexion.isVisible(), "Général : plus de carte « Connexion au relais »"
    champs = [w for w in reg.findChildren(QLineEdit) if w.text() == "http://127.0.0.1:8565"]
    assert champs == [reg.adresse], "un seul champ d'adresse du relais dans toute la page"
    reg.montrer_vue("connecteurs")
    assert reg.connecteurs.panneaux["relais"] is reg.connexion and reg.connexion.isVisible()
    assert not reg.defile.isVisible()
    noms = [l.nom.text() for l in reg.connecteurs.lignes.values()]
    assert noms == ["Relais Monitoring", "Nextcloud (WebDAV)", "GitHub", "Shelly Cloud", "API Tailscale"]
    rel = reg.connecteurs.lignes["relais"]
    assert rel.pastille.ton == "ok" and rel.etat.text().startswith("Connecté au relais")
    for cle in ("shelly", "tailscale"):
        l = reg.connecteurs.lignes[cle]
        assert l.etat.text() == "pas encore branché" and not l.bouton.isEnabled()
    reg.filtrer({"connecteur": "nextcloud"})
    assert reg.connecteurs.courant == "nextcloud" and reg.connecteurs.nextcloud.isVisible()


def test_etat_relais_suit_la_connexion(qapp, reg):
    reg.montrer_vue("connecteurs")
    reg.etat.connexion_changee("hors_ligne", {"message": "délai dépassé"})
    rel = reg.connecteurs.lignes["relais"]
    assert rel.pastille.ton == "danger" and "Hors ligne" in rel.etat.text()


def test_aucun_secret_affiche(qapp, reg):
    reg.montrer_vue("connecteurs")
    reg.jeton.setText("nouveau-" + JETON)
    recus = []
    reg.connexion_choisie.connect(lambda a, j: recus.append(j))
    reg._valider()
    assert recus == ["nouveau-" + JETON] and reg.jeton.text() == ""
    reg.connecteurs.choisir("nextcloud")
    nc = reg.connecteurs.nextcloud
    nc.adresse.setText("https://cloud.exemple.invalid")
    nc.utilisateur.setText("louis")
    nc.mdp.setText(MDP)
    nc.b_enregistrer.click()
    assert reg.kr.d[("Monitoring-cloud", "louis")] == MDP, "même entrée que la 2.0"
    assert nc.mdp.text() == "" and "enregistré" in nc.mdp.placeholderText()
    tout = "\n".join(textes_visibles(reg))
    assert JETON not in tout and MDP not in tout, "ni le jeton ni le mot de passe ne sont affichés"
    assert "mot de passe enregistré" in reg.connecteurs.lignes["nextcloud"].etat.text()
    # C7 : enregistré mais jamais testé -> point neutre (gris), jamais vert
    assert "pas encore testé" in reg.connecteurs.lignes["nextcloud"].etat.text()
    assert reg.connecteurs.lignes["nextcloud"].pastille.ton == "eteint"


def test_nextcloud_tester_dans_un_fil(qapp, reg):
    reg.montrer_vue("connecteurs")
    reg.connecteurs.choisir("nextcloud")
    nc = reg.connecteurs.nextcloud
    assert not nc.b_tester.isEnabled(), "rien à tester sans adresse ni mot de passe"
    nc.adresse.setText("https://cloud.exemple.invalid")
    nc.mdp.setText("mauvais")
    nc.b_enregistrer.click()
    assert nc.b_tester.isEnabled()
    nc.b_tester.click()
    nc.b_tester.click()                               # 2e clic pendant le test : ignoré
    assert attendre(qapp, lambda: not nc.en_test, 5)
    assert len(reg.essais) == 1 and reg.connecteurs.lignes["nextcloud"].pastille.ton == "danger"
    assert "identifiants refusés" in nc.message.text() and "mauvais" not in "\n".join(textes_visibles(reg))
    nc.mdp.setText(MDP)
    nc.b_enregistrer.click()
    nc.b_tester.click()
    assert attendre(qapp, lambda: not nc.en_test, 5)
    assert reg.connecteurs.lignes["nextcloud"].pastille.ton == "ok"
    assert "joignable" in reg.connecteurs.lignes["nextcloud"].etat.text()


def test_github_etat_de_la_mise_a_jour(qapp, reg):
    reg.montrer_vue("connecteurs")
    gh = reg.connecteurs.lignes["github"]
    assert "pas encore lu" in gh.etat.text()
    reg.maj_.info, reg.maj_.lu_a, reg.maj_.erreur = {"version": "3.2"}, time.time(), ""
    reg.maj_.change.emit()
    assert gh.pastille.ton == "ok" and "dernière version 3.2" in gh.etat.text()
    reg.maj_.erreur = "GitHub injoignable"
    reg.maj_.change.emit()
    assert gh.pastille.ton == "danger"


@pytest.mark.parametrize("largeur", [904, 1310])
def test_panneaux_a_la_meme_place(qapp, reg, largeur):
    reg.resize(largeur, 760)
    reg.montrer_vue("connecteurs")
    qapp.processEvents()
    places, lignes = {}, {}
    for cle in ("relais", "nextcloud", "github", "shelly", "tailscale"):
        reg.connecteurs.choisir(cle)
        for _ in range(3):
            qapp.processEvents()
        c = reg.connecteurs.panneaux[cle]
        places[cle] = (c.mapTo(reg, QPoint(0, 0)), c.size())
        lignes[cle] = [(l.mapTo(reg, QPoint(0, 0)), l.size()) for l in reg.connecteurs.lignes.values()]
    assert len(set(places.values())) == 1, places
    assert len({tuple(v) for v in lignes.values()}) == 1, "les lignes ne bougent pas d'un choix à l'autre"
