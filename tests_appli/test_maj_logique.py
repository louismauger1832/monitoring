"""J10 lot I (05/12/2026) : logique de MiseAJour.exe (working/maj/logique.py), sans Windows ni écran.

Dossiers temporaires pour le partage / l'installation / les anciennes versions, faux système (PID, taskkill,
raccourcis, relance) et un vrai processus « têtu » arrêté par un faux taskkill posé dans le PATH.
"""
import errno
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI / "maj"))

import logique as L  # noqa: E402


@pytest.fixture(autouse=True)
def local_temporaire(tmp_path, monkeypatch):
    """Lot O : quitter.demande (écrit par la fermeture) va dans %LOCALAPPDATA% : dossier temporaire, jamais ~."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LOCALAPPDATA"))


# ---------------------------------------------------------------------------------------------- outils
def faire_source(d, version="0.9.2 (J10)", gros=3 * 1024 * 1024):
    d.mkdir(parents=True)
    (d / "Monitoring.exe").write_bytes(b"MZ" + b"n" * 1000)
    (d / "version.txt").write_text(version + "\n", encoding="utf-8")
    (d / "_internal" / "PySide6").mkdir(parents=True)
    (d / "_internal" / "PySide6" / "Qt6Core.dll").write_bytes(os.urandom(gros))
    (d / "_internal" / "base_library.zip").write_bytes(b"z" * 5000)
    return d


def faire_installe(d, version="0.9.1 (J10)"):
    d.mkdir(parents=True)
    (d / "Monitoring.exe").write_bytes(b"MZ ancien")
    (d / "version.txt").write_text(version + "\n", encoding="utf-8")
    (d / "_internal").mkdir()
    (d / "_internal" / "ancien.dll").write_bytes(b"a" * 100)
    return d


class FauxSysteme(L.Systeme):
    """Horloge virtuelle ; Monitoring « vivant » jusqu'à t_fermeture (None : jamais seul) ; taskkill le tue."""

    def __init__(self, t_fermeture=0.0, taskkill_efficace=True, raccourcis_ok=True, libre=None, nom_vivant=False):
        self.t = 0.0
        self.t_fermeture = t_fermeture
        self.tue = False
        self.taskkill_efficace = taskkill_efficace
        self.appels = []
        self.raccourcis_ok = raccourcis_ok
        self.libre = libre
        self.nom_vivant = nom_vivant
        self.lances = []

    def _vivant(self):
        if self.tue:
            return False
        return self.t_fermeture is None or self.t < self.t_fermeture

    def pid_vivant(self, pid):
        return self._vivant()

    def nom_present(self, nom=L.NOM_EXE):
        return self.nom_vivant and not self.tue

    def taskkill(self, args):
        self.appels.append(list(args))
        if self.taskkill_efficace:
            self.tue = True
        return 0, "OK"

    def raccourcis(self, cible):
        self.appels.append(["raccourcis", cible])
        return (True, "Bureau et menu Démarrer") if self.raccourcis_ok else (False, "COM refusé")

    def lancer(self, exe, cwd):
        self.lances.append((exe, cwd))

    def place_libre(self, dossier):
        return self.libre

    def dormir(self, s):
        self.t += s

    def maintenant(self):
        return self.t


def monde(tmp_path, **k):
    src = faire_source(tmp_path / "partage" / "Monitoring")
    cible = tmp_path / "Programs" / "Monitoring"
    anciennes = tmp_path / "Monitoring" / "anciennes"
    evts = []
    fs = FauxSysteme(**k)
    m = L.MiseAJour(str(src), str(cible), str(anciennes), pid=4242, systeme=fs,
                    journal=L.Journal(str(tmp_path / "Monitoring" / "maj.log")), rapporter=evts.append)
    return m, fs, evts, src, cible, anciennes


def etats(evts, i):
    return [e[2] for e in evts if e[0] == "etape" and e[1] == i]


