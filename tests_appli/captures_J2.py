"""Captures PNG du jalon J2 contre le faux relais v2 (rendu hors écran).

    cd ~/Projet/monitoring/working
    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli/captures_J2.py [--vite]

Écrit captures/J2/ : <theme>_<LxH>_<page>.png (9 pages, sombre et clair, 1280×800 et 1000×700), puis, en
1280×800 sombre et clair : chaque état d'une action (confirmation Relancer / Éteindre avec avertissement / service,
en attente du gardien, pris par le gardien, fini, échec, refus), les pastilles (5 couleurs + icône Tailscale, page
vide, hors ligne), la batterie (7 jours, zoom, phase choisie, survol) ; et des planches (planche_*.png).
Le faux relais tourne dans le processus sur le port 8497 (ordres simulés allongés à 6 s pour figer chaque étape).
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring_conf_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402

sys.path.insert(0, str(ICI / "tests_appli"))
from captures import planche  # noqa: E402
import captures as C1  # noqa: E402

PORT = int(os.environ.get("MONITORING_PORT_FAUX", "8497"))
SORTIE = ICI / "captures" / "J2"
C1.SORTIE = SORTIE
PAGES = ["ensemble", "sites", "services", "tailscale", "serveur", "journaux", "batterie", "cloud"]
TAILLES = [(1280, 800), (1000, 700)]


def attendre(cond, max_s=10.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.015)
    QApplication.processEvents()
    return cond()


def pause(s):
    attendre(lambda: False, s)


def sauver(f, nom):
    SORTIE.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE / f"{nom}.png"
    f.grab().save(str(chemin))
    print("  ", chemin.name, flush=True)
    return chemin


def fenetre(serveur, th, taille, variante="ok"):
    serveur.monde.reinitialiser()
    serveur.monde.variante = variante
    serveur.monde.mode = "normal"
    c = dict(config.DEFAUTS, relais=f"http://127.0.0.1:{PORT}", jeton=faux_relais.JETON, theme=th)
    config.ecrire(c)
    f = Fenetre(c)
    f.resize(*taille)
    f.show()
    assert attendre(lambda: f.etat is not None, 10), "pas de données du faux relais"
    pause(1.2)
    return f


def voir(f, page, carte=None):
    f.aller(page)
    pause(1.1)
    if carte is not None:
        f.pages[page].ensureWidgetVisible(carte, 0, 30)
        pause(0.3)


def fermer(f):
    f.minuteur.stop()
    f.close()
    f.deleteLater()
    pause(0.1)


def main():
    vite = "--vite" in sys.argv
    creer_application(["captures"])
    serveur = faux_relais.demarrer(PORT, "ok", duree=6.0)
    try:
        # 1. toutes les pages
        for th in ("sombre", "clair"):
            for taille in (TAILLES[:1] if vite else TAILLES):
                f = fenetre(serveur, th, taille)
                faites = []
                for page in PAGES:
                    voir(f, page)
                    if page == "batterie":
                        attendre(lambda: f.pages["batterie"].d is not None, 6)
                        pause(0.9)
                    faites.append(sauver(f, f"{th}_{taille[0]}x{taille[1]}_{page}"))
                    if page == "batterie":
                        f.pages["batterie"].verticalScrollBar().setValue(10 ** 6)
                        pause(0.5)
                        faites.append(sauver(f, f"{th}_{taille[0]}x{taille[1]}_batterie_bas"))
                planche(faites, f"planche_{th}_{taille[0]}x{taille[1]}", colonnes=3, echelle=0.4)
                fermer(f)
        if vite:
            return
        for th in ("sombre", "clair"):
            T = f"{th}_1280x800"
            # 2. actions sur un site : confirmation, attente, pris, fini
            f = fenetre(serveur, th, (1280, 800))
            sites = f.pages["sites"]
            faites = []
            voir(f, "sites")
            f.demander_action("orbit", "relancer")
            pause(0.8)
            faites.append(sauver(f, f"{T}_action_1_confirmation_relancer"))
            f.confirmation._valider()
            attendre(lambda: f.gestion.suivi("orbit").etape == "attente", 3)
            voir(f, "sites", sites.cartes_sites["orbit"])
            faites.append(sauver(f, f"{T}_action_2_en_attente"))
            attendre(lambda: f.gestion.suivi("orbit").etape == "pris", 6)
            pause(1.2)
            voir(f, "sites", sites.cartes_sites["orbit"])
            faites.append(sauver(f, f"{T}_action_3_pris_par_le_gardien"))
            voir(f, "ensemble")
            faites.append(sauver(f, f"{T}_action_3_pris_ensemble"))
            attendre(lambda: f.gestion.suivi("orbit").etape == "fini", 8)
            pause(1.0)
            voir(f, "sites", sites.cartes_sites["orbit"])
            faites.append(sauver(f, f"{T}_action_4_fini"))
            f.pages["sites"].verticalScrollBar().setValue(10 ** 6)
            pause(0.4)
            faites.append(sauver(f, f"{T}_action_4_fini_dernieres_actions"))
            # Off du devis : avertissement du patron
            f.pages["sites"].verticalScrollBar().setValue(0)
            f.demander_action("devis", "off")
            pause(0.8)
            faites.append(sauver(f, f"{T}_action_5_confirmation_eteindre_devis"))
            f.confirmation.fermer()
            # cloud : accès seulement
            f.demander_action("cloud", "off")
            pause(0.8)
            faites.append(sauver(f, f"{T}_action_6_confirmation_cloud_acces"))
            f.confirmation._valider()
            attendre(lambda: f.gestion.suivi("cloud").etape == "fini", 10)
            pause(1.0)
            voir(f, "sites", sites.cartes_sites["cloud"])
            faites.append(sauver(f, f"{T}_action_7_cloud_eteint_gris"))
            # échec
            serveur.monde.mode = "echec"
            f.demander_action("site", "relancer")
            pause(0.5)
            f.confirmation._valider()
            attendre(lambda: f.gestion.suivi("site").etape == "fini", 10)
            pause(1.0)
            voir(f, "sites", sites.cartes_sites["site"])
            faites.append(sauver(f, f"{T}_action_8_echec"))
            # B2 : le même message d'échec (120 caractères) en 1000×700, puis dans « Ordres et dernières actions »
            f.resize(1000, 700)
            pause(0.8)
            voir(f, "sites", sites.cartes_sites["site"])
            faites.append(sauver(f, f"{th}_1000x700_action_8_echec"))
            f.pages["sites"].verticalScrollBar().setValue(10 ** 6)
            pause(0.5)
            faites.append(sauver(f, f"{th}_1000x700_action_8_echec_dernieres_actions"))
            f.resize(1280, 800)
            pause(0.8)
            f.pages["sites"].verticalScrollBar().setValue(10 ** 6)
            pause(0.5)
            faites.append(sauver(f, f"{T}_action_8_echec_dernieres_actions"))
            # refus (403) : ordre jamais proposé par l'interface, refusé par le relais
            serveur.monde.mode = "normal"
            # service : Relancer seul
            voir(f, "services")
            f.demander_action("tailscale-cloud", "relancer")
            pause(0.8)
            faites.append(sauver(f, f"{T}_action_9_confirmation_service"))
            f.confirmation._valider()
            attendre(lambda: f.gestion.suivi("tailscale-cloud").etape == "pris", 6)
            pause(1.0)
            voir(f, "services")
            faites.append(sauver(f, f"{T}_action_10_service_en_cours"))
            planche(faites, f"planche_{th}_actions", colonnes=3, echelle=0.4)
            fermer(f)
            # 3. pastilles
            faites = []
            for variante, pages_ in (("pastilles", ("sites", "ensemble", "services")), ("vide", ("sites",)),
                                     ("panne", ("sites",))):
                f = fenetre(serveur, th, (1280, 800), variante)
                for page in pages_:
                    voir(f, page)
                    faites.append(sauver(f, f"{T}_pastilles_{variante}_{page}"))
                fermer(f)
            f = fenetre(serveur, th, (1280, 800))
            voir(f, "sites")
            import app.client as cl
            cl.DELAI_S, ancien = 1.5, cl.DELAI_S
            serveur.monde.variante = "muet"
            attendre(lambda: not f.sondeur.en_cours, 3)
            f.sonder()
            attendre(lambda: f.erreur is not None, 6)
            pause(1.2)
            faites.append(sauver(f, f"{T}_pastilles_hors_ligne_sites"))
            cl.DELAI_S = ancien
            serveur.monde.variante = "ok"
            fermer(f)
            planche(faites, f"planche_{th}_pastilles", colonnes=3, echelle=0.4)
            # 4. batterie : 7 jours, zoom, phase choisie, survol, serveur
            faites = []
            f = fenetre(serveur, th, (1280, 800))
            voir(f, "batterie")
            p = f.pages["batterie"]
            attendre(lambda: p.d is not None, 6)
            p.segments.choisir(4)
            attendre(lambda: p.d is not None and p.d["h"] == 168, 6)
            pause(1.0)
            faites.append(sauver(f, f"{T}_batterie_7j"))
            p.segments.choisir(2)
            attendre(lambda: p.d["h"] == 24, 6)
            pause(1.0)
            c = p.courbe
            t1 = p.d["maintenant"] + 1800
            cible = (t1 - 7 * 3600, t1)
            c.zoome = True
            c.animer_vers(cible, c.ylim_auto(cible), 200)
            pause(0.6)
            faites.append(sauver(f, f"{T}_batterie_zoom"))
            c.zoome = False
            c.animer_vers(c.vue_defaut(), None, 200)
            pause(0.5)
            p._choisir_phase(len(p.d["phases"]) - 2)
            pause(0.3)
            z = c.zone()
            c._souris = QPointF(z.left() + z.width() * .74, z.center().y())
            c.update()
            pause(0.3)
            faites.append(sauver(f, f"{T}_batterie_phase_et_survol"))
            planche(faites, f"planche_{th}_batterie", colonnes=3, echelle=0.4)
            fermer(f)
    finally:
        serveur.shutdown()
        serveur.server_close()
    print("Captures dans", SORTIE)


if __name__ == "__main__":
    main()
