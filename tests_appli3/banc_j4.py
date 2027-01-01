"""Banc de l'onglet Sites (J4 lot A1, 24/12/2026) : relais d'essai sur l'ARBRE FUSIONNÉ J4 + gardiens d'essai.

Rien de réel n'est touché :
  - arbre : ~/Projet/monitoring/working/jalons/J14_v3/fusionner.sh <dossier>/a (copie exacte de la production J4) ;
  - banc <dossier>/b : COPIE du banc ~/essais/monitoring_J2/j4s1 (faux systemctl qui connaît freeze / thaw, faux
    sites), jamais le banc d'origine (une autre session peut s'en servir) ; 4 gardiens d'essai (orbit, famille,
    cloud, devis en ordres seulement) avec --statut / --ordres / --intentions du banc, PATH = faux systemctl d'abord ;
  - relais d'essai : actions simulées (ordres du banc), intentions, programmation, statut.json du banc ; faux état
    vivant (tests_serveur/banc_v3.py) ; faux journaux de connexions et faux Tailscale (banc_J14_lotS2.py) ; fausse
    racine pour /v2/incidents et /v2/historique (banc_v07.py + incidents.csv factices) ;
  - jeton de TEST tiré au hasard ; ports libres (relais 8490-8499 sauf 8496-8498, faux sites 18490-18499) ;
  - chaque processus est précédé de `timeout` et arrêté par son PID exact (arreter()).

    python banc_j4.py <dossier vide> <secondes>     lance, affiche {"url", "jeton_fichier"}, attend, arrête
"""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ICI = Path(__file__).resolve().parent
WORKING = ICI.parent
FUSION = WORKING / "jalons" / "J14_v3" / "fusionner.sh"
J4S1 = Path.home() / "essais" / "monitoring_J2" / "j4s1"
TS = WORKING / "tests_serveur"
PYTHON = "/usr/bin/python3"
PORTS_RELAIS = (8490, 8491, 8492, 8494, 8495, 8499, 8493)
PORTS_SITES = tuple(range(18490, 18500))
GARDIENS = (("orbit", "orbit", "orbit"), ("famille", "site-familial", "famille"), ("cloud", "tailscale-cloud", "cloud"),
            ("devis", "devis", "devis"))     # (--site, --service, faux site)


def libre(p):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        return s.connect_ex(("127.0.0.1", p)) != 0
    finally:
        s.close()


def ports_libres(liste, n):
    res = [p for p in liste if libre(p)][:n]
    if len(res) < n:
        raise RuntimeError(f"pas assez de ports libres dans {liste}")
    return res