# ---------------------------------------------------------------------------------------------- déroulé complet
def test_mise_a_jour_complete(tmp_path):
    m, fs, evts, src, cible, anciennes = monde(tmp_path, t_fermeture=1.0)
    faire_installe(cible)
    assert m.executer()
    # nouvelle version en place, octet pour octet
    for p in src.rglob("*"):
        if p.is_file():
            assert (cible / p.relative_to(src)).read_bytes() == p.read_bytes()
    # ancienne rangée (jamais supprimée)
    rangees = list(anciennes.iterdir())
    assert len(rangees) == 1 and rangees[0].name.startswith("Monitoring_")
    assert (rangees[0] / "Monitoring.exe").read_bytes() == b"MZ ancien"
    # étapes cochées une à une, dans l'ordre
    for i in range(5):
        assert etats(evts, i)[-1] == "fait", (i, etats(evts, i))
    ordre = [e[1] for e in evts if e[0] == "etape" and e[2] == "fait"]
    assert ordre == [0, 1, 2, 3, 4]
    # progression croissante, de 0 à 1, avec le nom du fichier en cours pendant la copie
    fr = [e[1] for e in evts if e[0] == "progres"]
    assert fr == sorted(fr) and fr[-1] == 1.0
    details = [e[2] for e in evts if e[0] == "progres"]
    assert any("fichiers" in d and "Mo" in d for d in details)
    assert evts[-1][0] == "fin"
    assert fs.taskkill_efficace and not [a for a in fs.appels if a and a[0] in ("/PID", "/IM")]   # pas forcé
    assert fs.lances == [(str(cible / "Monitoring.exe"), str(cible))]
    log = (tmp_path / "Monitoring" / "maj.log").read_text(encoding="utf-8")
    assert "ancienne version rangée" in log and "mise à jour terminée" in log


def test_premiere_installation_sans_ancienne(tmp_path):
    m, fs, evts, src, cible, anciennes = monde(tmp_path)
    assert m.executer()
    assert (cible / "Monitoring.exe").is_file()
    assert not anciennes.exists() or not list(anciennes.iterdir())


# ---------------------------------------------------------------------------------------------- fermeture
def test_arret_force_apres_10_s(tmp_path):
    m, fs, evts, *_ = monde(tmp_path, t_fermeture=None, nom_vivant=True)     # Monitoring ne se ferme jamais seul
    assert m.executer()
    assert ["/PID", "4242", "/F"] in fs.appels
    assert m.forcee
    assert fs.t >= L.DELAI_FORCE                                    # pas avant DELAI_FORCE (8 s, lot O)
    assert any("arrêt forcé" in e[3] for e in evts if e[0] == "etape" and e[1] == 0)
    assert etats(evts, 0)[-1] == "fait"


def test_arret_force_par_le_nom_si_pas_de_pid(tmp_path):
    m, fs, evts, *_ = monde(tmp_path, t_fermeture=None, nom_vivant=True)
    m.pid = None                                                    # lancé à la main : Monitoring.exe par son nom
    assert m.executer()
    assert ["/IM", "Monitoring.exe", "/F"] in fs.appels


def test_processus_impossible_a_tuer_erreur_puis_reessayer(tmp_path):
    m, fs, evts, src, cible, _ = monde(tmp_path, t_fermeture=None, taskkill_efficace=False)
    faire_installe(cible)
    assert not m.executer()
    err = [e for e in evts if e[0] == "erreur"][-1]
    assert err[1] == "Monitoring ne se ferme pas"
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"            # rien touché
    assert m.prochaine == 0
    fs.tue = True                                                   # Louis l'a fermé : Réessayer
    assert m.executer()
    assert (cible / "Monitoring.exe").read_bytes() == (src / "Monitoring.exe").read_bytes()


def test_faux_taskkill_dans_le_path_arrete_un_vrai_processus(tmp_path, monkeypatch):
    """Systeme réel (hors Windows : os.kill(pid, 0)) + un faux « taskkill » dans le PATH qui tue par PID."""
    if os.name == "nt":
        pytest.skip("essai Linux")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    journal = tmp_path / "taskkill.txt"
    script = bin_ / "taskkill"
    script.write_text("#!/bin/sh\n"
                      f"echo \"$@\" >> '{journal}'\n"
                      "if [ \"$1\" = /PID ]; then kill -9 \"$2\"; fi\n"
                      "echo OK\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    tetu = subprocess.Popen([sys.executable, "-c", "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                             "time.sleep(120)"])
    try:
        src = faire_source(tmp_path / "partage" / "Monitoring", gros=1000)
        cible = tmp_path / "Programs" / "Monitoring"
        evts = []

        class Sys(L.Systeme):
            def pid_vivant(self, pid):
                tetu.poll()                                  # ramasse le zombie (sinon os.kill le voit vivant)
                return tetu.returncode is None
            def lancer(self, exe, cwd):
                pass

            def raccourcis(self, cible):
                return True, "essai"
        m = L.MiseAJour(str(src), str(cible), str(tmp_path / "anciennes"), pid=tetu.pid, systeme=Sys(),
                        rapporter=evts.append, delai_force=1.0, delai_apres_force=5.0, pas_attente=0.1)
        t0 = time.time()
        assert m.executer(), evts
        assert 1.0 <= time.time() - t0 < 8
        assert tetu.wait(5) == -9
        assert journal.read_text().split("\n")[0] == f"/PID {tetu.pid} /F"
    finally:
        if tetu.poll() is None:
            tetu.kill()


