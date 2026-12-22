"""v0.8 (J9 lot B) : réponses FACTICES de GET /v2/processus et GET /v2/reseau?h= pour le faux relais (mêmes champs que
tension_servs/monitoring_processus.py et monitoring_reseau.py). Aucune donnée réelle ; légères variations à chaque
appel pour voir bouger les barres et la courbe."""
import math
import random
from datetime import datetime, timedelta

PROGRAMMES = [  # (nom, service, utilisateur, nb, cpu %, ram Mo)
    ("python3", "orbit", "louis", 1, 6.5, 182.0), ("php-fpm8.4", "php8.4-fpm", "www-data", 5, 3.1, 412.0),
    ("mariadbd", "mariadb", "mysql", 1, 1.4, 236.0), ("tailscaled", "tailscaled", "root", 1, 0.9, 98.0),
    ("python3", "devis", "louis", 1, 0.8, 121.0), ("node", "terminal", "louis", 2, 0.6, 244.0),
    ("redis-server", "redis-server", "redis", 1, 0.3, 14.0), ("kworker/0:1-events", "noyau", "root", 1, 0.2, 0.0),
    ("systemd-journal", "systemd-journald", "root", 1, 0.1, 160.0), ("bash", None, "louis", 1, 0.0, 6.0),
]
RAM_TOTAL_MO = 7300


def processus():
    lignes = []
    for nom, svc, user, nb, cpu, ram in PROGRAMMES:
        c = max(0.0, round(cpu * random.uniform(.6, 1.4), 1))
        r = round(ram * random.uniform(.97, 1.03), 1)
        lignes.append({"nom": nom, "service": svc, "utilisateur": user, "nb": nb, "cpu_pct": c, "ram_mo": r,
                       "ram_pct": round(100 * r / RAM_TOTAL_MO, 1)})
    cpu = sorted((l for l in lignes if l["cpu_pct"] > 0), key=lambda l: -l["cpu_pct"])[:5]
    ram = sorted(lignes, key=lambda l: -l["ram_mo"])[:5]
    return {"heure": datetime.now().isoformat(timespec="seconds"), "intervalle_s": 5.0, "coeurs_logiques": 4,
            "nb_processus": 214, "cpu_total_pct": round(sum(l["cpu_pct"] for l in lignes) + random.uniform(2, 4), 1),
            "ram_total_mo": RAM_TOTAL_MO, "ram_utilisee_mo": 2310, "cpu": cpu, "ram": ram}


def _debit(t, base, pic):
    """Débit factice (octets / s) : fond + vague lente + pics (sauvegarde, vidéo du cloud)."""
    h = t.hour + t.minute / 60
    v = base * (1 + .5 * math.sin(h / 24 * 2 * math.pi * 3)) + random.uniform(0, base * .4)
    if 20.5 <= h <= 21.3:
        v += pic
    return round(v, 1)


def reseau(h=6):
    maintenant = datetime.now().replace(microsecond=0)
    pts = []
    n = min(360, h * 60)
    pas = h * 3600 / n
    for i in range(n):
        t = maintenant - timedelta(seconds=(n - 1 - i) * pas)
        pts.append({"t": t.isoformat(), "rx_os": _debit(t, 9000, 1_800_000), "tx_os": _debit(t, 14000, 350_000),
                    "ts_rx_os": _debit(t, 1500, 200_000), "ts_tx_os": _debit(t, 3000, 1_400_000)})
    jours = []
    for k in range(29, -1, -1):
        j = (maintenant - timedelta(days=k)).date().isoformat()
        jours.append({"jour": j, "rx_o": int(1.6e9 + 4e8 * math.sin(k)), "tx_o": int(2.4e9 + 6e8 * math.cos(k)),
                      "ts_rx_o": int(2e8), "ts_tx_o": int(9e8)})
    jours[-1].update({"rx_o": 812_000_000, "tx_o": 1_204_000_000, "ts_rx_o": 96_000_000, "ts_tx_o": 410_000_000})

    def total(nb):
        sel = jours[-nb:]
        return {"rx_o": sum(x["rx_o"] for x in sel), "tx_o": sum(x["tx_o"] for x in sel)}
    rx, tx = pts[-1]["rx_os"], pts[-1]["tx_os"]
    return {"heure": maintenant.isoformat(), "h": h, "pas_s": 60, "depuis": pts[0]["t"],
            "actuel": {"rx_os": rx, "tx_os": tx, "sur_s": 5.0},
            "interfaces": [{"nom": "tailscale0", "type": "tailscale", "rx_os": 1200.0, "tx_os": 2900.0,
                            "jour_rx_o": 96_000_000, "jour_tx_o": 410_000_000},
                           {"nom": "wlp1s0", "type": "physique", "rx_os": rx, "tx_os": tx,
                            "jour_rx_o": 812_000_000, "jour_tx_o": 1_204_000_000}],
            "points": pts, "jour": total(1), "sept_jours": total(7), "trente_jours": total(30), "jours": jours}
