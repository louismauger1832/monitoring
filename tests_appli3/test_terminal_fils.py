"""Terminal 3.0 (J6 lot C4) : une session n'est détruite qu'une fois TOUS ses fils (connexion, lecture, écriture,
veille, sondes, commandes tmux) arrêtés. Sinon un fil peut émettre sur un objet Qt détruit (erreur de segmentation
possible avec PySide). Lancer avec -X faulthandler :

    QT_QPA_PLATFORM=offscreen venv/bin/python -X faulthandler -m pytest -q tests_appli3/test_terminal_fils.py

Échoue sur la v4 : deleteLater() tout de suite, fils encore vivants (et RuntimeError attrapés en silence).
Faux serveur d'essai seulement (127.0.0.1:8510-8514, compte et clé d'essai).
"""
import random
import threading
import time

from PySide6.QtWidgets import QMessageBox

from PySide6.QtCore import QEvent

from conftest import attendre as _attendre
from test_terminal import banc_ssh, gestion, page  # noqa: F401  (fixture)
from app3.terminal import ssh


def attendre(qapp, cond, delai):
    """Comme la vraie boucle Qt : les destructions différées (deleteLater) sont faites à chaque tour."""
    def c():
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        return cond()
    return _attendre(qapp, c, delai)


def _proprietaire(cible):
    """Session à qui appartient la fonction d'un fil : méthode liée, ou fermeture qui la contient."""
    s = getattr(cible, "__self__", None)
    if isinstance(s, ssh.Session):
        return s
    for c in getattr(cible, "__closure__", None) or ():
        try:
            v = c.cell_contents
        except ValueError:
            continue
        if isinstance(v, ssh.Session):
            return v
    return None


def test_50_onglets_fermes_pendant_yes_aucun_fil_ne_survit_a_sa_session(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer()
    c = cible(f)
    fils = []                                       # (fil, session propriétaire)
    init = threading.Thread.__init__

    def init_suivi(self, *a, **k):
        init(self, *a, **k)
        o = _proprietaire(k.get("target") or (a[1] if len(a) > 1 else None))
        if o is not None:
            fils.append((self, o))
    monkeypatch.setattr(threading.Thread, "__init__", init_suivi)
    erreurs = []
    monkeypatch.setattr(threading, "excepthook", lambda args: erreurs.append(args.exc_value))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    attrapees = []
    vrai = ssh.Session._dire

    g = gestion()
    hote, p = page(qapp, g, c)
    survivants, detruites = [], []

    def suivre(s):
        def detruite(*_a):
            detruites.append(s)
            survivants.extend((t, s) for (t, o) in fils if o is s and t.is_alive())
        s.destroyed.connect(detruite)

    try:
        random.seed(5)
        ouvertes = []
        for lot in range(10):
            lot_s = [p.nouvel_onglet() for _ in range(5)]
            for s in lot_s:
                suivre(s)
                ouvertes.append(s)
            p.fermer(lot_s[0])                       # fermé PENDANT la connexion
            attendre(qapp, lambda: all(s.etat == "connecte" for s in lot_s[1:]), 10)
            for s in lot_s[1:]:
                s.envoyer(b"yes\r")
            attendre(qapp, lambda: False, random.uniform(0.05, 0.6))
            for s in lot_s[1:]:
                p.fermer(s)                          # fermés PENDANT le flot
                attendre(qapp, lambda: False, 0.01)  # la boucle tourne (destructions différées comprises)
        assert len(ouvertes) == 50
        assert attendre(qapp, lambda: len(detruites) == 50, 30), f"{len(detruites)} sessions détruites sur 50"
        attendre(qapp, lambda: False, 0.5)
        assert survivants == [], f"{len(survivants)} fils encore vivants quand leur session a été détruite"
        assert erreurs == [], erreurs[:3]
        assert attrapees == []
        assert sum(1 for t, _o in fils if t.is_alive()) == 0, "tous les fils des sessions fermées sont arrêtés"
    finally:
        g.tout_fermer()
        hote.close()
    del vrai


def test_aucun_runtime_error_attrape_dans_le_code():
    """Plus besoin d'attraper « session détruite » : elle ne peut pas l'être avant la fin de ses fils."""
    import inspect
    src = inspect.getsource(ssh)
    assert "session détruite" not in src and "Signal source has been deleted" not in src
    assert src.count("except RuntimeError") == 0


def test_sortie_de_l_appli_attend_les_fils_bornee(qapp, banc_ssh):
    """tout_fermer (sortie de l'appli) déconnecte et attend la fin des fils, 2 s au plus."""
    lancer, cible = banc_ssh
    f = lancer()
    g = gestion()
    ss = [g.nouvelle(cible(f)) for _ in range(3)]
    for s in ss:
        s.connecter()
    assert attendre(qapp, lambda: all(s.etat == "connecte" for s in ss), 10)
    for s in ss:
        s.envoyer(b"yes\r")
    attendre(qapp, lambda: False, 0.3)
    t0 = time.monotonic()
    g.tout_fermer()
    assert time.monotonic() - t0 <= 2.5
    assert all(s.fils_actifs() == 0 for s in ss), [s.fils_actifs() for s in ss]
