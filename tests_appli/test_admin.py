"""Page Admin (J8 lot 2) hors écran : terminal ssh contre le FAUX serveur ssh local (tests_appli/faux_ssh.py,
127.0.0.1:2299x, clé d'hôte et mot de passe d'essai) et coffre des jetons avec un keyring FACTICE.
Jamais le vrai serveur, jamais un vrai mot de passe, jamais le vrai Gestionnaire d'identification."""
import json
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_ssh  # noqa: E402
from app import admin, coffre as cf, config, terminal_ssh as ts, theme  # noqa: E402
from app.fenetre import creer_application  # noqa: E402


class FauxKeyring:
    """Keyring factice (en mémoire) : le vrai Gestionnaire d'identification n'est jamais touché."""

    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, valeur):
        self.d[(service, nom)] = valeur

    def delete_password(self, service, nom):
        if (service, nom) not in self.d:
            raise KeyError(nom)
        del self.d[(service, nom)]


def attendre(cond, max_s=8.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    QApplication.processEvents()
    return cond()


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(scope="module")
def serveur():
    port, cle_hote, etat, arreter = faux_ssh.demarrer()
    yield port, cle_hote, etat
    arreter()


@pytest.fixture
def monde(app, tmp_path, monkeypatch, serveur):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path / "conf"))
    monkeypatch.setattr(ts, "keyring", None)            # jamais le vrai keyring, même par accident
    monkeypatch.setattr(cf, "keyring", None)
    theme.choisir("sombre")
    port, cle_hote, etat = serveur
    kr_ssh, kr_coffre = FauxKeyring(), FauxKeyring()
    conf = dict(config.DEFAUTS)

    def page(cles=(), hotes=None):
        s = ts.SessionSSH(hote="127.0.0.1", port=port, cles=list(cles), kr=kr_ssh,
                          chemin_hotes_=hotes or (tmp_path / "hotes_connus"))
        p = admin.PageAdmin(conf, session=s, kr_coffre=kr_coffre)
        p.resize(1100, 760)
        p.show()
        attendre(lambda: False, 0.3)
        return p
    pages = []

    def fabrique(*a, **k):
        p = page(*a, **k)
        pages.append(p)
        return p
    yield {"page": fabrique, "port": port, "cle_hote": cle_hote, "etat": etat, "kr_ssh": kr_ssh,
           "kr_coffre": kr_coffre, "conf": conf, "tmp": tmp_path}
    for p in pages:
        p.session.deconnecter()
        p.close()
        p.deleteLater()
    attendre(lambda: False, 0.1)


def taper(term, txt):
    QTest.keyClicks(term, txt)
    QTest.keyClick(term, Qt.Key.Key_Return)


def connecter_avec_mdp(p, m, retenir=False):
    ct = p.c_terminal
    QTest.mouseClick(ct.b_cnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: ct.p_hote.isVisible() or ct.p_mdp.isVisible() or p.session.connecte)
    if ct.p_hote.isVisible():
        QTest.mouseClick(ct.b_confiance, Qt.MouseButton.LeftButton)
        assert attendre(lambda: ct.p_mdp.isVisible())
    ct.e_mdp.setText(faux_ssh.MDP_ESSAI)
    ct.i_retenir.setChecked(retenir)
    QTest.mouseClick(ct.b_mdp, Qt.MouseButton.LeftButton)
    assert attendre(lambda: p.session.connecte), ct.l_etat.text()
    assert attendre(lambda: "louis@faux" in (p.c_terminal.terminal.vider() or p.c_terminal.terminal.texte_ecran()))


