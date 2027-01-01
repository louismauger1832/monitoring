"""Client réseau (client.py) contre un FAUX relais scripté, qui écrit le flux avec l'écrivain du vrai relais
(monitoring_v3.EcrivainFlux de ~/essais/mv3b) : gzip en flux, chunked, coupures, silences, jeton refusé."""
import gzip
import importlib.util
import json
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app3 import client
from app3.etat import appliquer
from banc import CODE_RELAIS
from conftest import exiger_code_serveur

try:
    exiger_code_serveur(CODE_RELAIS / "monitoring_v3.py")
except pytest.skip.Exception as e:      # GitHub Actions : tout le fichier dépend du relais privé
    pytest.skip(str(e), allow_module_level=True)
_spec = importlib.util.spec_from_file_location("mv3_client", str(CODE_RELAIS / "monitoring_v3.py"))
mv3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mv3)

JETON = "jeton-de-test-" + "x" * 20


# ------------------------------------------------------------------ décodage
def flux_octets(messages, compresse):
    sortie = []
    e = mv3.EcrivainFlux(sortie.append, compresse)
    for m in messages:
        e.message(m)
    return e, sortie


def dechunker(blocs):
    """Corps sans le découpage chunked (ce que http.client rend), morceau par morceau."""
    for b in blocs:
        taille, _, reste = b.partition(b"\r\n")
        yield reste[:int(taille, 16)]


@pytest.mark.parametrize("compresse", [True, False])
def test_decodeur_morceaux_quelconques(compresse):
    r = random.Random(5)
    messages = [dict({"v": 3, "seq": 0, "cpu": {"pct": 1.0}}, _flux={"complet": True})]
    messages += [{"seq": i, "cpu": {"pct": r.random() * 100}, "texte": "é" * r.randint(0, 50)} for i in range(1, 200)]
    messages.append({"_battement": 123.4})
    _, blocs = flux_octets(messages, compresse)
    corps = b"".join(dechunker(blocs))
    d = client.DecodeurFlux(compresse)
    recus, i = [], 0
    while i < len(corps):                      # découpage au hasard, au milieu des lignes et des blocs gzip
        n = r.randint(1, 700)
        recus += d.pousser(corps[i:i + n])
        i += n
    assert recus == messages


def test_decodeur_ligne_illisible():
    d = client.DecodeurFlux(False)
    with pytest.raises(client.ErreurRelais) as ex:
        d.pousser(b'{"a": 1}\n{pas du json}\n')
    assert ex.value.genre == "format"


def test_classer():
    assert client.classer({"_flux": {"complet": True}, "v": 3}) == ("complet", {"v": 3})
    assert client.classer({"_battement": 1.0}) == ("battement", {})
    assert client.classer({"_fin": "trop lent"})[0] == "fin"
    assert client.classer({"cpu": {"pct": 2}}) == ("diff", {"cpu": {"pct": 2}})


def test_adresses():
    assert client.decouper_adresse("100.1.2.3:8095") == (False, "100.1.2.3", 8095)
    assert client.decouper_adresse("https://x.ts.net/") == (True, "x.ts.net", 443)
    for mauvais in ("", "http://", "http://h:99999"):
        with pytest.raises(client.ErreurRelais):
            client.decouper_adresse(mauvais)


def test_jeton_jamais_dans_repr_ni_signature():
    c = client.Connexion("http://127.0.0.1:1", JETON, lambda *a: None, lambda *a: None)
    assert JETON not in repr(c) and JETON not in str(vars(c).get("relais"))
    assert all(JETON not in v for v in client.signature("3.0").values())