class BancJ4:
    def __init__(self, dossier, duree_s=1800):
        from conftest import exiger_code_serveur
        exiger_code_serveur(FUSION)
        self.dossier = Path(dossier)
        self.a = self.dossier / "a"
        self.b = self.dossier / "b"
        self.duree_s = duree_s
        self.jeton = secrets.token_urlsafe(24)          # jeton de TEST
        self.port = None
        self.ports_sites = {}
        self.procs = []
        self.s2 = self.b / "s2"
        self.racine = self.b / "racine"

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    # ------------------------------------------------------------------ préparation
    def preparer(self):
        self.dossier.mkdir(parents=True, exist_ok=True)
        subprocess.run(["bash", str(FUSION), str(self.a)], check=True, timeout=120, stdout=subprocess.DEVNULL)
        b = self.b
        (b / "bin").mkdir(parents=True, exist_ok=True)
        shutil.copy2(J4S1 / "bin" / "systemctl", b / "bin" / "systemctl")
        shutil.copy2(J4S1 / "faux_site.py", b / "faux_site.py")
        for d in ("etats", "ordres", "journaux"):
            (b / d).mkdir(exist_ok=True)
        depuis = datetime.now().replace(microsecond=0).isoformat()
        (b / "statut.json").write_text(json.dumps({k: {"etat": "normal", "message": "", "depuis": depuis}
                                                   for k in ("devis", "orbit", "famille", "cloud")}, indent=1))
        (b / "site_services.txt").write_text("orbit mode_orbit.txt\nsite-familial mode_famille.txt\n"
                                             "tailscale-cloud mode_cloud.txt\ndevis mode_devis.txt\n")
        for _s, _svc, f in GARDIENS:
            (b / f"mode_{f}.txt").write_text("ok\n")
        env = dict(os.environ, RELAIS_CODE=str(self.a / "tension_servs"), PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([PYTHON, "-B", str(TS / "banc_J14_lotS2.py"), "preparer", str(self.s2)], check=True,
                       timeout=180, env=env, stdout=subprocess.DEVNULL, cwd=str(TS))
        self.fausse_racine()

    def fausse_racine(self):
        """Fausse racine ~/Projet : journaux des gardiens (banc_v07) + incidents.csv factices des 4 sites."""
        sys.path.insert(0, str(TS))
        import banc_v07
        banc_v07.creer(str(self.racine))
        m = datetime.now()
        f = "%Y-%m-%d %H:%M"
        incidents = {
            "devis_serv/donnees/logs": [(m - timedelta(days=2, hours=3), 12, "relancé par le gardien", "panne")],
            "site_familial/donnees/logs": [(m - timedelta(days=5), 45, "éteint par Louis", "arret_volontaire"),
                                           (m - timedelta(hours=7), 3, "relancé par le gardien", "panne")],
            "Orbit/logs": [(m - timedelta(days=1, hours=2), 8, "relancé par le gardien", "panne"),
                           (m - timedelta(days=3), 30, "travaux annoncés (mise en service)", "travaux"),
                           (m - timedelta(days=20), 95, "PC éteint (batterie vide)", "pc_eteint")],
            "cloud/donnees/logs": [],
        }
        for rel, liste in incidents.items():
            d = self.racine / rel
            d.mkdir(parents=True, exist_ok=True)
            lignes = ["début;fin;durée (min);action;cause"]
            for debut, duree, action, cause in liste:
                lignes.append(f"{debut:{f}};{debut + timedelta(minutes=duree):{f}};{duree};{action};{cause}")
            (d / "incidents.csv").write_text("\n".join(lignes) + "\n", encoding="utf-8")
            log = d / "gardien.log"
            if not log.exists() or not log.read_text(encoding="utf-8", errors="replace").strip():
                log.write_text(f"{m - timedelta(days=40):%d/%m/%Y %H:%M:%S} gardien démarré\n", encoding="utf-8")

    # ------------------------------------------------------------------ lancement
    def _popen(self, args, sortie, env=None, cwd=None):
        p = subprocess.Popen(["timeout", f"{self.duree_s + 120}s"] + args, stdout=open(sortie, "ab"),
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=cwd)
        self.procs.append(p)
        return p

    def lancer(self, attente_s=30):
        b = self.b
        ports = ports_libres(PORTS_SITES, len(GARDIENS))
        for (_s, _svc, f), p in zip(GARDIENS, ports):
            self.ports_sites[f] = p
            self._popen([PYTHON, "-I", str(b / "faux_site.py"), str(p), f"mode_{f}.txt"], b / f"faux_{f}.out")
        # faux état vivant (forme exacte du relevé), réécrit toutes les 0,7 s
        self._popen([PYTHON, "-B", str(TS / "banc_v3.py"), "vivant", str(b / "etat_vivant.json"), "--duree",
                     str(self.duree_s)], b / "vivant.out", cwd=str(TS))
        g = self.a / "statut" / "gardien" / "gardien.py"
        env_g = dict(os.environ, PATH=f"{b / 'bin'}:{os.environ.get('PATH', '')}", PYTHONDONTWRITEBYTECODE="1")
        commun = ["--statut", str(b / "statut.json"), "--ordres", str(b / "ordres"), "--intervalle", "2",
                  "--grace", "0", "--entre-relances", "15", "--violet-max", "5", "--attente", "10",
                  "--pastilles", "v2", "--intentions", str(b / "intentions.json")]
        for site, svc, f in GARDIENS:
            (b / f"logs_{site}").mkdir(exist_ok=True)
            args = [PYTHON, "-I", "-B", str(g), "--site", site, "--port", str(self.ports_sites[f]), "--sante",
                    "/api/sante", "--service", svc, "--logs", str(b / f"logs_{site}")] + commun
            if site == "devis":
                args.insert(args.index("--site") + 2, "--ordres-seulement")
            self._popen(args, b / f"gardien_{site}.out", env=env_g)
        fin = time.monotonic() + 15
        while not (b / "etat_vivant.json").exists() and time.monotonic() < fin:
            time.sleep(0.1)
        self.port = ports_libres(PORTS_RELAIS, 1)[0]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", RELAIS_JETON_ESSAI=self.jeton,
                   RELAIS_JOURNAL_ESSAI=str(b / "relais_essai.log"),
                   RELAIS_VIVANT_ESSAI=str(b / "etat_vivant.json"),
                   RELAIS_HISTORIQUE_DB_ESSAI=str(self.s2 / "historique.db"),
                   RELAIS_ACTIONS_ESSAI="simulees", RELAIS_ORDRES_ESSAI=str(b / "ordres"),
                   RELAIS_INTENTIONS_ESSAI=str(b / "intentions.json"), RELAIS_STATUT_ESSAI=str(b / "statut.json"),
                   RELAIS_PROGRAMMATION_ESSAI=str(b / "programmation.json"),
                   RELAIS_LOGS_ESSAI=str(self.s2 / "logs"), RELAIS_TAILSCALE_ESSAI=str(self.s2 / "tailscale.json"),
                   RELAIS_INCIDENTS_ESSAI=str(self.racine), RELAIS_HISTORIQUE_ESSAI=str(self.racine),
                   RELAIS_SAUVEGARDES_ESSAI=str(self.racine), RELAIS_JOURNAUX_ESSAI=str(b / "journaux"),
                   RELAIS_APPAREILS_ESSAI=str(b / "appareils.json"), RELAIS_APPLIS_ESSAI=str(self.s2 / "applis"),
                   RELAIS_JETON_DEVIS_ESSAI=str(self.s2 / "jeton_devis.txt"),
                   RELAIS_ROOT_ESSAI=str(self.s2 / "root" / "monitoring-arreter-root"))
        self.p_relais = self._popen([PYTHON, "-B", "relais.py", "--essai", f"127.0.0.1:{self.port}"],
                                    b / "relais.out", env=env, cwd=str(self.a / "tension_servs"))
        fin = time.monotonic() + attente_s
        while time.monotonic() < fin:
            if self.p_relais.poll() is not None:
                raise RuntimeError(f"relais d'essai arrêté au démarrage (voir {b / 'relais.out'})")
            try:
                if self.lire("/v3/instantane", 3).get("v") == 3:
                    return
            except OSError:
                pass
            time.sleep(0.3)
        raise RuntimeError("relais d'essai injoignable après le démarrage")

    def requete(self, chemin, corps=None, methode=None):
        data = None if corps is None else json.dumps(corps).encode()
        r = urllib.request.Request(self.url + chemin, data=data, method=methode,
                                   headers={"Authorization": "Bearer " + self.jeton,
                                            "Content-Type": "application/json"})
        return r

    def lire(self, chemin, delai=10):
        with urllib.request.urlopen(self.requete(chemin), timeout=delai) as r:
            brut = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                import gzip
                brut = gzip.decompress(brut)
            return json.loads(brut)

    def statut(self):
        return json.loads((self.b / "statut.json").read_text(encoding="utf-8"))

    def appels_systemctl(self):
        try:
            return (self.b / "appels.txt").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []

    def tout_lancer(self):
        self.preparer()
        self.lancer()

    def arreter(self):
        """PID exacts (les `timeout` lancés ici, qui transmettent le signal à leur enfant)."""
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
        for p in reversed(self.procs):
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)
        self.procs = []


if __name__ == "__main__":
    banc = BancJ4(sys.argv[1], duree_s=int(sys.argv[2]) + 60)
    try:
        banc.tout_lancer()
        print(json.dumps({"url": banc.url, "ports_sites": banc.ports_sites}), flush=True)
        time.sleep(int(sys.argv[2]))
    finally:
        banc.arreter()