# ---------------------------------------------------------------------------------------------- terminal
def test_hote_inconnu_confirmation_puis_mot_de_passe(monde):
    p = monde["page"]()
    ct = p.c_terminal
    assert ct.b_cnx.isEnabled() and not ct.b_decnx.isEnabled()
    QTest.mouseClick(ct.b_cnx, Qt.MouseButton.LeftButton)
    # premier contact : empreinte montrée, rien n'est gardé avant la réponse
    assert attendre(lambda: ct.p_hote.isVisible())
    assert ct.l_empreinte.text() == ts.empreinte(monde["cle_hote"])
    assert ct.l_empreinte.text().startswith("SHA256:")
    assert not (monde["tmp"] / "hotes_connus").exists()
    # annuler : pas de clé gardée, pas de connexion
    QTest.mouseClick(ct.b_refus, Qt.MouseButton.LeftButton)
    assert attendre(lambda: "annulée" in ct.l_etat.text())
    assert not (monde["tmp"] / "hotes_connus").exists() and not p.session.connecte
    # recommencer, faire confiance → mot de passe demandé (aucune clé ssh)
    QTest.mouseClick(ct.b_cnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: ct.p_hote.isVisible())
    QTest.mouseClick(ct.b_confiance, Qt.MouseButton.LeftButton)
    assert attendre(lambda: ct.p_mdp.isVisible())
    assert (monde["tmp"] / "hotes_connus").is_file()
    # mauvais mot de passe → refusé, redemandé
    ct.e_mdp.setText("mauvais")
    QTest.mouseClick(ct.b_mdp, Qt.MouseButton.LeftButton)
    assert attendre(lambda: ct.p_mdp.isVisible() and "refusé" in ct.l_mdp.text())
    assert not p.session.connecte
    # bon mot de passe, « retenir » coché → connecté, gardé dans le keyring factice (service Monitoring-ssh)
    ct.e_mdp.setText(faux_ssh.MDP_ESSAI)
    ct.i_retenir.setChecked(True)
    QTest.mouseClick(ct.b_mdp, Qt.MouseButton.LeftButton)
    # `connecte` passe à vrai dans le fil ssh, un peu avant que le signal n'arrive à l'écran : on attend l'écran
    assert attendre(lambda: p.session.connecte and "Connecté" in ct.l_etat.text()), ct.l_etat.text()
    assert monde["kr_ssh"].d == {("Monitoring-ssh", "louis@127.0.0.1"): faux_ssh.MDP_ESSAI}
    assert "Connecté" in ct.l_etat.text() and not ct.b_cnx.isEnabled() and ct.b_decnx.isEnabled()
    term = ct.terminal
    assert attendre(lambda: "Bienvenue sur le FAUX serveur" in term.texte_ecran())
    assert monde["etat"]["pty"][0] in ("xterm-256color", b"xterm-256color")
    # mot de passe jamais écrit dans un fichier de l'appli
    for f in (monde["tmp"] / "conf").rglob("*") if (monde["tmp"] / "conf").exists() else []:
        assert faux_ssh.MDP_ESSAI not in f.read_text(errors="ignore")


def test_texte_colore_ansi_et_rendu(monde):
    p = monde["page"]()
    connecter_avec_mdp(p, monde)
    term = p.c_terminal.terminal
    term.setFocus()
    taper(term, "couleur")
    assert attendre(lambda: "FONDBLEU" in term.texte_ecran())
    lignes = [l for _, l in term.lignes_visibles()]
    ligne = next(l for l in lignes if "ROUGE" in "".join(c.data for c in l))
    txt = "".join(c.data for c in ligne)

    def car(mot):
        return ligne[txt.index(mot)]
    assert car("ROUGE").fg == "red"
    assert car("VERT").fg == "green" and car("VERT").bold
    assert car("ORANGE256").fg.lower() == "ff8700"
    assert car("FONDBLEU").bg == "blue"
    # le rendu peint bien du rouge du thème (ANSI accordée au thème sombre)
    img = term.grab().toImage()
    rouge = QColor(ts.ANSI_SOMBRE[1])
    trouve = any(abs(QColor(img.pixel(x, y)).red() - rouge.red()) < 30 and
                 abs(QColor(img.pixel(x, y)).green() - rouge.green()) < 30 and
                 abs(QColor(img.pixel(x, y)).blue() - rouge.blue()) < 30
                 for y in range(0, img.height(), 2) for x in range(0, min(img.width(), 900), 2))
    assert trouve
    # l'écho de ce qu'on tape arrive par le serveur
    assert b"couleur\r" in monde["etat"]["recu"]


def test_redimensionnement_taille_du_pty(monde):
    p = monde["page"]()
    connecter_avec_mdp(p, monde)
    term = p.c_terminal.terminal
    avant = (term.cols, term.lignes)
    p.resize(820, 600)
    assert attendre(lambda: (term.cols, term.lignes) != avant)
    assert attendre(lambda: monde["etat"]["tailles"] and monde["etat"]["tailles"][-1] == (term.cols, term.lignes))
    assert term.ecran.columns == term.cols and term.ecran.lines == term.lignes
    taper(term, "taille")
    assert attendre(lambda: f"taille {term.cols}x{term.lignes}" in term.texte_ecran())


