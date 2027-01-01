"""Terminal 3.0 (J5 lot T, correction 1 du relecteur) : gros débit (`yes`, `cat` de 10 Mo) sans figer l'appli.

Critères (verdict v1) : tampon ≤ 1 Mo en permanence ; RSS + 30 Mo au plus ; retard d'un QTimer de 20 ms ≤ 100 ms ;
invite revenue ≤ 5 s après Ctrl+C (10 s de flot pour chacun) ; pendant le `cat`, l'onglet Vue d'ensemble reste
utilisable (changement de page, même retard borné). Le débit est celui de pyte (Python pur) : le serveur est ralenti
par la fenêtre SSH, rien ne s'accumule chez nous. Échoue sur la version 1 (tampon de 44 Mo, boucle figée 1 à 2 s, Ctrl+C sans effet en 121 s).
Faux serveur d'essai seulement (127.0.0.1:8510-8514, compte et clé d'essai).
"""
import time

from PySide6.QtCore import QTimer

from conftest import attendre
from test_terminal import banc_ssh, gestion, page  # noqa: F401  (fixture)


def rss_mo():
    with open("/proc/self/status") as f:
        for l in f:
            if l.startswith("VmRSS"):
                return int(l.split()[1]) / 1024.0
    return 0.0


class Sonde(object):
    """QTimer de 20 ms : retard maximal entre deux tics, tampon maximal de la session."""

    def __init__(self, s):
        self.s = s
        self.retard = 0.0
        self.tampon = 0
        self.der = time.monotonic()
        self.t = QTimer()
        self.t.setInterval(20)
        self.t.timeout.connect(self.tic)
        self.t.start()

    def tic(self):
        t = time.monotonic()
        self.retard = max(self.retard, t - self.der - 0.020)
        self.der = t
        self.tampon = max(self.tampon, len(self.s._tampon))       # lu sans verrou : une mesure suffit

    def remettre(self):
        self.retard, self.tampon, self.der = 0.0, 0, time.monotonic()


def test_yes_puis_ctrl_c(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer()
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        s = p.session
        assert attendre(qapp, lambda: s.etat == "connecte" and "essai@faux" in s.texte_ecran(), 10), s.message
        attendre(qapp, lambda: False, 0.5)
        rss0 = rss_mo()
        sonde = Sonde(s)
        s.envoyer(b"yes\r")
        attendre(qapp, lambda: False, 10)
        assert f.etat.get("envoye", 0) > 60e3, "le flot a bien coulé"
        tc = time.monotonic()
        s.envoyer(b"\x03")
        assert attendre(qapp, lambda: "FIN_YES" in s.texte_ecran() and "essai@faux" in s.texte_ecran().split(
            "FIN_YES")[-1], 15), "invite revenue après Ctrl+C"
        delai = time.monotonic() - tc
        print(f"\nyes : envoyé {f.etat['envoye'] / 1e6:.1f} Mo ; tampon max {sonde.tampon / 1e3:.0f} Ko ; retard max "
              f"{sonde.retard * 1000:.0f} ms ; RSS +{rss_mo() - rss0:.1f} Mo ; invite {delai:.1f} s après Ctrl+C")
        assert sonde.tampon <= 1024 * 1024
        assert sonde.retard <= 0.100
        assert rss_mo() - rss0 <= 30
        assert delai <= 5.0
    finally:
        g.tout_fermer()
        hote.close()


def test_cat_10_mo_vue_d_ensemble_utilisable(qapp, banc_ssh, monkeypatch):
    lancer, cible = banc_ssh
    f = lancer()
    c = cible(f)
    import app3.page_terminal as pt
    from app3.terminal import sessions as mod_sessions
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
        assert attendre(qapp, lambda: s.etat == "connecte" and "essai@faux" in s.texte_ecran(), 10), s.message
        # référence : le même changement de page SANS flot (après un premier aller-retour)
        fen.aller("vue", anime=False)
        qapp.processEvents()
        fen.aller("terminal", anime=False)
        attendre(qapp, lambda: False, 0.3)
        tr = time.monotonic()
        fen.aller("vue", anime=False)
        qapp.processEvents()
        reference = time.monotonic() - tr
        fen.aller("terminal", anime=False)
        attendre(qapp, lambda: False, 0.5)
        rss0 = rss_mo()
        sonde = Sonde(s)
        t0 = time.monotonic()
        s.envoyer(b"cat10\r")
        attendre(qapp, lambda: False, 3)
        retard_terminal = sonde.retard
        # Louis va sur la Vue d'ensemble pendant le flot : le changement est immédiat et la boucle reste vive
        sonde.remettre()
        ta = time.monotonic()
        fen.aller("vue", anime=False)
        qapp.processEvents()
        bascule = time.monotonic() - ta
        assert fen.courant == "vue" and fen.pages["vue"].isVisible()
        sonde.remettre()
        attendre(qapp, lambda: False, 3)
        retard_vue = sonde.retard
        fen.aller("terminal", anime=False)
        attendre(qapp, lambda: False, 0.5)
        sonde.remettre()                          # le changement de page lui-même est mesuré à part (bascule)
        attendre(qapp, lambda: False, 3.5)
        envoye = f.etat.get("envoye", 0)
        tc = time.monotonic()
        s.envoyer(b"\x03")
        fini = attendre(qapp, lambda: "FIN_CAT" in s.texte_ecran() and "essai@faux" in s.texte_ecran().split(
            "FIN_CAT")[-1], 15)
        delai = time.monotonic() - tc
        print(f"\ncat 10 Mo : envoyé {envoye / 1e6:.2f} Mo en {tc - t0:.0f} s ; tampon max {sonde.tampon / 1e3:.0f} Ko ;"
              f" retard max terminal {retard_terminal * 1000:.0f} ms, Vue {retard_vue * 1000:.0f} ms, bascule "
              f"{bascule * 1000:.0f} ms (sans flot : {reference * 1000:.0f} ms) ; RSS +{rss_mo() - rss0:.1f} Mo ; invite "
              f"{delai:.1f} s après Ctrl+C ; historique "
              f"{len(s.ecran.historique)} lignes")
        assert fini and delai <= 5.0
        assert envoye > 150e3, "le flot a bien coulé"
        assert sonde.tampon <= 1024 * 1024
        assert max(retard_terminal, retard_vue, sonde.retard) <= 0.100
        assert rss_mo() - rss0 <= 30
        assert s.etat == "connecte"
    finally:
        mod_sessions.sessions().tout_fermer()
        fen.close()
