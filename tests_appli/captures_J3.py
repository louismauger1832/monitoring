"""Captures J3 : page Cloud dans la VRAIE fenêtre (fond, barre latérale), faux relais + faux WebDAV, sombre et clair."""
import os, socket, sys, time, tempfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtWidgets import QApplication
import faux_relais, faux_webdav
from app import cloud as page_cloud, cloud_client as cc, config, theme
from app.fenetre import Fenetre, creer_application

def attendre(cond, s=8):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if cond(): return True
        time.sleep(0.01)
    return cond()

SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J3")
SORTIE.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="cloud_capt_"))
os.environ["MONITORING_DOSSIER"] = str(tmp / "conf")
cc.keyring = None
(tmp / "dl").mkdir()
page_cloud.dossier_telechargements = lambda: tmp / "dl"
racine = tmp / "cloud"
for d in ("Documents", "Photos", "Vidéos", "Musique"): (racine / d).mkdir(parents=True)
(racine / "Documents" / "Facture été 2026.pdf").write_bytes(b"%PDF" + b"x" * 250000)
(racine / "Lisez-moi.md").write_text("bonjour")
(racine / "Nextcloud.png").write_bytes(b"x" * 54000)
web = faux_webdav.demarrer(str(racine))
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
relais = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for nom_theme in ("sombre", "clair"):
    for taille in ((1280, 800), (1000, 700)):
        cc._memoire.clear()
        conf = dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=nom_theme,
                    cloud=f"http://127.0.0.1:{web.server_port}")
        f = Fenetre(conf); f.resize(*taille); f.show()
        attendre(lambda: f.a_jour())
        f.aller("cloud"); attendre(lambda: False, 1.3)
        f.grab().save(str(SORTIE / f"{nom_theme}_{taille[0]}x{taille[1]}_cloud_connexion.png"))
        p = f.pages["cloud"]; p.e_mdp.setText("mdp-essai"); p._se_connecter()
        attendre(lambda: p.liste.count() == 7); attendre(lambda: False, 1.0)
        p.liste.item(1).setSelected(True)
        f.grab().save(str(SORTIE / f"{nom_theme}_{taille[0]}x{taille[1]}_cloud_liste.png"))
        p._double_clic(p.liste.item(0)); attendre(lambda: p.chemin == "Documents/" and p.liste.count() == 1)
        p.liste.item(0).setSelected(True); p._telecharger_selection(); attendre(lambda: False, 1.5)
        assert f.pages['cloud'].contenu.width() <= f.pages['cloud'].viewport().width() + 1, 'débordement'
        f.grab().save(str(SORTIE / f"{nom_theme}_{taille[0]}x{taille[1]}_cloud_dossier_transfert.png"))
        f.minuteur.stop(); f.close()
print("captures dans", SORTIE)
