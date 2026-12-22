"""Monitoring : double-clic sous Windows (pythonw, pas de console). Lance le paquet app/ posé à côté de ce fichier.

02/12/2026 : un .pyw n'affiche jamais ses erreurs (Louis : « ça s'ouvre pas »). Ce lanceur montre donc toute erreur de
démarrage dans une fenêtre Windows (ctypes, sans Qt) et l'écrit dans %APPDATA%\\Monitoring\\demarrage.log. Si PySide6
manque, il propose de l'installer (py -m pip install --user PySide6) puis de relancer.
"""
import os
import subprocess
import sys
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
JOURNAL = Path(os.environ.get("APPDATA") or Path.home()) / "Monitoring" / "demarrage.log"


def noter(texte):
    try:
        JOURNAL.parent.mkdir(parents=True, exist_ok=True)
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(texte + "\n")
    except OSError:
        pass


def boite(texte, titre="Monitoring", oui_non=False):
    """Fenêtre Windows (MessageBoxW) ; True si « Oui ». Hors Windows : texte sur stderr."""
    try:
        import ctypes
        r = ctypes.windll.user32.MessageBoxW(0, texte, titre, (0x04 if oui_non else 0x00) | 0x40)
        return r == 6
    except Exception:
        sys.stderr.write(f"{titre} : {texte}\n")
        return False


def installer_pyside():
    py = Path(sys.executable)
    python = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" else py
    noter(f"installation de PySide6 avec {python}")
    r = subprocess.run([str(python), "-m", "pip", "install", "--user", "--upgrade", "PySide6"],
                       capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    noter(r.stdout[-3000:] + r.stderr[-3000:])
    return r.returncode == 0


def demarrer():
    noter(f"--- démarrage : Python {sys.version.split()[0]} ({sys.executable}), dossier {ICI}")
    try:
        import PySide6  # noqa: F401
    except ImportError:
        if boite("PySide6 (la bibliothèque des fenêtres) n'est pas installé sur ce PC.\n\n"
                 "L'installer maintenant ? (1 à 3 minutes, il faut Internet)\n\n"
                 "À la main, dans un terminal : py -m pip install PySide6", oui_non=True):
            if installer_pyside():
                boite("PySide6 est installé. Relance Monitoring (double-clic).")
            else:
                boite(f"L'installation a échoué. Détail dans :\n{JOURNAL}\n\n"
                      "À la main, dans un terminal : py -m pip install PySide6")
        return
    from app.fenetre import main
    main()


try:
    demarrer()
except SystemExit:
    raise
except BaseException:
    detail = traceback.format_exc()
    noter(detail)
    boite("Monitoring n'a pas pu démarrer.\n\n" + detail[-1500:] + f"\n\nJournal : {JOURNAL}")
