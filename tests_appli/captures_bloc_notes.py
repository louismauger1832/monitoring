"""Captures du Bloc-notes (18/12/2026) : onglet « Bloc-notes » vide, texte saisi, envoyé, erreur (jeton refusé et trop
de notes) ; sombre et clair ; 1000 × 700 et 1280 × 800 ; plus la barre latérale à 960 × 640. Contre le faux relais
(faux_relais/faux_notes.py, fichier de notes d'ESSAI). Sans animation (capture_calme).
Usage : venv/bin/python tests_appli/captures_bloc_notes.py [DOSSIER]   (défaut : working/captures/bloc_notes)"""
import os
import socket
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MONITORING_NOTES_ESSAI", os.path.join(tempfile.mkdtemp(prefix="notes_essai_"), "notes.txt"))
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "bloc_notes")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok")
URL = f"http://127.0.0.1:{port}"
app = creer_application(["capt"])
NOTE = ("Pense à regarder pourquoi la batterie du serveur descend la nuit.\n"
        "Et ajoute le PC du lycée dans le rapport du lundi.")


def mode(nom):
    urllib.request.urlopen(urllib.request.Request(f"{URL}/_note/{nom}", data=b"", method="POST"), timeout=5).read()


def envoyer(p):
    p.envoyer()
    att(8, lambda: not p.envoi_en_cours)
    att(0.5)


def photo(f, nom):
    att(0.3)
    f.grab().save(str(SORTIE / nom))
    print(nom, flush=True)


for th in ("sombre", "clair"):
    for taille in ((1000, 700), (1280, 800)):
        suf = f"{th}_{taille[0]}x{taille[1]}.png"
        mode("reinitialiser")
        f = Fenetre(dict(config.DEFAUTS, relais=URL, jeton=faux_relais.JETON, theme=th))
        f.resize(*taille)
        f.show()
        att(6, f.a_jour)
        f.aller("notes")
        p = f.pages["notes"]
        att(1.2)                                  # transition « profondeur verre » finie
        p.zone.clear()
        photo(f, f"vide_{suf}")
        p.zone.setPlainText(NOTE)
        p.zone.setFocus()
        photo(f, f"texte_{suf}")
        envoyer(p)
        photo(f, f"envoye_{suf}")
        p.zone.setPlainText(NOTE)
        f.cnx.jeton = "jeton-faux"
        envoyer(p)
        photo(f, f"erreur_jeton_{suf}")
        f.cnx.jeton = faux_relais.JETON
        mode("trop")
        envoyer(p)
        photo(f, f"erreur_trop_{suf}")
        mode("normal")
        p.zone.setPlainText("x" * 8050)
        photo(f, f"trop_long_{suf}")
        p.zone.clear()
        p.garder_brouillon()
        if taille == (1000, 700):
            f.resize(960, 640)
            att(0.6)
            photo(f, f"minimum_{th}_960x640.png")
        f.close()
        f.deleteLater()
        att(0.2)

srv.shutdown()
srv.server_close()
print("fini", SORTIE, flush=True)