# ---------------------------------------------------------------------------------------------- erreurs et reprise
def test_partage_injoignable(tmp_path):
    m, fs, evts, src, cible, anciennes = monde(tmp_path)
    faire_installe(cible)
    m.source = str(tmp_path / "rien" / "Monitoring")
    assert not m.executer()
    err = [e for e in evts if e[0] == "erreur"][-1]
    assert err[1].startswith("Partage du serveur injoignable") and "remise en place" in err[2]
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"            # ancienne remise
    assert m.prochaine == 1
    m.source = str(src)                                             # réseau revenu : Réessayer
    assert m.executer()
    assert (cible / "Monitoring.exe").read_bytes() == (src / "Monitoring.exe").read_bytes()
    assert len(list(anciennes.iterdir())) == 1                      # remise en place puis rangée de nouveau


def test_version_incomplete_sur_le_partage(tmp_path):
    m, fs, evts, src, cible, _ = monde(tmp_path)
    (src / "Monitoring.exe").unlink()
    assert not m.executer()
    assert [e for e in evts if e[0] == "erreur"][-1][1] == "Version incomplète sur le partage"


def test_source_sans_version_txt_rien_n_est_range(tmp_path):
    """Correcteur J10 : construction interrompue pendant la copie (Monitoring.exe présent, version.txt absent) :
    erreur claire, l'ancienne version reste en place, rien n'est rangé ni copié."""
    m, fs, evts, src, cible, anciennes = monde(tmp_path)
    faire_installe(cible)
    (src / "version.txt").unlink()
    assert not m.executer()
    err = [e for e in evts if e[0] == "erreur"][-1]
    assert err[1] == "Version incomplète sur le partage"
    assert "construction en cours ou interrompue" in err[2] and "1_construire.cmd" in err[2]
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"
    assert (cible / "version.txt").read_text(encoding="utf-8").strip() == "0.9.1 (J10)"
    assert not anciennes.exists() or not list(anciennes.iterdir())
    assert m.prochaine == 1 and m.rangee is None
    with pytest.raises(L.ErreurMaj) as e:
        L.plan_copie(str(src))
    assert "construction en cours ou interrompue" in e.value.detail
    (src / "version.txt").write_text("0.9.2 (J10)\n", encoding="utf-8")      # construction finie : Réessayer
    assert m.executer()
    assert (cible / "version.txt").read_text(encoding="utf-8").strip() == "0.9.2 (J10)"


def test_disque_plein_avant_la_copie(tmp_path):
    m, fs, evts, src, cible, _ = monde(tmp_path, libre=1000)
    faire_installe(cible)
    assert not m.executer()
    err = [e for e in evts if e[0] == "erreur"][-1]
    assert err[1] == "Disque plein" and "remise en place" in err[2]
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"


def test_echec_au_milieu_de_la_copie_remet_l_ancienne(tmp_path, monkeypatch):
    m, fs, evts, src, cible, anciennes = monde(tmp_path)
    faire_installe(cible)
    vrai_open = open
    n = {"i": 0}

    def open_qui_casse(p, mode="r", *a, **k):
        if "w" in mode and str(p).startswith(str(cible)):
            n["i"] += 1
            if n["i"] == 3:
                raise OSError(errno.ENOSPC, "No space left on device", str(p))
        return vrai_open(p, mode, *a, **k)
    monkeypatch.setattr("builtins.open", open_qui_casse)
    assert not m.executer()
    monkeypatch.setattr("builtins.open", vrai_open)
    err = [e for e in evts if e[0] == "erreur"][-1]
    assert err[1] == "Disque plein" and "remise en place" in err[2]
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"            # l'ancienne fonctionne de nouveau
    noms = sorted(p.name for p in anciennes.iterdir())
    assert any(x.startswith("Monitoring_echec_") for x in noms)              # copie partielle rangée, pas effacée
    assert etats(evts, 2)[-1] == "erreur"
    assert m.executer()                                             # Réessayer
    assert (cible / "Monitoring.exe").read_bytes() == (src / "Monitoring.exe").read_bytes()


