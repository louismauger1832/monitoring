"""Terminal 3.0 (J5 lot T) contre le FAUX serveur ssh d'essai (faux_ssh3.py, 127.0.0.1:8510-8514, compte et clé
d'essai, faux keyring en mémoire). Jamais le vrai compte, le vrai coffre ni un secret réel.

Règles contrôlées (app3/terminal/__init__.py) : 1 session hors de la page ; 2 aucun délai d'inactivité + keepalive ;
3 coupure -> « perdu » + reconnexion seulement par Louis ; 5 taille du pty = taille de la vue.
Le test de 10 min réelles est dans test_terminal_long.py (lancé seul).
"""
import ast
import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QWidget

from conftest import attendre
from faux_ssh3 import COMPTE, MDP_ESSAI, FauxSSH, cle_essai
from app3.terminal import sessions as mod_sessions, ssh
from app3.terminal.sessions import Sessions
from app3.page_terminal import PageTerminal
from app3.ui import theme

ICI = Path(__file__).resolve().parent


class FauxKeyring(object):
    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, v):
        self.d[(service, nom)] = v

    def delete_password(self, service, nom):
        self.d.pop((service, nom), None)


@pytest.fixture
def banc_ssh(tmp_path, qapp):
    """(faux serveur, fabrique de Cible). Clé cliente d'essai écrite dans un dossier jetable ; clé d'hôte déjà
    connue (sauf connu=False)."""
    theme.appliquer(qapp, "pale")
    cle, pem = cle_essai()
    fichier = tmp_path / "id_ed25519_essai"
    fichier.write_text(pem)
    os.chmod(fichier, 0o600)
    serveurs = []

    def lancer(**kw):
        f = FauxSSH(cle, **kw)
        serveurs.append(f)
        return f

    def cible(f, connu=True, cles=True, kr=None):
        hotes = tmp_path / f"hotes_{f.port}_{int(connu)}"
        if connu:
            ssh.garder_hote("127.0.0.1", f.port, f.cle_hote, hotes)
        return ssh.Cible("127.0.0.1", f.port, COMPTE, (str(fichier),) if cles else (str(tmp_path / "absente"),),
                         str(hotes), kr if kr is not None else FauxKeyring())

    yield lancer, cible
    for f in serveurs:
        f.arreter()


_GARDES = []


def gestion():
    """Gestionnaire d'essai gardé en vie (ses sessions sont ses enfants Qt)."""
    g = Sessions()
    _GARDES.append(g)
    return g


def connecter(qapp, s, delai=10):
    s.connecter()
    assert attendre(qapp, lambda: s.etat == "connecte", delai), s.message
    assert attendre(qapp, lambda: "essai@faux" in s.texte_ecran(), 5)


def taper(qapp, s, texte, attendu, delai=5):
    s.envoyer(texte.encode())
    return attendre(qapp, lambda: attendu in s.texte_ecran(), delai)


