"""J10 lot M (correction du relecteur) : déplacement du dodécaèdre dans la VRAIE fenêtre (Vue d'ensemble, faux relais),
sans écran. Mesure pendant DUREE s, souris hors fenêtre PUIS souris qui tourne (lueur active), les images posées :
i/s, saut moyen et maximal de la place (px logiques), saut d'un sommet (rotation + inclinaison, px logiques), part
de la vitesse de rotation gardée, changements de sens / min réels estimés, i/s de la lueur ; puis simule 120 s de trajet à la cadence mesurée (forme3d.Trajet, plafond Fond.FORME_SAUT_MAX) : nombre de segments.
Usage : [QT_SCALE_FACTOR=1.5] venv/bin/python tests_appli/mesure_deplacement_forme.py [LARGEUR HAUTEUR DUREE]
Sortie : une ligne JSON (lue par test_J10_lotM.test_deplacement_fluide_vraie_fenetre)."""
import json
import math
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="mesure_forme_")
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QCursor  # noqa: E402
import faux_relais  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Fond  # noqa: E402

L, H = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1920, 1080)
DUREE = float(sys.argv[3]) if len(sys.argv) > 3 else 8.0
app = creer_application(["mesure"])
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok")


def att(c, m):
    fin = time.time() + m
    while time.time() < fin:
        app.processEvents()
        if c():
            return True
        time.sleep(.002)
    return c()


QCursor.setPos(QPoint(-500, -500))
f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON))
f.resize(L, H)
f.show()
f.activateWindow()
att(f.a_jour, 15)
att(lambda: False, 1.0)
r = f.devicePixelRatioF()
win = f.windowHandle()


def phase(souris):
    """DUREE s : images posées (place + sommets) ; `souris` : curseur qui tourne dans la fenêtre (lueur active)."""
    from PySide6.QtTest import QTest
    pos, etats, dern = [], [], None
    st = f.stats_fond
    l0, t_rot0 = st["lueurs"], f._tau_rot
    t0 = time.perf_counter()
    c0 = time.process_time()
    i = 0
    while time.perf_counter() - t0 < DUREE:
        if souris:
            a = i * .02
            i += 1
            p = QPoint(int(L * .5 + L * .35 * math.cos(a)), int(H * .5 + H * .3 * math.sin(a)))
            QCursor.setPos(f.mapToGlobal(p))
            QTest.mouseMove(win, p)
        fin_pas = time.perf_counter() + (.016 if souris else 0.0)   # souris : un pas toutes les 16 ms (comme le banc)
        while True:
            app.processEvents()
            e = f._forme_etat                                       # chaque image posée (aucune sautée)
            if e is not None and e is not dern:
                dern = e
                pos.append(((e[2] + e[4]) / r, (e[3] + e[5]) / r))
                etats.append(e)
            time.sleep(.002)
            if time.perf_counter() >= fin_pas:
                break
    duree = time.perf_counter() - t0
    sauts = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pos, pos[1:])]
    sommets = [f.saut_sommets(a, b) for a, b in zip(etats, etats[1:]) if a[0] != b[0] or a[1] != b[1]]
    ratio = (f._tau_rot - t_rot0) / duree
    from app import forme3d
    v = [forme3d.vitesse_angulaire(k / 20.0, 1) for k in range(1200)]
    nominal = sum(1 for x, y in zip(v, v[1:]) if x * y < 0)            # changements de sens / min (axe y, nominal)
    if souris:
        QCursor.setPos(QPoint(-500, -500))
        QTest.mouseMove(win, QPoint(-40, -40))
        f._souris_sortie()
    return {"ips": round(len(pos) / duree, 1), "images": len(pos), "saut_moyen": round(sum(sauts) / max(1, len(sauts)), 2),
            "saut_max": round(max(sauts) if sauts else 0.0, 2),
            "sommet_moyen": round(sum(sommets) / max(1, len(sommets)), 2), "sommet_max": round(max(sommets) if sommets else 0.0, 2),
            "rendues_par_s": round(len(sommets) / duree, 1), "rotation_ratio": round(ratio, 2),
            "changements_sens_min": round(nominal * ratio, 1), "lueur_hz": round((st["lueurs"] - l0) / duree, 1),
            "cpu_pct": round(100 * (time.process_time() - c0) / duree, 1)}


immobile = phase(False)
att(lambda: False, .5)
bouge = phase(True)
ips = immobile["ips"]
sauts_max = max(immobile["saut_max"], bouge["saut_max"])
# 120 s de trajet à la cadence mesurée (même plafond que dans la fenêtre)
w = Fond()
w.resize(L, H)
w.devicePixelRatioF = lambda: r
dt = 1.0 / max(1.0, ips)
for _ in range(int(120 * max(1.0, ips))):
    w._avancer_trajet(dt)
res = dict(immobile, echelle=r, taille=[L, H], segments_120s=w._trajet.segment(w._tau_trajet)[0],
           intervalle_forme_ms=f._intervalle_forme(), souris=bouge)
print(json.dumps(res), flush=True)
f.minuteur.stop()
f.close()
srv.shutdown()
os._exit(0)