def test_historique_ecran_alternatif_et_regroupement(monde):
    p = monde["page"]()
    connecter_avec_mdp(p, monde)
    term = p.c_terminal.terminal
    taper(term, "beaucoup")
    t0, i0 = time.monotonic(), term.images
    assert attendre(lambda: "ligne 399" in term.texte_ecran())
    attendre(lambda: False, 0.1)
    duree, images = time.monotonic() - t0, term.images - i0
    # affichage regroupé : au plus ~60 images par seconde (pas un repeint par octet ni par ligne)
    assert images <= duree * 62 + 3, (images, duree)
    assert len(term.ecran.historique) > 300
    # défilement dans l'historique
    term.defiler(10_000)
    assert "ligne 000" in term.texte_ecran() or "Bienvenue" in term.texte_ecran()
    QTest.keyClick(term, Qt.Key.Key_A)            # une touche ramène en bas
    assert term.decalage == 0
    QTest.keyClick(term, Qt.Key.Key_Backspace)
    # écran alternatif : le contenu d'avant revient en sortant
    taper(term, "plein")
    assert attendre(lambda: "ECRAN PLEIN" in term.texte_ecran())
    assert "ligne 399" not in term.texte_ecran()
    taper(term, "quitter")
    assert attendre(lambda: "ligne 399" in term.texte_ecran() and "ECRAN PLEIN" not in term.texte_ecran())


def test_copier_coller_et_selection(monde):
    p = monde["page"]()
    connecter_avec_mdp(p, monde)
    term = p.c_terminal.terminal
    n = len(term.ecran.historique)
    term.selection = ((n, 0), (n, 10))           # « Bienvenue s » de la première ligne
    assert term.copier().startswith("Bienvenue")
    assert QGuiApplication.clipboard().text().startswith("Bienvenue")
    QGuiApplication.clipboard().setText("couleur\n")
    term.coller()
    assert attendre(lambda: "FONDBLEU" in term.texte_ecran())


def test_deconnexion_puis_reconnexion_mot_de_passe_retenu(monde):
    p = monde["page"]()
    connecter_avec_mdp(p, monde, retenir=True)
    ct = p.c_terminal
    QTest.mouseClick(ct.b_decnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: not p.session.connecte and "Déconnecté" in ct.l_etat.text())
    assert ct.b_cnx.isEnabled() and not ct.b_decnx.isEnabled()
    # hôte déjà connu, mot de passe retenu : connexion directe, sans question
    QTest.mouseClick(ct.b_cnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: p.session.connecte), ct.l_etat.text()
    assert not ct.p_hote.isVisible() and not ct.p_mdp.isVisible()
    assert p.session.mode_auth == "mot de passe retenu"
    # « exit » côté serveur : fermeture propre et annoncée
    taper(ct.terminal, "exit")
    assert attendre(lambda: not p.session.connecte and "terminée" in ct.l_etat.text())


def test_mot_de_passe_retenu_refuse_est_oublie(monde):
    p = monde["page"]()
    from app import terminal_ssh
    terminal_ssh.garder_hote("127.0.0.1", monde["port"], monde["cle_hote"], monde["tmp"] / "hotes_connus")
    monde["kr_ssh"].set_password("Monitoring-ssh", "louis@127.0.0.1", "ancien-faux")
    QTest.mouseClick(p.c_terminal.b_cnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: p.c_terminal.p_mdp.isVisible())
    assert "oublié" in p.c_terminal.l_mdp.text()
    assert monde["kr_ssh"].d == {}


def test_cle_ssh_de_windows(monde, tmp_path):
    import io
    import paramiko
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    pem = ed25519.Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption())
    chemin = tmp_path / "id_ed25519"
    chemin.write_bytes(pem)
    monde["etat"]["cle_client"] = paramiko.Ed25519Key.from_private_key(io.StringIO(pem.decode()))
    try:
        ts.garder_hote("127.0.0.1", monde["port"], monde["cle_hote"], monde["tmp"] / "hotes_connus")
        p = monde["page"](cles=[tmp_path / "id_absente", chemin])
        QTest.mouseClick(p.c_terminal.b_cnx, Qt.MouseButton.LeftButton)
        assert attendre(lambda: p.session.connecte), p.c_terminal.l_etat.text()
        assert p.session.mode_auth == "clé id_ed25519"
        assert not p.c_terminal.p_mdp.isVisible()
    finally:
        monde["etat"]["cle_client"] = None


