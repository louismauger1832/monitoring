"""Mesures du J2 lot A : l'appli 3.0 lancée comme Louis la lance (`python -m app3`), hors écran, contre le relais
d'essai v3 + faux relevé (banc.py). Écrit tests_appli3/mesure_J2.json.

  1. CPU de l'appli au repos (Vue d'ensemble affichée, flux 0,7 s), en pâle PUIS en vif (curseur ▍ compris) :
     temps CPU du processus (/proc/<pid>/stat) sur 60 s, après 20 s de mise en route.
  2. Données reçues par heure : octets envoyés par le relais sur le flux (son journal, « flux v3 fini … N octets »,
     découpage chunked compris) + instantané, sur DUREE s.
  3. Coupure et reprise : relais arrêté COUPURE s puis relancé ; la reprise se lit dans le journal du relais relancé
     (un flux servi jusqu'à la fin) ; CPU de l'appli pendant la coupure.

    venv/bin/python tests_appli3/mesure_J2.py [DUREE=600] [COUPURE=20]
  DUREE : durée de la phase pâle (données / heure) ; COUPURE=0 : pas de phase 3. Sortie : mesure_J2.json.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
WORKING = ICI.parent
sys.path.insert(0, str(ICI))
from banc import Banc  # noqa: E402

TICK = os.sysconf("SC_CLK_TCK")


def cpu_s(pid):
    champs = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(champs[11]) + int(champs[12])) / TICK      # utime + stime


def enfant(pid, delai=10):
    """PID du python lancé par `timeout`."""
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        try:
            for t in Path(f"/proc/{pid}/task").iterdir():
                txt = (t / "children").read_text().split()
                if txt:
                    return int(txt[0])
        except OSError:
            pass
        time.sleep(0.1)
    raise RuntimeError("appli introuvable")


def lancer_appli(banc, dossier_conf, duree_max, theme="pale"):
    dossier_conf.mkdir(parents=True, exist_ok=True)
    (dossier_conf / "config.json").write_text(json.dumps({"relais": banc.url, "jeton": banc.jeton,
                                                          "v3_theme": theme}), encoding="utf-8")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MONITORING_DOSSIER=str(dossier_conf),
               PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.Popen(["timeout", f"{duree_max}s", str(WORKING / "venv" / "bin" / "python"), "-B", "-m", "app3"],
                         cwd=str(WORKING), env=env, stdout=subprocess.DEVNULL,
                         stderr=open(dossier_conf / "appli.err", "ab"))
    return p, enfant(p.pid)


def arreter(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)


def journal_flux(banc):
    lignes = [l for l in banc.journal.read_text(encoding="utf-8", errors="replace").splitlines()
              if "flux v3 fini" in l]
    return lignes


def main():
    duree = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    coupure = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    base = Path(tempfile.mkdtemp(prefix="mesure3_"))
    banc = Banc(base / "banc", duree_vivant=duree + coupure + 400)
    res = {"duree_s": duree, "coupure_s": coupure, "apparence": "cadre du lot B (Fenetre = Cadre)"}
    try:
        banc.lancer_vivant()
        banc.lancer_relais()
        # --- 1 bis : vif (curseur ▍ compris), 60 s après 20 s
        p, pid = lancer_appli(banc, base / "conf_vif", 200, "vif")
        time.sleep(20)
        c0, t0 = cpu_s(pid), time.monotonic()
        time.sleep(60)
        res["cpu_repos_60s_pct_d_un_coeur_vif"] = round(100 * (cpu_s(pid) - c0) / (time.monotonic() - t0), 2)
        arreter(p)
        time.sleep(2)
        n_flux_vif = len(journal_flux(banc))
        # --- 1 et 2 : pâle, repos + données par heure
        p, pid = lancer_appli(banc, base / "conf1", duree + 120)
        time.sleep(20)
        c0, t0 = cpu_s(pid), time.monotonic()
        time.sleep(60)
        c1, t1 = cpu_s(pid), time.monotonic()
        res["cpu_repos_60s_pct_d_un_coeur"] = round(100 * (c1 - c0) / (t1 - t0), 2)
        time.sleep(max(0, duree - 80))
        c2, t2 = cpu_s(pid), time.monotonic()
        res["cpu_moyen_apres_demarrage_pct_d_un_coeur"] = round(100 * (c2 - c0) / (t2 - t0), 2)
        res["rss_mo"] = round(int([l for l in Path(f"/proc/{pid}/status").read_text().splitlines()
                                   if l.startswith("VmRSS")][0].split()[1]) / 1024)
        arreter(p)
        time.sleep(2)
        lignes = journal_flux(banc)[n_flux_vif:]
        res["journal_relais_flux_1"] = lignes[-1].split(" ", 2)[-1] if lignes else None
        if lignes:
            l = lignes[-1]
            secondes = int(l.split(") : ")[1].split(" s,")[0])
            octets = int(l.split(" octets")[0].rsplit(" ", 1)[-1])
            res["flux_octets"] = octets
            res["flux_secondes"] = secondes
            res["mo_par_heure"] = round(octets / secondes * 3600 / 1e6, 3)
        # --- 3 : coupure et reprise
        if not coupure:
            raise SystemExit
        p, pid = lancer_appli(banc, base / "conf2", coupure + 200)
        time.sleep(15)
        banc.arreter_relais()
        c0, t0 = cpu_s(pid), time.monotonic()
        time.sleep(coupure)
        c1, t1 = cpu_s(pid), time.monotonic()
        res["cpu_pendant_coupure_pct_d_un_coeur"] = round(100 * (c1 - c0) / (t1 - t0), 2)
        n_avant = len(journal_flux(banc))
        banc.lancer_relais()
        t_relance = time.monotonic()
        time.sleep(40)
        arreter(p)
        time.sleep(2)
        lignes = journal_flux(banc)[n_avant:]
        res["journal_relais_apres_relance"] = [l.split(" ", 2)[-1] for l in lignes]
        if lignes:
            servi = int(lignes[-1].split(") : ")[1].split(" s,")[0])
            res["reprise_apres_relance_s"] = round(time.monotonic() - 2 - t_relance - servi, 1)
    except SystemExit:
        pass
    finally:
        banc.arreter()
    sortie = ICI / "mesure_J2.json"
    sortie.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