def test_fichier_verrouille_au_rangement(tmp_path, monkeypatch):
    m, fs, evts, src, cible, _ = monde(tmp_path)
    faire_installe(cible)
    vrai = os.rename

    def refus(a, b):
        e = OSError(errno.EACCES, "Accès refusé", a)
        raise e
    monkeypatch.setattr(os, "rename", refus)
    assert not m.executer()
    err = [e for e in evts if e[0] == "erreur"][-1]
    assert err[1] == "Fichier verrouillé"
    assert m.prochaine == 1
    monkeypatch.setattr(os, "rename", vrai)
    assert m.executer()


def test_raccourcis_rates_ne_bloquent_pas(tmp_path):
    m, fs, evts, *_ = monde(tmp_path, raccourcis_ok=False)
    assert m.executer()
    assert etats(evts, 3)[-1] == "attention"
    assert fs.lances


def test_relance_ratee_puis_reessayer(tmp_path):
    m, fs, evts, src, cible, _ = monde(tmp_path)

    def casse(exe, cwd):
        raise OSError(errno.ENOENT, "introuvable", exe)
    fs.lancer = casse
    assert not m.executer()
    assert m.prochaine == 4                                         # Réessayer ne recopie pas tout
    fs.lancer = lambda exe, cwd: fs.lances.append(exe)
    n_copies = sum(1 for e in evts if e[0] == "etape" and e[1] == 2 and e[2] == "fait")
    assert m.executer()
    assert sum(1 for e in evts if e[0] == "etape" and e[1] == 2 and e[2] == "fait") == n_copies


# ---------------------------------------------------------------------------------------------- fonctions pures
def test_classer_les_erreurs_windows():
    def ow(we):
        e = OSError(22, "x", "C:\\f.dll")
        e.winerror = we
        return e
    assert L.classer(ow(32)).genre == "verrou"
    assert L.classer(ow(5)).genre == "verrou"
    assert L.classer(ow(112)).genre == "disque"
    assert L.classer(ow(53), "source").genre == "partage"
    assert L.classer(ow(67), "source").genre == "partage"
    assert L.classer(OSError(errno.ENOSPC, "plein")).genre == "disque"
    assert L.classer(OSError(errno.ENOENT, "absent"), "source").genre == "partage"
    assert "f.dll" in L.classer(ow(32)).detail


def test_plan_de_copie_et_nom_libre(tmp_path):
    src = faire_source(tmp_path / "s", gros=10)
    plan, total = L.plan_copie(str(src))
    rels = [r for r, _ in plan]
    assert "Monitoring.exe" in rels and os.path.join("_internal", "PySide6", "Qt6Core.dll") in rels
    assert total == sum(p.stat().st_size for p in src.rglob("*") if p.is_file())
    (tmp_path / "a" / "X").mkdir(parents=True)
    assert L.nom_libre(str(tmp_path / "a"), "X").endswith("X_2")
    assert L.nom_libre(str(tmp_path / "a"), "Y").endswith("Y")
    assert L.lire_version(str(src)) == "0.9.2 (J10)"
    assert L.taille_lisible(3 * 1024 * 1024) == "3,0 Mo"


def test_progression_de_copie_par_morceaux(tmp_path):
    src = faire_source(tmp_path / "s", gros=5 * 1024 * 1024)
    plan, total = L.plan_copie(str(src))
    vus = []
    L.copier_fichiers(str(src), str(tmp_path / "c"), plan, lambda *a: vus.append(a), morceau=256 * 1024, pas_s=0)
    octets = [v[2] for v in vus]
    assert octets == sorted(octets) and octets[-1] == total
    assert len(vus) > 20                                             # progression réelle dans le gros fichier
    assert any(v[4].endswith("Qt6Core.dll") for v in vus)
    assert vus[-1][0] == vus[-1][1] == len(plan)


def test_source_par_defaut(tmp_path):
    faire_source(tmp_path / "exe" / "Monitoring", gros=10)
    assert L.source_par_defaut(str(tmp_path / "exe")) == str(tmp_path / "exe" / "Monitoring")
    assert L.source_par_defaut(str(tmp_path / "ailleurs")).startswith(L.PARTAGE)


def test_syntaxe_python_39():
    import ast
    for f in ("logique.py", "maj_monitoring.py"):
        ast.parse((ICI / "maj" / f).read_text(encoding="utf-8"), feature_version=(3, 9))
