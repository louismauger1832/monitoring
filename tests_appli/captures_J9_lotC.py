"""Captures J9 lot C (v0.8) : onglet Tailscale avec la présence des appareils, rapport de la semaine posé sur la
fenêtre (haut et bas), bouton de la page Incidents, ligne des Paramètres, première page du PDF rendue en PNG ; en
sombre et en clair, contre le faux relais (port libre au hasard). Usage :
venv/bin/python tests_appli/captures_J9_lotC.py [DOSSIER]"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J9" / "lotC")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
os.environ["MONITORING_RAPPORTS"] = str(SORTIE / "_rapports")
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import apercu, config, rapport  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401  grab() après la fin des fondus de texte


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    conf = dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th,
                rapport_dernier=rapport.semaine(__import__("datetime").datetime.now()))  # pas de rapport auto ici
    f = Fenetre(conf)
    f.resize(1280, 800)
    f.show()
    att(6, f.a_jour)
    f.aller("tailscale")
    att(1.5)
    f.grab().save(str(SORTIE / f"{th}_tailscale_presence.png"))
    pt = f.pages["tailscale"]
    pt.cartes_app["pc-fixe"].grab().save(str(SORTIE / f"{th}_carte_pc-fixe.png"))
    pt.cartes_app["pc-portable"].grab().save(str(SORTIE / f"{th}_carte_pc-portable.png"))
    # page Incidents (bouton) puis rapport
    f.aller("incidents")
    pi = f.pages["incidents"]
    att(4, lambda: bool(pi.cartes_sites))
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_incidents_bouton.png"))
    pi.b_rapport.click()
    vue = f._rapport
    att(8, lambda: vue.resume is not None)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_rapport_haut.png"))
    vue.vue.verticalScrollBar().setValue(vue.vue.verticalScrollBar().maximum())
    att(0.5)
    f.grab().save(str(SORTIE / f"{th}_rapport_bas.png"))
    vue.fermer()
    # Paramètres : ligne « Rapport de la semaine »
    f.aller("parametres")
    pp = f.pages["parametres"]
    att(1.0)
    pp.ensureWidgetVisible(pp.lignes["rapport_semaine"], 0, 120)
    att(0.8)
    f.grab().save(str(SORTIE / f"{th}_parametres_rapport.png"))
    if th == "sombre":
        pdf = rapport.exporter_pdf(vue.resume, SORTIE / "_rapports" / rapport.nom_pdf(vue.resume["fin"]))
        imgs = []
        apercu.pages_pdf(pdf, 1240, lambda i, img, nb: imgs.append(img))
        for i, img in enumerate(imgs):
            img.save(str(SORTIE / f"pdf_page{i + 1}.png"))
        print("PDF :", pdf, len(imgs), "page(s)")
    f.minuteur.stop()
    f.zone_notif.quitter_vraiment = True
    f.close()
srv.shutdown()
print("captures dans", SORTIE)