# ------------------------------------------------------------------ faux relais scripté
class FauxRelais:
    """Scénario : liste de connexions ; chacune = liste de messages du flux puis fin (« coupe », « silence », « fin »).
    Chaque nouvelle connexion au flux prend le scénario suivant (le dernier se répète)."""

    def __init__(self, scenarios, code_instantane=200):
        self.scenarios = scenarios
        self.code_instantane = code_instantane
        self.n_flux = 0
        self.n_instantane = 0
        self.arret = threading.Event()
        faux = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.headers.get("Authorization") != "Bearer " + JETON:
                    self.send_response(401)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path == "/v3/instantane":
                    faux.n_instantane += 1
                    corps = gzip.compress(json.dumps({"v": 3, "seq": -1, "source": "instantane"}).encode())
                    self.send_response(faux.code_instantane)
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Content-Length", str(len(corps)))
                    self.end_headers()
                    self.wfile.write(corps)
                    return
                i = min(faux.n_flux, len(faux.scenarios) - 1)
                faux.n_flux += 1
                messages, fin = faux.scenarios[i]
                self.protocol_version = "HTTP/1.1"
                self.close_connection = True
                self.send_response(200)
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Connection", "close")
                self.end_headers()
                e = mv3.EcrivainFlux(self.wfile.write, True)
                try:
                    for m in messages:
                        e.message(m)
                        self.wfile.flush()
                        time.sleep(0.01)
                    if fin == "silence":
                        faux.arret.wait(5)
                    elif fin == "fin":
                        e.finir()
                    # « coupe » : on ferme sans le morceau final (coupure brutale)
                except OSError:
                    pass

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.serveur.daemon_threads = True
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()
        self.url = f"http://127.0.0.1:{self.serveur.server_address[1]}"

    def fermer(self):
        self.arret.set()
        self.serveur.shutdown()
        self.serveur.server_close()


def complet(seq, **x):
    return dict({"v": 3, "seq": seq, "cpu": {"pct": float(seq)}}, _flux={"complet": True}, **x)


class Journal:
    def __init__(self):
        self.etat, self.genres, self.signaux, self.verrou = {}, [], [], threading.Lock()

    def recevoir(self, g, d):
        with self.verrou:
            self.genres.append(g)
            if g == "complet":
                self.etat = dict(d)
            elif g == "diff":
                appliquer(self.etat, d)

    def signaler(self, e, info):
        with self.verrou:
            self.signaux.append((e, dict(info)))


def attendre(cond, delai=10):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_coupure_reprise_sans_difference_sautee():
    """Connexion 1 : complet + 3 diffs puis coupure brutale. Connexion 2 : nouvel état complet + 2 diffs.
    Rien de la connexion 1 ne fuit dans l'état final ; l'ordre est respecté ; reprise en ~1 s."""
    s1 = [complet(1), {"seq": 2, "cpu": {"pct": 2.0}}, {"seq": 3, "a": 1}, {"seq": 4}]
    s2 = [complet(10, b=2), {"seq": 11}, {"seq": 12, "cpu": {"pct": 12.0}}]
    f = FauxRelais([(s1, "coupe"), (s2, "silence")])
    j = Journal()
    c = client.Connexion(f.url, JETON, j.recevoir, j.signaler, delais=(0.2, 0.4))
    try:
        c.demarrer()
        assert attendre(lambda: j.etat.get("seq") == 12)
        assert j.etat == {"v": 3, "seq": 12, "cpu": {"pct": 12.0}, "b": 2}, "rien de la 1re connexion ne reste"
        # chaque connexion : 1er envoi du flux (complet), puis les diffs ; jamais /v3/instantane en plus
        assert j.genres[:4] == ["complet", "diff", "diff", "diff"]
        assert j.genres[4:] == ["complet", "diff", "diff"]
        etats = [e for e, _ in j.signaux]
        assert etats[:4] == ["connexion", "en_ligne", "hors_ligne", "connexion"] and etats[-1] == "en_ligne"
        assert f.n_flux == 2 and f.n_instantane == 0, "reprise par le 1er envoi complet du flux, sans instantané"
    finally:
        assert c.arreter()
        f.fermer()


