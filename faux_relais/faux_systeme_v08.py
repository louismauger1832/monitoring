"""Faux relais, v0.8 (J9 lot A) : GET /v2/securite, /v2/majsys, /v2/disque (mêmes champs que
tension_servs/monitoring_securite.py, monitoring_majsys.py, monitoring_disque.py ; données FACTICES).
Modes (POST /_systeme/<mode> sans jeton, ou variable MONITORING_SYSTEME_FAUX) :
  ok           relevé installé, tout va bien
  alerte       série de refus ssh, sécurité en attente depuis 9 j + redémarrage demandé, disque usé avec erreurs
  non_installe relevé root pas encore installé (« Relevé root non installé »)
"""
import os
from datetime import datetime, timedelta

MODES = ("ok", "alerte", "non_installe")
ETAT = {"mode": os.environ.get("MONITORING_SYSTEME_FAUX", "ok")}
ROUTES = ("/v2/securite", "/v2/majsys", "/v2/disque")


def _h(**k):
    return (datetime.now() - timedelta(**k)).isoformat(timespec="seconds")


def securite():
    m, maintenant = ETAT["mode"], datetime.now()
    ssh = {"actif": True, "ecoute": ["0.0.0.0", "[::]"]}
    if m == "non_installe":
        return {"heure": _h(), "installe": False, "a_jour": False, "genere": None, "age_min": None, "jours": 7,
                "resume": {"niveau": "inconnu", "texte": "Relevé root non installé"},
                "serie": {"en_cours": False, "refus_1h": None, "adresses_refus_1h": None, "seuil": 10},
                "total": None, "recent": None, "par_jour": [], "par_heure": [], "utilisateurs": [], "adresses": [],
                "dernieres_reussies": [], "par_source": None, "erreur": None, "ssh": ssh}
    alerte = m == "alerte"
    heures = []
    for i in range(23, -1, -1):
        h = (maintenant - timedelta(hours=i)).strftime("%Y-%m-%dT%H:00")
        ok = 1 if i in (2, 5, 9, 14, 20) else 0
        refus = (14 if alerte and i == 0 else 0) + (1 if i in (3, 11, 17) else 0)
        heures.append({"heure": h, "reussies": ok, "refusees": refus})
    refus_1h = 14 if alerte else 0
    total = {"reussies": 23, "refusees": 9 + refus_1h}
    jours = [{"jour": (maintenant - timedelta(days=6 - j)).strftime("%Y-%m-%d"), "reussies": 3 + j % 2,
              "refusees": 1 + (refus_1h if j == 6 else 0)} for j in range(7)]
    r = {"heure": _h(), "installe": True, "a_jour": True, "genere": _h(minutes=4), "age_min": 4.0, "jours": 7,
         "serie": {"en_cours": alerte, "refus_1h": refus_1h, "adresses_refus_1h": 3 if alerte else 0, "seuil": 10},
         "total": total, "recent": {"refus_1h": refus_1h, "refus_24h": refus_1h + 3, "reussies_24h": 5},
         "par_jour": jours, "par_heure": heures,
         "utilisateurs": [{"utilisateur": "louis", "reussies": 23, "refusees": 1},
                          {"utilisateur": "inexistant", "reussies": 0, "refusees": 8 + refus_1h}],
         "adresses": [{"ip": "100.64.0.21", "genre": "tailscale", "reussies": 15, "refusees": 0, "derniere": _h(hours=2),
                       "appareil": "pc-portable"},
                      {"ip": "100.64.0.23", "genre": "tailscale", "reussies": 5, "refusees": 0, "derniere": _h(hours=5),
                       "appareil": "telephone"},
                      {"ip": "45.141.x.x", "genre": "internet", "reussies": 0, "refusees": 6 + refus_1h,
                       "derniere": _h(minutes=12)},
                      {"ip": "192.168.x.x", "genre": "local", "reussies": 3, "refusees": 3, "derniere": _h(hours=9),
                       "appareil": None}],
         "dernieres_reussies": [
             {"quand": _h(hours=2), "utilisateur": "louis", "ip": "100.64.0.21", "genre": "tailscale",
              "methode": "tailscale", "source": "tailscale", "appareil": "pc-portable", "duree_s": None},
             {"quand": _h(hours=5), "utilisateur": "louis", "ip": "100.64.0.23", "genre": "tailscale",
              "methode": "tailscale", "source": "tailscale", "appareil": "telephone", "duree_s": 1260},
             {"quand": _h(hours=9), "utilisateur": "louis", "ip": "192.168.x.x", "genre": "local", "methode": "clé",
              "source": "openssh", "appareil": None, "duree_s": None}],
         "par_source": {"tailscale": {"reussies": 20, "refusees": 0, "reussies_24h": 4, "refus_24h": 0},
                        "openssh": {"reussies": 3, "refusees": 9 + refus_1h, "reussies_24h": 1,
                                    "refus_24h": refus_1h + 3}},
         "erreur": None, "ssh": ssh}
    r["resume"] = ({"niveau": "attention", "texte": f"Série de refus : {refus_1h} en 1 h (3 adresse(s))"} if alerte else
                   {"niveau": "ok", "texte": f"{total['reussies']} connexion(s) réussie(s) (dont 20 Tailscale SSH), "
                                             f"{total['refusees']} refusée(s) en 7 j"})
    return r