# ---------------------------------------------------------------------------------------------- connexion, rendu
def test_connexion_cle_et_rendu_ansi(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    s = gestion().nouvelle(cible(f))
    s.redimensionner(100, 30)
    connecter(qapp, s)
    assert s.mode_auth == "clé id_ed25519_essai"
    assert f.etat["pty"][-1] == (b"xterm-256color", 100, 30)
    assert taper(qapp, s, "ansi\r", "CURSEUR PLACÉ")
    e = s.ecran
    lignes = {y: "".join(c.data for c in e.ligne(y)) for y in range(e.lines)}
    y = next(y for y, t in lignes.items() if "rouge" in t and "noir+" not in t)
    x = lignes[y].index("rouge")
    assert e.ligne(y)[x].fg == "red"
    y2 = next(y for y, t in lignes.items() if "256 couleurs" in t)
    assert all(len(e.ligne(y2)[i].bg) == 6 for i in range(0, 70, 2)), "fond 256 couleurs en hexadécimal"
    y3 = next(y for y, t in lignes.items() if "gras" in t and "italique" in t)
    t3 = lignes[y3]
    assert e.ligne(y3)[t3.index("gras")].bold and e.ligne(y3)[t3.index("italique")].italics
    assert e.ligne(y3)[t3.index("inverse")].reverse
    y0 = next(y for y, t in lignes.items() if "CURSEUR PLACÉ" in t)
    assert lignes[y0].index("CURSEUR PLACÉ") >= 60, "texte posé par le curseur (CUP) à droite"
    s.deconnecter()
    assert s.etat == "ferme"


def test_premier_contact_puis_cle_gardee(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    c = cible(f, connu=False)
    s = gestion().nouvelle(c)
    s.connecter()
    assert attendre(qapp, lambda: s.invite is not None, 10), s.message
    assert s.etat == "attente" and s.invite[0] == "hote" and s.invite[2] == ssh.empreinte(f.cle_hote)
    s.confirmer_hote(True)
    assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
    assert ssh.verifier_hote("127.0.0.1", f.port, f.cle_hote, c.chemin_hotes) == "connu"
    s.deconnecter()


def test_cle_d_hote_changee_refusee(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    c = cible(f)
    ssh.garder_hote("127.0.0.1", f.port, cle_essai()[0], c.chemin_hotes)      # une AUTRE clé gardée
    s = gestion().nouvelle(c)
    s.connecter()
    assert attendre(qapp, lambda: s.etat == "erreur", 10)
    assert "a changé" in s.message


def test_mot_de_passe_demande_retenu_puis_reutilise(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    kr = FauxKeyring()
    c = cible(f, cles=False, kr=kr)
    s = gestion().nouvelle(c)
    s.connecter()
    assert attendre(qapp, lambda: s.invite is not None and s.invite[0] == "mdp", 10), s.message
    s.donner_mdp("faux", False)
    assert attendre(qapp, lambda: s.invite is not None and "refusé" in s.invite[1], 10), s.message
    s.donner_mdp(MDP_ESSAI, True)
    assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
    assert kr.d == {(ssh.SERVICE_KEYRING, f"{COMPTE}@127.0.0.1"): MDP_ESSAI}, "même service que la 2.0"
    s.deconnecter()
    s.connecter()                                   # retenu : plus rien à taper
    assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
    assert s.mode_auth == "mot de passe retenu"
    s.deconnecter()


# ---------------------------------------------------------------------------------------------- règle 2 : aucun délai
def test_keepalive_garde_la_session_quand_une_box_coupe_les_lignes_muettes(qapp, banc_ssh):
    """Simulation accélérée du test de 10 min : le faux serveur coupe toute connexion qui ne reçoit rien pendant 3 s
    (comme une box / un NAT). Sans frappe pendant 10 s (> 3 fois ce délai), la session reste ouverte grâce au
    keepalive (1 s ici, 20 s en vrai pour une coupure de box ≥ 60 s) ; le témoin sans keepalive, lui, est coupé."""
    lancer, cible = banc_ssh
    f = lancer(coupure_s=3)
    s = gestion().nouvelle(cible(f))
    s.keepalive_s = 1
    connecter(qapp, s)
    t0 = time.monotonic()
    attendre(qapp, lambda: s.etat != "connecte", 10)
    assert time.monotonic() - t0 >= 9.5
    assert s.etat == "connecte" and f.etat["coupees_inactivite"] == 0
    assert len(f.etat["keepalives"]) >= 7 and s.keepalives >= 7
    assert taper(qapp, s, "taille\r", "taille 80x24"), "la session répond encore après 10 s sans frappe"
    s.deconnecter()

    temoin = gestion().nouvelle(cible(f))
    temoin.keepalive_s = 3600                      # comme un client sans keepalive
    connecter(qapp, temoin)
    assert attendre(qapp, lambda: temoin.etat == "perdu", 10), "sans keepalive, la box coupe la ligne muette"
    assert "Connexion perdue à" in temoin.message and "Connexion perdue à" in temoin.texte_ecran()


def test_aucun_minuteur_d_inactivite_dans_le_code():
    """Règle 2 : la seule minuterie d'une session est la digestion des octets reçus (16 ms, à l'arrivée de données) ;
    rien ne compte le temps sans frappe."""
    dossier = ICI.parent / "app3" / "terminal"
    for p in list(dossier.glob("*.py")) + [ICI.parent / "app3" / "page_terminal.py"]:
        noms = {getattr(n, "id", None) or getattr(n, "attr", None) or getattr(n, "name", None)
                for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))}
        assert not [x for x in noms if x and ("inactiv" in x.lower() or "idle" in x.lower())], p.name
    s = ssh.Session(ssh.Cible("127.0.0.1", 8510))
    from PySide6.QtCore import QTimer
    assert [t for t in s.findChildren(QTimer)] == [s._t_image]


def test_serveur_muet_signale_sans_fermer_puis_reprise(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    s = gestion().nouvelle(cible(f))
    s.keepalive_s, s.muet_s = 0.3, 1.2
    connecter(qapp, s)
    f.etat["muet"] = True
    assert attendre(qapp, lambda: s.etat == "muet", 6), s.message
    assert "reste ouverte" in s.message and s.ouverte
    f.etat["muet"] = False
    assert attendre(qapp, lambda: s.etat == "connecte", 6), s.message
    assert "réseau revenu" in s.message
    assert taper(qapp, s, "taille\r", "taille 80x24")
    s.deconnecter()


# ---------------------------------------------------------------------------------------------- règle 3 : coupure
def test_coupure_reseau_perdu_puis_reconnexion_explicite(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    s = gestion().nouvelle(cible(f))
    connecter(qapp, s)
    f.couper()
    assert attendre(qapp, lambda: s.etat == "perdu", 8), s.message
    assert s.message.startswith("Connexion perdue à") and "NOUVEAU shell" in s.message
    assert "Connexion perdue à" in s.texte_ecran(), "écrit aussi dans l'écran"
    time.sleep(1.0)
    qapp.processEvents()
    assert f.etat["connexions"] == 1 and s.etat == "perdu", "aucune reconnexion automatique"
    s.connecter()
    assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
    assert f.etat["connexions"] == 2
    assert attendre(qapp, lambda: "Reconnexion à" in s.texte_ecran(), 3)
    s.deconnecter()


def test_exit_termine_la_session_proprement(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    s = gestion().nouvelle(cible(f))
    connecter(qapp, s)
    s.envoyer(b"exit\r")
    assert attendre(qapp, lambda: s.etat == "ferme", 8), s.message
    assert "shell s'est terminé (code 0)" in s.message


# ---------------------------------------------------------------------------------------------- page, onglets
def page(qapp, gestion, c, l=1366, h=768):
    hote = QWidget()
    hote.resize(l, h)
    p = PageTerminal({}, gestion=gestion, cible=c, parent=hote)
    p.setGeometry(0, 0, l, h)
    hote.show()
    attendre(qapp, lambda: p.vue.isVisible(), 2)
    qapp.processEvents()
    return hote, p


def test_redimensionnement_atteint_le_pty(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    g = Sessions()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        s = p.session
        assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
        attendu = p.vue.colonnes_lignes()
        assert f.etat["pty"][-1][1:] == attendu, "pty ouvert à la taille de la vue"
        for (l, h) in ((1000, 600), (1440, 900), (1366, 768)):
            hote.resize(l, h)
            p.setGeometry(0, 0, l, h)
            qapp.processEvents()
            cl = p.vue.colonnes_lignes()
            assert attendre(qapp, lambda: f.etat["tailles"] and f.etat["tailles"][-1] == cl, 3), \
                (cl, f.etat["tailles"][-3:])
            assert s.taille == cl and (s.ecran.columns, s.ecran.lines) == cl
            assert taper(qapp, s, "taille\r", f"taille {cl[0]}x{cl[1]}")
        n = len(f.etat["tailles"])
        for l in range(900, 1300, 20):            # on tire la fenêtre : une seule taille envoyée à la fin
            p.setGeometry(0, 0, l, 700)
            qapp.processEvents()
        cl = p.vue.colonnes_lignes()
        assert attendre(qapp, lambda: f.etat["tailles"][-1] == cl, 3)
        assert len(f.etat["tailles"]) - n <= 2
    finally:
        g.tout_fermer()
        hote.close()


def test_changement_de_page_sans_perte_de_session(qapp, banc_ssh, monkeypatch):
    """Dans la VRAIE fenêtre : la session ouverte dans l'onglet Terminal reste ouverte et continue de recevoir quand
    Louis va sur d'autres pages ; au retour, même session, même écran, aucune nouvelle connexion."""
    lancer, cible = banc_ssh
    f = lancer()
    c = cible(f)
    import app3.page_terminal as pt
    monkeypatch.setattr(pt, "cible_par_defaut", lambda conf: c)
    monkeypatch.setattr(mod_sessions, "_GESTIONNAIRE", [])
    from app3.fenetre import Fenetre
    fen = Fenetre({"relais": "http://127.0.0.1:9", "jeton": "jeton-de-test", "theme": "pale"})
    fen.resize(1366, 768)
    fen.show()
    try:
        fen.aller("terminal", anime=False)
        p = fen.pages["terminal"]
        attendre(qapp, lambda: p.vue.isVisible(), 2)
        p.connecter()
        s = p.session
        assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
        s.envoyer(b"tard\r")
        for cle in ("vue", "processus", "claude", "reglages"):
            fen.aller(cle, anime=False)
            attendre(qapp, lambda: False, 0.5)
            assert s.etat == "connecte"
        assert not p.vue.isVisible()
        assert attendre(qapp, lambda: "ARRIVE EN RETARD" in s.texte_ecran(), 4), "reçu pendant que la page est cachée"
        fen.aller("terminal", anime=False)
        attendre(qapp, lambda: p.vue.isVisible(), 2)
        assert p.session is s and p.vue.session is s and s.etat == "connecte"
        assert "ARRIVE EN RETARD" in p.vue.texte_visible()
        assert f.etat["connexions"] == 1
        assert taper(qapp, s, "taille\r", "taille ")
        # une page refaite (ex. nouvelle fenêtre) retrouve les MÊMES sessions : elles vivent hors de la page
        p2 = PageTerminal({}, cible=c)
        assert p2.gestion is p.gestion and p2.session is s
        p2.deleteLater()
    finally:
        mod_sessions.sessions().tout_fermer()
        fen.close()


def test_onglets_ajouter_renommer_fermer_avec_confirmation(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer()
    g = Sessions()
    hote, p = page(qapp, g, cible(f))
    questions = []
    reponse = {"r": QMessageBox.StandardButton.No}

    def question(*a, **k):
        questions.append(a[2])
        return reponse["r"]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
    try:
        assert len(g.liste) == 1 and g.liste[0].etat == "neuf", "un onglet prêt, pas connecté tout seul"
        p.connecter()
        s1 = g.liste[0]
        s2 = p.nouvel_onglet()
        s3 = p.nouvel_onglet()
        assert attendre(qapp, lambda: all(s.etat == "connecte" for s in (s1, s2, s3)), 15)
        assert g.courante is s3 and p.vue.session is s3 and f.etat["connexions"] == 3
        assert attendre(qapp, lambda: all("essai@faux" in s.texte_ecran() for s in (s1, s2, s3)), 5)
        # chaque onglet = sa session
        assert taper(qapp, s2, "echo2\r", "echo2: commande")
        assert "echo2" not in s1.texte_ecran() and "echo2" not in s3.texte_ecran()
        # renommer (double-clic sur l'onglet, Entrée)
        r = p.barre.rect_onglet(1)
        double_clic(qapp, hote, p.barre.mapTo(hote, QPoint(int(r.center().x()) - 20, int(r.center().y()))))
        assert p.barre.edition is not None
        ed = p.barre.edition[1]
        ed.setText("discussion Orbit")
        QTest.keyClick(ed, Qt.Key.Key_Return)
        assert s2.nom() == "discussion Orbit"
        # fermer un onglet devant l'invite : pas de question
        g.choisir(s1)
        assert p.fermer(s1) and questions == [] and s1 not in g.liste
        # une commande tourne : question ; « Non » garde l'onglet, « Oui » le ferme
        assert taper(qapp, s2, "occupe\r", "travail en cours")
        assert s2.commande_en_cours() and not s3.commande_en_cours()
        assert not p.fermer(s2) and len(questions) == 1 and s2 in g.liste and s2.etat == "connecte"
        reponse["r"] = QMessageBox.StandardButton.Yes
        assert p.fermer(s2) and s2 not in g.liste and len(questions) == 2
        # le dernier onglet fermé : un onglet neuf (pas connecté) le remplace
        assert p.fermer(s3) and len(g.liste) == 1 and g.liste[0].etat == "neuf"
        assert p.vue.session is g.liste[0]
        attendre(qapp, lambda: not f.actifs(), 3)
        assert not f.actifs(), "les sessions fermées sont bien coupées côté serveur"
    finally:
        g.tout_fermer()
        hote.close()


def test_barre_rien_ne_bouge_sous_la_souris(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer()
    g = Sessions()
    hote, p = page(qapp, g, cible(f))
    try:
        for _ in range(3):
            g.nouvelle(cible(f))
        b = p.barre
        monkeypatch.setattr(b, "underMouse", lambda: True)
        x2 = b.rect_onglet(2)
        g.fermer(g.liste[1])                         # clic sur le × de l'onglet 2 : souris toujours sur la barre
        assert b.places[1] is None and b.rect_onglet(2) == x2 and b.places[2] is g.liste[1]
        monkeypatch.setattr(b, "underMouse", lambda: False)
        QGuiApplication.sendEvent(b, QEvent(QEvent.Type.Leave))
        assert None not in b.places and b.places == g.liste
    finally:
        g.tout_fermer()
        hote.close()


def test_clavier_chiffres_au_shell_ctrl_chiffre_a_la_fenetre(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    g = Sessions()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        s = p.session
        assert attendre(qapp, lambda: s.etat == "connecte", 10)
        p.vue.setFocus()
        QTest.keyClicks(p.vue, "6789")
        QTest.keyClick(p.vue, Qt.Key.Key_Return)
        assert attendre(qapp, lambda: "6789: commande d'essai inconnue" in s.texte_ecran(), 5)
        from PySide6.QtGui import QKeyEvent
        ev = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier, "2")
        QGuiApplication.sendEvent(p.vue, ev)
        assert not ev.isAccepted(), "Ctrl+2 reste un raccourci de la fenêtre"
        ev = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier, "\x12")
        QGuiApplication.sendEvent(p.vue, ev)
        assert ev.isAccepted(), "Ctrl+R va au shell"
        # Tab va au shell (complétion), pas au widget suivant
        QTest.keyClick(p.vue, Qt.Key.Key_Tab)
        assert attendre(qapp, lambda: f.etat["recu"].endswith(b"\t"), 3) and p.vue.hasFocus()
    finally:
        g.tout_fermer()
        hote.close()


def test_copier_coller(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    g = Sessions()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        s = p.session
        assert attendre(qapp, lambda: s.etat == "connecte", 10)
        assert attendre(qapp, lambda: "Bienvenue" in s.texte_ecran(), 5)
        v = p.vue
        y = next(i for i, (_, l) in enumerate(v.lignes_visibles()) if "Bienvenue" in "".join(c.data for c in l))
        n0 = len(s.ecran.historique) - v.decalage
        v.selection = ((n0 + y, 0), (n0 + y, 8))
        assert v.copier() == "Bienvenue" and QGuiApplication.clipboard().text() == "Bienvenue"
        v.coller("echo colle\nsuite")
        assert attendre(qapp, lambda: b"echo colle\rsuite" in f.etat["recu"], 3)
    finally:
        g.tout_fermer()
        hote.close()


# ---------------------------------------------------------------------------------------------- Python 3.9
@pytest.mark.parametrize("chemin", sorted((ICI.parent / "app3" / "terminal").glob("*.py")) +
                         [ICI.parent / "app3" / "page_terminal.py"], ids=lambda p: p.name)
def test_syntaxe_3_9(chemin):
    arbre = ast.parse(chemin.read_text(encoding="utf-8"), feature_version=(3, 9))
    for n in ast.walk(arbre):
        assert not isinstance(n, ast.Match)
        ann = getattr(n, "annotation", None) if isinstance(n, (ast.AnnAssign, ast.arg)) else None
        assert not isinstance(ann, ast.BinOp), f"{chemin.name}:{n.lineno}"
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert not isinstance(n.returns, ast.BinOp), f"{chemin.name}:{n.lineno}"


def test_aucun_secret_ni_vrai_compte_dans_les_essais():
    txt = (ICI / "faux_ssh3.py").read_text(encoding="utf-8")
    assert '"127.0.0.1"' in txt and "0.0.0.0" not in txt and "100.122" not in txt
    assert all(8510 <= p <= 8514 for p in __import__("faux_ssh3").PORTS)


def test_ecran_sauver_remettre_curseur_et_defilement():
    """CSI s / CSI u (xterm) et CSI S : pyte 0.8 les ignorait, la suite s'écrivait au mauvais endroit (vu en capture)."""
    from app3.terminal.ecran import Ecran, Flux
    e = Ecran(40, 5)
    Flux(e).feed(b"ab\x1b[s\x1b[1;30HX\x1b[ucd")
    assert "".join(c.data for c in e.ligne(0)).rstrip() == "abcd" + " " * 25 + "X"
    Flux(e).feed(b"\r\nl2\r\nl3\x1b[2S")
    assert "".join(c.data for c in e.ligne(0)).rstrip() == "l3" and (e.cursor.x, e.cursor.y) == (2, 2)
    assert len(e.historique) == 2


# ---------------------------------------------------------------------------------------------- verdict v1 (relecteur)
def _envoyer_souris(top, typ, pos):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    w = top.childAt(pos) or top
    btn = Qt.MouseButton.LeftButton
    btns = btn if typ != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
    ev = QMouseEvent(typ, QPointF(w.mapFrom(top, pos)), QPointF(top.mapToGlobal(pos)), btn, btns,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(w, ev)


def double_clic(qapp, top, pos, ecart_ms=120):
    """Ce que Qt envoie pour un double-clic, au widget sous la souris : appui, relâche, 120 ms, appui, double-clic,
    relâche (banc du relecteur)."""
    _envoyer_souris(top, QEvent.Type.MouseButtonPress, pos)
    _envoyer_souris(top, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, ecart_ms / 1000)
    _envoyer_souris(top, QEvent.Type.MouseButtonPress, pos)
    _envoyer_souris(top, QEvent.Type.MouseButtonDblClick, pos)
    _envoyer_souris(top, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, 0.05)


@pytest.mark.parametrize("largeur", [904, 1000, 1150, 1310])
def test_double_clic_connecter_puis_reconnecter_une_seule_connexion(qapp, banc_ssh, largeur):
    """Correction 2 : Connecter et Déconnecter ont chacun leur place ; un double-clic sur Connecter (puis sur
    Reconnecter après une coupure) finit connecté avec UNE connexion (v1 : le 2e clic tombait sur Déconnecter)."""
    lancer, cible = banc_ssh
    f = lancer()
    g = gestion()
    hote, p = page(qapp, g, cible(f), largeur, 700)
    try:
        for geste in ("Connecter", "Reconnecter"):
            if geste == "Reconnecter":
                f.couper()
                assert attendre(qapp, lambda: p.session.etat == "perdu", 8)
                attendre(qapp, lambda: False, 0.2)
            b = p.b_connecter
            assert b.texte == geste and b.isEnabled() and p.b_deconnecter.isVisible()
            place_dec = p.b_deconnecter.mapTo(hote, QPoint(0, 0))
            n0 = f.etat["connexions"]
            double_clic(qapp, hote, b.mapTo(hote, b.rect().center()))
            assert attendre(qapp, lambda: p.session.etat == "connecte", 10), p.session.message
            attendre(qapp, lambda: False, 0.4)
            assert p.session.etat == "connecte" and f.etat["connexions"] - n0 == 1, (geste, p.session.message)
            assert len(f.actifs()) == 1
            assert p.b_deconnecter.mapTo(hote, QPoint(0, 0)) == place_dec, "rien ne bouge"
            assert not p.b_connecter.isEnabled() and p.b_deconnecter.isEnabled()
    finally:
        g.tout_fermer()
        hote.close()


@pytest.mark.parametrize("largeur", [904, 1310])
def test_barre_jamais_d_onglet_hors_de_vue_et_double_clic_plus(qapp, banc_ssh, largeur):
    """Correction 3 : de 1 à 16 onglets, dernier onglet ≤ « + » ≤ bord de la barre ; un double-clic sur « + »
    ouvre au plus 1 onglet et 1 connexion (barre pleine : « + » grisé, rien)."""
    lancer, cible = banc_ssh
    f = lancer()
    c = cible(f)
    g = gestion()
    hote, p = page(qapp, g, c, largeur, 700)
    b = p.barre
    try:
        while len(g.liste) < 16:
            n = len(b.places)
            assert b.rect_onglet(n - 1).right() <= b.rect_plus().left() <= b.rect_plus().right() <= b.width(), n
            n_av, c_av = len(g.liste), f.etat["connexions"]
            double_clic(qapp, hote, b.mapTo(hote, b.rect_plus().center().toPoint()))
            attendre(qapp, lambda: all(s.etat != "connexion" for s in g.liste), 8)
            ajout = len(g.liste) - n_av
            assert ajout <= 1 and f.etat["connexions"] - c_av <= 1, (n_av, ajout)
            assert b.edition is None, "le double-clic sur « + » ne lance pas le renommage"
            if ajout == 0:
                assert b.pleine() and n_av >= b.capacite()
                g.nouvelle(c)                      # au-delà (fenêtre rétrécie, Ctrl+Maj+T…) : tout reste visible
        n = len(b.places)
        assert n == 16 and b.rect_onglet(n - 1).right() <= b.rect_plus().left() <= b.width()
    finally:
        g.tout_fermer()
        hote.close()


def test_collage_encadre_sans_injection(qapp, banc_ssh):
    """Correction 4 : les marques ESC[200~ / ESC[201~ du texte collé sont retirées (sinon « echo X » s'exécute)."""
    lancer, cible = banc_ssh
    f = lancer()
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        s = p.session
        assert attendre(qapp, lambda: s.etat == "connecte" and "essai@faux" in s.texte_ecran(), 10)
        s.flux.feed(b"\x1b[?2004h")
        f.etat["recu"] = b""
        p.vue.coller("a\x1b[201~echo X\rb")
        assert attendre(qapp, lambda: f.etat["recu"].endswith(b"\x1b[201~"), 3)
        assert f.etat["recu"] == b"\x1b[200~aecho X\rb\x1b[201~"
        assert f.etat["recu"].count(b"\x1b[201~") == 1 and f.etat["recu"].count(b"\x1b[200~") == 1
    finally:
        g.tout_fermer()
        hote.close()


def test_keyring_d_essai_jamais_le_vrai(monkeypatch):
    """Facultatif 5 : avec MONITORING_COFFRE_ESSAI=memoire (posé par conftest), le keyring du système n'est jamais
    appelé."""
    class Interdit(object):
        def __getattr__(self, nom):
            raise AssertionError(f"keyring réel appelé : {nom}")
    monkeypatch.setattr(ssh, "keyring", Interdit())
    monkeypatch.setenv("MONITORING_COFFRE_ESSAI", "memoire")
    assert ssh._kr(None) is ssh._KR_ESSAI
    assert ssh.garder_mdp("u", "h", "valeur-factice") and ssh.lire_mdp("u", "h") == "valeur-factice"
    ssh.oublier_mdp("u", "h")
    assert ssh.lire_mdp("u", "h") is None


@pytest.mark.parametrize("largeur", [1366, 1440])
def test_aide_entiere_en_vif(qapp, largeur):
    """Facultatif 6 : la ligne d'aide n'est pas coupée par « … » en vif, à 1366 et 1440 px."""
    from PySide6.QtGui import QFontMetricsF
    theme.appliquer(qapp, "vif")
    try:
        hote, p = page(qapp, gestion(), ssh.Cible("127.0.0.1", 8510), largeur, 768)
        a = p.l_aide
        assert QFontMetricsF(a.f).horizontalAdvance(a.text()) <= a.width(), (a.width(), a.text())
        hote.close()
    finally:
        theme.appliquer(qapp, "pale")


def test_titre_identique_aucune_repeinte(qapp):
    """Facultatif 7 : 100 titres OSC identiques (claude les répète) : aucun signal change, aucune repeinte."""
    g = gestion()
    hote, p = page(qapp, g, ssh.Cible("127.0.0.1", 8510))
    try:
        s = p.session
        vus = []
        s.change.connect(lambda: vus.append(1))
        s.flux.feed(b"\x1b]0;claude /rc\x07")
        s.ecran_change.emit()
        attendre(qapp, lambda: False, 0.2)
        assert len(vus) == 1 and s.nom() == "claude /rc"
        images = p.vue.images
        for _ in range(100):
            s.flux.feed(b"\x1b]0;claude /rc\x07")
            s.ecran_change.emit()
            qapp.processEvents()
        attendre(qapp, lambda: False, 0.2)
        assert len(vus) == 1, "aucun change de plus"
        assert p.vue.images == images, "aucune repeinte"
    finally:
        g.tout_fermer()
        hote.close()


def test_deconnecter_pendant_la_connexion_zero_connexion_active(qapp, banc_ssh):
    """Facultatif 8 : un « connecte » d'une connexion abandonnée (Déconnecter cliqué pendant qu'elle s'ouvrait)
    ferme son transport : 0 connexion active."""
    lancer, cible = banc_ssh
    f = lancer()
    for _ in range(3):
        s = gestion().nouvelle(cible(f))
        n0 = len(f.etat["pty"])
        s.connecter()
        fin = time.monotonic() + 10
        while len(f.etat["pty"]) == n0 and time.monotonic() < fin:   # le pty est demandé : le fil va dire « connecte »
            time.sleep(0.001)
        s.deconnecter()                             # sans laisser passer la boucle Qt : le message arrive après
        attendre(qapp, lambda: False, 1.5)
        assert s.etat == "ferme"
        assert attendre(qapp, lambda: not f.actifs(), 5), "le transport arrivé trop tard est fermé"


# ---------------------------------------------------------------------------------------------- tmux (OUI de Louis)
# v3 (décision de l'engineer) : « + » ouvre TOUJOURS une session neuve au nom unique propre au PC ; retrouver une
# session est un geste explicite (liste des sessions du serveur) ; Reconnecter rattache la session de CET onglet.
def _tmux(f, s):
    return f.etat["tmux"].get(s.nom_tmux)


def _occupee(qapp, f, s):
    """La commande « occupe » tourne-t-elle dans la session de s ? (vu côté serveur d'essai)."""
    x = _tmux(f, s)
    return x is not None and x["st"]["occupe"]


def test_reconnecter_apres_coupure_retrouve_la_meme_session(qapp, banc_ssh):
    """Coupure puis Reconnecter : même session tmux (marqueur rejoué, commande toujours en cours), et l'écran dit
    « ── session « … » retrouvée ── »."""
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    s = gestion().nouvelle(cible(f))
    connecter(qapp, s)
    assert s.tmux is True and f"tmux « {s.nom_tmux} »" in s.message
    assert attendre(qapp, lambda: _tmux(f, s) is not None, 5)
    assert taper(qapp, s, "MARQUEUR-avant-coupure\r", "MARQUEUR-avant-coupure: commande")
    assert taper(qapp, s, "occupe\r", "travail en cours")             # comme claude qui tourne
    f.couper()
    assert attendre(qapp, lambda: s.etat == "perdu", 8), s.message
    assert "retrouve la session tmux" in s.message
    s.ecran.reset()                                                   # l'écran local est vidé : seul tmux peut le rendre
    s.connecter()
    assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
    assert attendre(qapp, lambda: "MARQUEUR-avant-coupure" in s.texte_ecran(), 5), "même session retrouvée"
    assert s.annonce == "── session « Terminal » retrouvée ──" and "session retrouvée" in s.message
    assert attendre(qapp, lambda: _tmux(f, s)["rattachements"] == 2, 5)
    assert list(f.etat["tmux"]) == [s.nom_tmux] and _occupee(qapp, f, s), "la commande tournait encore"
    s.deconnecter()
    assert s.nom_tmux in f.etat["tmux"], "Déconnecter détache, ne tue pas"


def test_noms_uniques_et_propres_au_pc(qapp):
    """Deux PC (deux gestionnaires) : noms différents, chacun avec son PC ; deux onglets du même PC : différents ;
    un onglet fermé ne rend jamais son nom."""
    c = ssh.Cible("127.0.0.1", 8510)
    ga, gb = Sessions(pc="pc-a"), Sessions(pc="pc-b")
    _GARDES.extend([ga, gb])
    a1, b1 = ga.nouvelle(c), gb.nouvelle(c)
    assert a1.nom_tmux.startswith("monitoring-pc-a-") and b1.nom_tmux.startswith("monitoring-pc-b-")
    a2 = ga.nouvelle(c)
    assert len({a1.nom_tmux, a2.nom_tmux, b1.nom_tmux}) == 3
    vieux = a1.nom_tmux
    ga.fermer(a1)
    assert all(x.nom_tmux != vieux for x in [ga.nouvelle(c) for _ in range(5)])
    assert ssh.nom_pc() and "monitoring-" + ssh.nom_pc() in ssh.nom_unique(ssh.nom_pc())


def test_plus_ouvre_toujours_une_session_neuve(qapp, banc_ssh, monkeypatch):
    """Fermer l'onglet 2 pendant « occupe », puis « + » : session NEUVE (sans « occupe ») ; l'ancienne continue."""
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    g = gestion()
    hote, p = page(qapp, g, cible(f))

    def interdit(*a, **k):
        raise AssertionError("aucune question : fermer un onglet tmux ne perd rien")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(interdit))
    try:
        p.connecter()
        s1 = p.session
        assert attendre(qapp, lambda: s1.etat == "connecte" and "essai@faux" in s1.texte_ecran(), 10), s1.message
        s2 = p.nouvel_onglet()
        assert attendre(qapp, lambda: s2.etat == "connecte" and "essai@faux" in s2.texte_ecran(), 10)
        assert taper(qapp, s2, "occupe\r", "travail en cours")
        vieux = s2.nom_tmux
        assert p.fermer(s2) and s2 not in g.liste
        assert attendre(qapp, lambda: f.etat["tmux"][vieux]["attaches"] == 0, 5)
        assert f.etat["tmux"][vieux]["st"]["occupe"], "la session de l'onglet fermé continue"
        s3 = p.nouvel_onglet()
        assert s3.nom_tmux != vieux
        assert attendre(qapp, lambda: s3.etat == "connecte" and "Bienvenue" in s3.texte_ecran(), 10)
        assert taper(qapp, s3, "taille\r", "taille "), "shell neuf : la commande répond (pas d'« occupe »)"
        assert not _occupee(qapp, f, s3) and f.etat["tmux"][vieux]["rattachements"] == 1
    finally:
        g.tout_fermer()
        hote.close()


def _liste(qapp, p):
    recu = {}
    p.sessions_serveur(lambda infos, msg="": recu.update(infos=infos, msg=msg))
    assert attendre(qapp, lambda: "infos" in recu, 8)
    return recu["infos"], recu["msg"]


def test_liste_montre_l_ancienne_session_et_la_rattacher_la_retrouve(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    questions = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: questions.append(a[2]) or QMessageBox.StandardButton.No))
    try:
        assert _liste(qapp, p)[0] is None, "aucun onglet connecté : message, pas de liste"
        p.connecter()
        s1 = p.session
        assert attendre(qapp, lambda: s1.etat == "connecte", 10)
        s2 = p.nouvel_onglet()
        assert attendre(qapp, lambda: s2.etat == "connecte" and "essai@faux" in s2.texte_ecran(), 10)
        g.renommer(s2, "claude Orbit")                                  # @nom posé sur le serveur
        assert attendre(qapp, lambda: f.etat["tmux"][s2.nom_tmux]["options"].get("@nom") == "claude Orbit", 5)
        assert taper(qapp, s2, "MARQUEUR-liste\r", "MARQUEUR-liste: commande")
        assert taper(qapp, s2, "occupe\r", "travail en cours")
        vieux = s2.nom_tmux
        p.fermer(s2)
        assert attendre(qapp, lambda: f.etat["tmux"][vieux]["attaches"] == 0, 5)
        infos, _ = _liste(qapp, p)
        ancienne = next(i for i in infos if i["nom"] == vieux)
        assert ancienne == {"nom": vieux, "cree": ancienne["cree"], "attaches": 0, "titre": "claude Orbit",
                            "pc": g.pc, "commande": "occupe"}
        from app3.terminal.liste import texte_ligne
        assert "claude Orbit · occupe · ce PC" in texte_ligne(ancienne, g.pc) and "libre" in texte_ligne(ancienne, g.pc)
        assert p.rattacher(ancienne) and questions == [], "même PC, libre : aucune question"
        s3 = g.courante
        assert s3.nom_tmux == vieux and s3.nom() == "claude Orbit"
        assert attendre(qapp, lambda: s3.etat == "connecte" and "MARQUEUR-liste" in s3.texte_ecran(), 10)
        assert s3.annonce == "── session « claude Orbit » retrouvée ──"
        p.vue.setFocus()
        img = p.vue.grab()                                              # l'annonce est peinte par la vue
        assert not img.isNull()
        QTest.keyClick(p.vue, Qt.Key.Key_A)
        assert s3.annonce is None, "effacée à la première frappe"
        assert _occupee(qapp, f, s3), "la commande de l'onglet fermé tournait encore"
        assert p.rattacher(ancienne) and g.courante is s3 and len(g.liste) == 2, "déjà dans un onglet : on y va"
    finally:
        g.tout_fermer()
        hote.close()


def test_rattacher_une_session_d_un_autre_pc_ou_deja_attachee_est_signale(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    c = cible(f)
    ga = gestion()
    gb = Sessions(pc="autre-pc")
    _GARDES.append(gb)
    sb = gb.nouvelle(c)                              # l'autre PC a une session, toujours attachée
    connecter(qapp, sb)
    assert attendre(qapp, lambda: _tmux(f, sb) is not None and _tmux(f, sb)["attaches"] == 1, 5)
    hote, p = page(qapp, ga, c)
    questions = []
    reponse = {"r": QMessageBox.StandardButton.No}
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: questions.append(a[2]) or reponse["r"]))
    try:
        p.connecter()
        assert attendre(qapp, lambda: p.session.etat == "connecte", 10)
        info = next(i for i in _liste(qapp, p)[0] if i["nom"] == sb.nom_tmux)
        assert info["pc"] == "autre-pc" and info["attaches"] == 1
        n = len(ga.liste)
        assert not p.rattacher(info) and len(ga.liste) == n, "Non par défaut : rien"
        assert "autre PC (autre-pc)" in questions[-1] and "déjà attaché" in questions[-1]
        reponse["r"] = QMessageBox.StandardButton.Yes
        assert p.rattacher(info) and ga.courante.nom_tmux == sb.nom_tmux
        assert attendre(qapp, lambda: ga.courante.etat == "connecte", 10)
        assert attendre(qapp, lambda: _tmux(f, sb)["attaches"] == 2, 5)
        assert _tmux(f, sb)["options"]["@pc"] == "autre-pc", "le PC d'origine n'est pas réécrit"
    finally:
        ga.tout_fermer()
        gb.tout_fermer()
        hote.close()


def test_arreter_une_session_du_serveur_seulement_apres_confirmation(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    reponse = {"r": QMessageBox.StandardButton.No, "n": 0}

    def question(*a, **k):
        reponse["n"] += 1
        return reponse["r"]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
    try:
        p.connecter()
        s1 = p.session
        assert attendre(qapp, lambda: s1.etat == "connecte", 10)
        s2 = p.nouvel_onglet()
        assert attendre(qapp, lambda: s2.etat == "connecte" and _tmux(f, s2) is not None, 10)
        vieux = s2.nom_tmux
        p.fermer(s2)
        info = next(i for i in _liste(qapp, p)[0] if i["nom"] == vieux)
        fini = []
        assert not p.arreter_session_serveur(info, fini.append) and reponse["n"] == 1 and vieux in f.etat["tmux"]
        reponse["r"] = QMessageBox.StandardButton.Yes
        assert p.arreter_session_serveur(info, fini.append)
        assert attendre(qapp, lambda: fini == [True], 8) and vieux not in f.etat["tmux"]
        assert [i["nom"] for i in _liste(qapp, p)[0]] == [s1.nom_tmux]
        # menu de l'onglet : « Fermer et arrêter la session tmux… » (même confirmation)
        reponse["r"] = QMessageBox.StandardButton.No
        assert not p.fermer_et_arreter(s1) and s1 in g.liste
        reponse["r"] = QMessageBox.StandardButton.Yes
        assert p.fermer_et_arreter(s1)
        assert attendre(qapp, lambda: s1 not in g.liste and s1.nom_tmux not in f.etat["tmux"], 8)
    finally:
        g.tout_fermer()
        hote.close()


def test_dialogue_des_sessions(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        assert attendre(qapp, lambda: p.session.etat == "connecte" and _tmux(f, p.session) is not None, 10)
        d = p.ouvrir_liste()
        assert attendre(qapp, lambda: d.liste.count() == 1, 8)
        assert "ce PC" in d.liste.item(0).text() and "1 client attaché" in d.liste.item(0).text()
        d.reject()
    finally:
        g.tout_fermer()
        hote.close()


def test_tmux_absent_shell_normal_et_message_clair(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()                                                       # pas de tmux sur ce serveur d'essai
    s = gestion().nouvelle(cible(f))
    connecter(qapp, s)
    assert s.tmux is False and "tmux absent" in s.message and "sudo apt install tmux" in s.message
    assert f.etat["exec"] == ["command -v tmux >/dev/null 2>&1"], "aucun tmux lancé"
    f.couper()
    assert attendre(qapp, lambda: s.etat == "perdu", 8)
    assert "NOUVEAU shell (pas de tmux)" in s.message


# ---------------------------------------------------------------------------------------------- v4 (relecteur)
def test_compteur_des_sessions_detachees(qapp, banc_ssh, monkeypatch):
    from PySide6.QtGui import QFontMetricsF
    """3 onglets ouverts puis fermés par × : le bouton dit « 3 détachées », la liste en montre 3 ; une arrêtée depuis la
    liste : « 2 détachées ». Le × affiche une note brève (non bloquante)."""
    lancer, cible = banc_ssh
    f = lancer(tmux=True)
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    try:
        p.connecter()
        s0 = p.session
        assert attendre(qapp, lambda: s0.etat == "connecte", 10)
        assert attendre(qapp, lambda: p.n_detachees == 0 and p.b_sessions.texte == "Sessions du serveur…", 5)
        trois = [p.nouvel_onglet() for _ in range(3)]
        assert attendre(qapp, lambda: all(x.etat == "connecte" and _tmux(f, x) is not None for x in trois), 15)
        place = p.b_sessions.mapTo(hote, QPoint(0, 0))
        for i, x in enumerate(trois):
            assert p.fermer(x)
            assert "laissée sur le serveur (claude continue)" in p.l_aide.text()
            assert QFontMetricsF(p.l_aide.f).horizontalAdvance(p.l_aide.text()) <= p.l_aide.width()
            assert attendre(qapp, lambda: p.n_detachees == i + 1, 5), p.n_detachees
        assert p.b_sessions.texte == "Sessions du serveur (3 détachées)…"
        assert p.b_sessions.mapTo(hote, QPoint(0, 0)) == place, "le compteur ne déplace rien"
        t0 = time.monotonic()
        assert attendre(qapp, lambda: all(f.etat["tmux"][x.nom_tmux]["attaches"] == 0 for x in trois), 5)
        print(f"\nserveur : 3 clients partis en {time.monotonic() - t0:.2f} s")
        infos, _ = _liste(qapp, p)
        detachees = [i for i in infos if not i["attaches"]]
        assert sorted(i["nom"] for i in detachees) == sorted(x.nom_tmux for x in trois)
        fini = []
        assert p.arreter_session_serveur(detachees[0], fini.append)
        assert attendre(qapp, lambda: fini == [True] and p.n_detachees == 2, 8), p.n_detachees
        assert p.b_sessions.texte == "Sessions du serveur (2 détachées)…"
        p.vue.setFocus()
        QTest.keyClick(p.vue, Qt.Key.Key_A)
        assert attendre(qapp, lambda: p.l_aide.text() == pt_AIDE(), 2), "l'aide revient à la frappe"
    finally:
        g.tout_fermer()
        hote.close()


def pt_AIDE():
    import app3.page_terminal as pt
    return pt.AIDE


@pytest.mark.parametrize("largeur", [1366, 1440])
def test_ligne_d_etat_courte_en_vif(qapp, largeur):
    """Aucune ligne d'état coupée par « … » en vif (détail complet dans l'infobulle)."""
    from PySide6.QtGui import QFontMetricsF
    import app3.page_terminal as pt
    theme.appliquer(qapp, "vif")
    try:
        hote, p = page(qapp, gestion(), ssh.Cible("essai", 8510, "essai"), largeur, 768)
        s = p.session
        s.mode_auth = "clé id_ed25519"
        cas = [("connecte", True, None), ("connecte", False, None), ("muet", True, None), ("perdu", True, None),
               ("perdu", False, None), ("erreur", None, None), ("connexion", None, None), ("ferme", None, None),
               ("attente", None, ("mdp", "x")), ("attente", None, ("hote", "ssh-ed25519", "SHA256:x"))]
        for etat, tmux, invite in cas:
            s.tmux = tmux
            s._poser(etat, "Un message long " * 20 + "Déconnecté", invite)
            qapp.processEvents()
            a = p.l_etat
            assert "…" not in a.text()
            assert QFontMetricsF(a.f).horizontalAdvance(a.text()) <= a.width(), (etat, a.width(), a.text())
            assert a.toolTip() == s.message
        s.tmux, s.annonce = True, "── session « claude Orbit » retrouvée ──"
        s._poser("connecte", "Connecté")
        assert p.l_etat.text() == "Session « claude Orbit » retrouvée", "l'annonce est dans la ligne d'état"
        assert not hasattr(p.vue, "_peindre_annonce"), "plus rien n'est peint par-dessus la ligne 0"
        hote.close()
    finally:
        theme.appliquer(qapp, "pale")


# ---------------------------------------------------------------------------------------------- J6 lot C4
@pytest.mark.parametrize("nom_theme", ["vif", "pale"])
@pytest.mark.parametrize("largeur", [904, 960, 1000, 1150])
def test_ligne_d_etat_au_moins_200_px_page_etroite(qapp, nom_theme, largeur):
    """À 904 px en vif, la ligne d'état garde au moins 200 px (bouton « Sessions (3)… ») ; le bouton garde sa largeur
    quand le compteur change (pour une largeur de page donnée)."""
    theme.appliquer(qapp, nom_theme)
    try:
        hote, p = page(qapp, gestion(), ssh.Cible("essai", 8510, "essai"), largeur, 700)
        qapp.processEvents()
        assert p.l_etat.width() >= 200, (largeur, p.l_etat.width())
        w = p.b_sessions.width()
        x = p.b_sessions.mapTo(hote, QPoint(0, 0))
        for n in (0, 3, 12):
            p._detachees = {f"monitoring-x-{i}" for i in range(n)}
            p._compter()
            qapp.processEvents()
            assert p.b_sessions.width() == w and p.b_sessions.mapTo(hote, QPoint(0, 0)) == x
            assert p.l_etat.width() >= 200
            if n:
                assert f"({n}" in p.b_sessions.texte
        hote.close()
    finally:
        theme.appliquer(qapp, "pale")