def test_cle_du_serveur_changee_refusee(monde):
    import io
    import paramiko
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    pem = ed25519.Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()).decode()
    autre = paramiko.Ed25519Key.from_private_key(io.StringIO(pem))
    ts.garder_hote("127.0.0.1", monde["port"], autre, monde["tmp"] / "hotes_connus")
    p = monde["page"]()
    QTest.mouseClick(p.c_terminal.b_cnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: "a changé" in p.c_terminal.l_etat.text())
    assert not p.session.connecte and not p.c_terminal.p_hote.isVisible() and not p.c_terminal.p_mdp.isVisible()


def test_serveur_hors_ligne_message_clair(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port_ferme = s.getsockname()[1]
    s.close()                                      # personne n'écoute : refus immédiat
    sess = ts.SessionSSH(hote="127.0.0.1", port=port_ferme, cles=[], kr=FauxKeyring(),
                         chemin_hotes_=tmp_path / "h")
    p = admin.PageAdmin(dict(config.DEFAUTS), session=sess, kr_coffre=FauxKeyring())
    p.show()
    QTest.mouseClick(p.c_terminal.b_cnx, Qt.MouseButton.LeftButton)
    assert attendre(lambda: "refusée" in p.c_terminal.l_etat.text())
    assert "service ssh" in p.c_terminal.l_etat.text()
    assert p.c_terminal.l_etat.property("ton") == "panne" and p.c_terminal.b_cnx.isEnabled()
    p.close()


def test_touches_vers_octets():
    K, M = Qt.Key, Qt.KeyboardModifier
    assert ts.touche_vers_octets(K.Key_Up, M.NoModifier, "") == b"\x1b[A"
    assert ts.touche_vers_octets(K.Key_Up, M.NoModifier, "", appli_curseur=True) == b"\x1bOA"
    assert ts.touche_vers_octets(K.Key_C, M.ControlModifier, "\x03") == b"\x03"
    assert ts.touche_vers_octets(K.Key_Left, M.ControlModifier, "") == b"\x1b[1;5D"
    assert ts.touche_vers_octets(K.Key_F5, M.NoModifier, "") == b"\x1b[15~"
    assert ts.touche_vers_octets(K.Key_Tab, M.NoModifier, "\t") == b"\t"
    assert ts.touche_vers_octets(K.Key_Backspace, M.NoModifier, "") == b"\x7f"
    assert ts.touche_vers_octets(K.Key_Eacute, M.NoModifier, "é") == "é".encode()
    assert ts.touche_vers_octets(K.Key_X, M.AltModifier, "x") == b"\x1bx"


def test_commande_windows_terminal():
    assert admin.commande_windows_terminal("louis@100.64.0.10", wt=r"C:\WindowsApps\wt.exe") == \
        [r"C:\WindowsApps\wt.exe", "ssh", "louis@100.64.0.10"]
    assert admin.commande_windows_terminal("louis@100.64.0.10", wt="") == \
        ["cmd", "/k", "ssh", "louis@100.64.0.10"]


# ---------------------------------------------------------------------------------------------- coffre
def test_coffre_ajout_masquage_copie_effacement_suppression(monde, monkeypatch):
    monkeypatch.setattr(admin, "AFFICHAGE_MS", 250)
    monkeypatch.setattr(admin, "PRESSE_PAPIERS_MS", 300)
    p = monde["page"]()
    p.segments.choisir(1)
    assert p.c_coffre.isVisible() and not p.c_terminal.isVisible()
    cc = p.c_coffre
    libs = [e["libelle"] for e in p.coffre.entrees()]
    assert libs == cf.LIBELLES_DEPART                   # libellés proposés, vides
    assert all(not l.b_copier.isEnabled() for l in cc.lignes.values())
    # ajouter une entrée libre puis coller sa valeur
    cc.e_nouveau.setText("Jeton Orbit (essai)")
    QTest.mouseClick(cc.b_ajouter, Qt.MouseButton.LeftButton)
    ident = next(e["id"] for e in p.coffre.entrees() if e["libelle"] == "Jeton Orbit (essai)")
    lj = cc.lignes[ident]
    assert attendre(lambda: lj.edition.isVisible(), 2) and lj.champ.echoMode() == lj.champ.EchoMode.Password
    secret = "valeur-factice-0123456789"
    lj.champ.setText(secret)
    QTest.mouseClick(lj.b_ok, Qt.MouseButton.LeftButton)
    assert monde["kr_coffre"].d[("Monitoring-coffre", ident)] == secret
    # masquée par défaut (longueur cachée), jamais dans config.json
    assert lj.l_val.text() == "••••••••••" and secret not in lj.l_val.text()
    texte_conf = (monde["tmp"] / "conf" / "config.json").read_text(encoding="utf-8")
    assert secret not in texte_conf
    assert "Jeton Orbit (essai)" in json.loads(json.loads(texte_conf)["coffre_libelles"])[-1]["libelle"]
    # œil : affichée, puis remasquée seule après le délai
    QTest.mouseClick(lj.b_oeil, Qt.MouseButton.LeftButton)
    assert lj.l_val.text() == secret
    assert attendre(lambda: lj.l_val.text() == "••••••••••", 2)
    # copier : dans le presse-papiers, puis vidé après le délai
    QTest.mouseClick(lj.b_copier, Qt.MouseButton.LeftButton)
    assert QGuiApplication.clipboard().text() == secret
    assert attendre(lambda: QGuiApplication.clipboard().text() == "", 2)
    # si Louis a copié autre chose entre-temps, on n'y touche pas
    QTest.mouseClick(lj.b_copier, Qt.MouseButton.LeftButton)
    QGuiApplication.clipboard().setText("autre chose")
    attendre(lambda: False, 0.5)
    assert QGuiApplication.clipboard().text() == "autre chose"
    # renommer (la valeur suit : même identifiant)
    QTest.mouseClick(lj.b_renommer, Qt.MouseButton.LeftButton)
    lj.champ.setText("Jeton Orbit")
    QTest.mouseClick(lj.b_ok, Qt.MouseButton.LeftButton)
    assert p.coffre.libelle(ident) == "Jeton Orbit" and p.coffre.lire_valeur(ident) == secret
    # supprimer : confirmation d'abord, puis libellé ET valeur partis
    QTest.mouseClick(lj.b_suppr, Qt.MouseButton.LeftButton)
    assert lj.edition.isVisible() and "Supprimer « Jeton Orbit »" in lj.l_question.text()
    assert p.coffre.libelle(ident) == "Jeton Orbit"          # rien de supprimé avant la confirmation
    QTest.mouseClick(lj.b_ok, Qt.MouseButton.LeftButton)
    assert p.coffre.libelle(ident) is None
    assert ("Monitoring-coffre", ident) not in monde["kr_coffre"].d
    assert attendre(lambda: ident not in cc.lignes)


def test_coffre_regles(monde):
    kr = FauxKeyring()
    ecrits = []
    c = cf.Coffre({}, kr=kr, ecrire=lambda conf: ecrits.append(dict(conf)))
    with pytest.raises(cf.ErreurCoffre):
        c.ajouter("   ")
    with pytest.raises(cf.ErreurCoffre):
        c.ajouter("jeton du relais")                       # doublon (casse ignorée)
    i = c.entrees()[0]["id"]
    with pytest.raises(cf.ErreurCoffre):
        c.definir_valeur(i, "  ")
    assert c.definir_valeur(i, "abc") is True
    assert ecrits and "abc" not in json.dumps(ecrits)      # la liste écrite ne contient jamais de valeur
    # liste relue telle quelle (mêmes identifiants), entrées abîmées ignorées
    c2 = cf.Coffre({"coffre_libelles": ecrits[-1]["coffre_libelles"]}, kr=kr, ecrire=lambda conf: None)
    assert c2.entrees() == c.entrees() and c2.lire_valeur(i) == "abc"
    c3 = cf.Coffre({"coffre_libelles": '[{"id": 3}, "x", {"id": "a", "libelle": "A"}]'}, kr=kr, ecrire=lambda conf: None)
    assert c3.entrees() == [{"id": "a", "libelle": "A"}]
    # sans keyring : gardé pour la session seulement, et dit
    c4 = cf.Coffre({}, kr=None, ecrire=lambda conf: None)
    assert c4.durable is False and c4.definir_valeur(c4.entrees()[0]["id"], "x") is False


def test_page_admin_dans_la_fenetre(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    monkeypatch.setattr(cf, "keyring", None)
    from app import fenetre
    assert ("admin", "Admin", "terminal") in fenetre.PAGES
    f = fenetre.Fenetre(dict(config.DEFAUTS, relais="http://127.0.0.1:9", jeton=""))   # non configuré : réglages
    assert isinstance(f.pages["admin"], admin.PageAdmin)
    assert "admin" in f.nav.elements
    f.ecrans.setCurrentWidget(f.principal)
    f._page_choisie("admin")                       # ouvrable sans relais (comme Cloud)
    assert f.pile.currentWidget() is f.pages["admin"] and f.titre.text() == "Admin"
    f.pages["admin"].maj({"ssh": {"actif": "active", "sessions": 2}})
    assert "active" in f.pages["admin"].l_ssh.text()
    f.close()


# ---------------------------------------------------------------------------------------------- tableau des agents
def test_tableau_de_bord_des_agents_ouvre_le_navigateur(monde, monkeypatch):
    """J10 lot K : le lien est dans l'onglet Monitoring (agents.PageAgents), seul endroit de l'appli."""
    from app import agents
    ouvertes = []
    monkeypatch.setattr(agents.QDesktopServices, "openUrl", lambda u: ouvertes.append(u.toString()))
    p = agents.PageAgents(None, dict(config.DEFAUTS))
    assert config.DEFAUTS["tableau_agents"] == "http://100.64.0.10:8489/"
    p.resize(1000, 700)
    p.show()
    QTest.mouseClick(p.b_tableau, Qt.MouseButton.LeftButton)
    assert ouvertes == ["http://100.64.0.10:8489/"]
    assert agents.adresse_tableau({"tableau_agents": "http://h:1"}) == "http://h:1/"
    # 22/12/2026 (Louis) : un seul bouton vers cette page
    assert [b.text() for b in p.c_tete.findChildren(agents.Bouton)] == ["Tableau de bord"]
    p.close()


def test_plus_de_tableau_de_bord_dans_admin(monde):
    """J10 lot K : « ce sera l'unique endroit pour y aller » : plus aucun lien vers le tableau de bord dans Admin."""
    p = monde["page"]()
    assert p.segments.options == ["Terminal", "Coffre des jetons", "Actions"]
    assert not hasattr(p, "c_tableau") and not hasattr(admin, "CarteTableau") and not hasattr(admin, "adresse_tableau")
    from app.widgets import Bouton
    libelles = [b.text() for b in p.findChildren(Bouton)]
    assert not any(l in ("Agents", "Avancement", "Tableau de bord") for l in libelles)
    assert "tableau" not in p.sous_titre.lower()
    p.segments.choisir(2)
    assert p.c_rapides.isVisible() and p.c_prog.isVisible() and not p.c_terminal.isVisible()
    p.choisir(3)                                     # ancien index d'« Actions » : toujours accepté
    assert p.c_rapides.isVisible()


def test_tailscale_ssh_mode_check_lien_puis_connexion(monde, monkeypatch):
    """07/12/2026 : Tailscale SSH en mode « check » : bannière avec lien login.tailscale.com, ouvert dans le navigateur,
    puis « none » accepté (plus de « Mot de passe refusé » avec le bon mot de passe)."""
    from PySide6.QtGui import QDesktopServices
    ouverts = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda u: ouverts.append(u.toString()) or True))
    monde["etat"]["check_s"] = 2.0
    try:
        ts.garder_hote("127.0.0.1", monde["port"], monde["cle_hote"], monde["tmp"] / "hotes_connus") \
            if hasattr(ts, "garder_hote") else None
        p = monde["page"]()
        ct = p.c_terminal
        QTest.mouseClick(ct.b_cnx, Qt.MouseButton.LeftButton)
        if attendre(lambda: ct.p_hote.isVisible(), 3):
            QTest.mouseClick(ct.b_confiance, Qt.MouseButton.LeftButton)
        assert attendre(lambda: ouverts, 5), "lien de validation non ouvert"
        assert ouverts[0] == "https://login.tailscale.com/a/essai123"
        assert attendre(lambda: p.session.connecte, 10)
        assert monde["etat"].get("auth_none") and not ct.p_mdp.isVisible()
        assert "Tailscale" in p.session.mode_auth
    finally:
        monde["etat"]["check_s"] = None


def test_lien_validation_filtre():
    assert ts.lien_validation("visit: https://login.tailscale.com/a/abc123\n") == "https://login.tailscale.com/a/abc123"
    assert ts.lien_validation("visit: https://login.tailscale.com.evil.io/a/x") is None or \
        ts.lien_validation("visit: https://login.tailscale.com.evil.io/a/x").startswith("https://login.tailscale.com/")
    assert ts.lien_validation("https://exemple.org/a/x") is None