def majsys():
    alerte = ETAT["mode"] == "alerte"
    j = 9.2 if alerte else 1.5
    noms = [("apt", "3.0.3", "3.0.4", True), ("apt-utils", "3.0.3", "3.0.4", True),
            ("krb5-locales", "1.21.3-5+deb13u1", "1.21.3-5+deb13u2", True),
            ("libssl3t64", "3.5.1-1+deb13u1", "3.5.1-1+deb13u2", True),
            ("base-files", "13.8+deb13u7", "13.8+deb13u8", False), ("grub-common", "2.12-9+deb13u2", "2.12-9+deb13u4", False),
            ("tailscale", "1.90.9", "1.92.1", False), ("dhcpcd-base", "1:10.1.0-11+deb13u4", "1:10.1.0-11+deb13u5", False)]
    paquets = [{"nom": n, "version": v, "depuis": d, "origines": ["stable-security"] if s else ["stable"],
                "securite": s, "vu_le": _h(days=j if s else 3)} for n, d, v, s in noms]
    r = {"heure": _h(), "verifie": _h(minutes=20), "listes": _h(hours=96 if alerte else 10),
         "listes_age_h": 96.0 if alerte else 10.0, "nb": 48, "nb_securite": 22, "securite_plus_vieille_j": j,
         "paquets": paquets, "redemarrage": {"requis": alerte, "paquets": ["linux-image-6.12.57+deb13-amd64"] if alerte else []},
         "derniere_maj": _h(days=4), "seuil_securite_j": 7, "erreur": None}
    r["resume"] = ({"niveau": "attention", "texte": "22 mise(s) à jour de sécurité en attente depuis 9 j"} if alerte else
                   {"niveau": "ok", "texte": "48 mise(s) à jour disponible(s), dont 22 de sécurité"})
    return r


def disque():
    m = ETAT["mode"]
    r = {"heure": _h(), "installe": m != "non_installe", "a_jour": m != "non_installe", "genere": None,
         "age_min": None, "disques": [], "erreur": None, "seuils": {"usure_alerte_pct": 80, "usure_attention_pct": 60}}
    if m == "non_installe":
        r["resume"] = {"niveau": "inconnu", "texte": "Relevé root non installé"}
        return r
    alerte = m == "alerte"
    d = {"nom": "nvme0", "type": "nvme", "modele": "KBG40ZNT256G TOSHIBA MEMORY", "capacite_o": 256060514304,
         "etat_global": "ok", "usure_pct": 84 if alerte else 3, "temperature_c": 41, "temperatures_c": [41, 45],
         "erreurs_media": 2 if alerte else 0, "heures": 6012, "arrets_brutaux": 211, "reserve_pct": 100,
         "reserve_seuil_pct": 10, "ecrit_to": 9.61, "avertissement_critique": 0}
    d["niveau"], d["raisons"] = (("panne", ["usure 84 % (seuil 80 %)", "2 erreur(s) média"]) if alerte else ("ok", []))
    r.update(genere=_h(minutes=4), age_min=4.0, disques=[d])
    r["resume"] = ({"niveau": "panne", "texte": "nvme0 : usure 84 % (seuil 80 %), 2 erreur(s) média"} if alerte else
                   {"niveau": "ok", "texte": "Disque en bonne santé · usure 3 %"})
    return r


def repondre(chemin):
    return {"/v2/securite": securite, "/v2/majsys": majsys, "/v2/disque": disque}[chemin]()


def changer_mode(mode):
    if mode not in MODES:
        return False
    ETAT["mode"] = mode
    return True