def test_reglages_reseau_du_verdict():
    """Silence 18 s (battement 10 s), plafond de reconnexion 15 s ; l'instantané n'est plus lu par l'appli."""
    assert client.DELAI_SILENCE_S == 18.0
    assert client.DELAIS_REPRISE_S[-1] == 15 and max(client.DELAIS_REPRISE_S) == 15
    assert not hasattr(client, "lire_instantane")


def test_silence_coupe_et_reconnecte():
    f = FauxRelais([([complet(1)], "silence"), ([complet(2)], "silence")])
    j = Journal()
    c = client.Connexion(f.url, JETON, j.recevoir, j.signaler, delais=(0.2,), silence_s=0.6)
    try:
        c.demarrer()
        assert attendre(lambda: j.etat.get("seq") == 2, 8)
        hors = [i for e, i in j.signaux if e == "hors_ligne"]
        assert hors and hors[0]["genre"] == "delai"
    finally:
        assert c.arreter()
        f.fermer()


def test_flux_qui_ne_commence_pas_par_un_complet_est_rejete():
    f = FauxRelais([([{"seq": 5}], "silence"), ([complet(7)], "silence")])
    j = Journal()
    c = client.Connexion(f.url, JETON, j.recevoir, j.signaler, delais=(0.2,))
    try:
        c.demarrer()
        assert attendre(lambda: j.etat.get("seq") == 7, 8)
        assert "diff" not in j.genres, "une différence sans état complet n'est jamais appliquée"
    finally:
        assert c.arreter()
        f.fermer()


def test_jeton_refuse_plafond_et_jamais_affiche():
    f = FauxRelais([([complet(1)], "silence")])
    j = Journal()
    c = client.Connexion(f.url, "mauvais-jeton-secret", j.recevoir, j.signaler, delais=(0.1, 0.2, 9),
                         hasard=random.Random(1))
    try:
        c.demarrer()
        assert attendre(lambda: any(e == "hors_ligne" for e, _ in j.signaux), 5)
        info = [i for e, i in j.signaux if e == "hors_ligne"][0]
        assert info["genre"] == "jeton" and info["prochain_essai_s"] >= 9 * 0.8
        assert "mauvais-jeton-secret" not in json.dumps(j.signaux)
    finally:
        assert c.arreter()
        f.fermer()


def test_delais_grandissent_jusqu_au_plafond_et_reessayer_reveille():
    j = Journal()
    # port fermé : chaque essai échoue tout de suite
    c = client.Connexion("http://127.0.0.1:9", JETON, j.recevoir, j.signaler, delais=(0.05, 0.1, 0.2, 0.4),
                         hasard=random.Random(2))
    try:
        c.demarrer()
        assert attendre(lambda: sum(e == "hors_ligne" for e, _ in j.signaux) >= 6, 10)
        delais = [i["prochain_essai_s"] for e, i in j.signaux if e == "hors_ligne"][:6]
        bases = (0.05, 0.1, 0.2, 0.4, 0.4, 0.4)
        assert all(0.8 * b - 0.051 <= d <= 1.2 * b + 0.051 for d, b in zip(delais, bases)), delais
        assert all(i["genre"] == "hors_ligne" for e, i in j.signaux if e == "hors_ligne")
    finally:
        assert c.arreter()
    # Réessayer : réveille un essai qui attend un long délai
    j2 = Journal()
    c2 = client.Connexion("http://127.0.0.1:9", JETON, j2.recevoir, j2.signaler, delais=(30,))
    try:
        c2.demarrer()
        assert attendre(lambda: any(e == "hors_ligne" for e, _ in j2.signaux), 5)
        n = len(j2.signaux)
        c2.reessayer()
        assert attendre(lambda: len(j2.signaux) >= n + 2, 3), "Réessayer relance un essai tout de suite"
    finally:
        t = time.monotonic()
        assert c2.arreter()
        assert time.monotonic() - t < 2, "l'arrêt n'attend pas la fin du délai"
