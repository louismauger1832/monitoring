"""MiseAJour.exe : fenêtre tkinter de mise à jour de Monitoring (J10 lot I, 05/12/2026).

Lancé par le bouton « Mettre à jour » de l'appli (app/mise_a_jour.py) :
    MiseAJour.exe --pid <PID de Monitoring> --source <partage>\\Monitoring --actuelle "0.9.1 (J10)" [--nouvelle …]
ou à la main (double-clic sur le partage : pas de PID, Monitoring.exe cherché par son nom).
Construit par working/construire_exe.py (PyInstaller --onefile --windowed) et copié dans final\\executable.
La logique (étapes, copie, rangement, reprise) est dans logique.py ; ici seulement l'affichage. Le travail tourne dans
un fil ; il envoie ses événements dans une file, que l'interface lit par after() (tkinter n'est jamais touché depuis
le fil). Python 3.9.
Lot O (07/12/2026) : MiseAJour.exe --construire (bouton « Mettre à jour » de l'appli 0.9.7+ quand le CODE est plus
récent que la version construite) : construction locale puis installation dans la même fenêtre (construction.py) ;
bouton « Voir le journal » en cas d'échec ; Fermer après un échec d'installation relance l'ancienne version. Sans
--construire : installation seule, comme avant (appelé ainsi par les appli 0.9.2 à 0.9.6).
J7 (31/12/2026) : MiseAJour.exe --revenir 2 (bouton « Revenir à la 2.0 » de la 3.0, ou « Revenir a la 2.0.cmd ») :
installation habituelle dont la source est la 2.0 gardée dans anciennes (app3/retour.py) ; la 3.0 y est rangée à son
tour. Aucune 2.0 gardée : refus affiché avant de fermer quoi que ce soit.
"""
import argparse
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk

ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)
if os.path.dirname(ICI) not in sys.path:            # J7 : app3/retour.py (recherche de la 2.0 gardée), sans Qt
    sys.path.append(os.path.dirname(ICI))

import construction  # noqa: E402
import logique  # noqa: E402

# couleurs de l'appli (theme.py, palette Nuit sombre)
FOND = "#050816"
CARTE = "#0d1330"
BORD = "#1c2550"
TEXTE = "#eef2ff"
DISCRET = "#9aa3c7"
BLEU = "#6f9bff"
ROSE = "#ff7fb0"
VERT = "#5ee3a1"
ORANGE = "#ffbf69"
ROUGE = "#ff6b81"
POLICE = "Segoe UI"

SYMBOLES = {"attente": ("○", DISCRET), "en_cours": ("◔", BLEU), "fait": ("✓", VERT),
            "attention": ("!", ORANGE), "erreur": ("✗", ROUGE)}


def melange(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def chemin_ressource(nom):
    """Fichier embarqué par PyInstaller (--add-data) ou posé à côté du script."""
    base = getattr(sys, "_MEIPASS", None) or ICI
    for d in (base, ICI, os.path.join(os.path.dirname(ICI), "app")):
        p = os.path.join(d, nom)
        if os.path.isfile(p):
            return p
    return None


class FenetreMaj:
    """La fenêtre. `travail` : objet logique.MiseAJour (rapporter branché sur la file par cette classe)."""

    def __init__(self, racine, travail, actuelle=None, nouvelle=None, fermer_auto_ms=5000, demarrer=True):
        self.r = racine
        self.travail = travail
        self.file = queue.Queue()
        travail._rapporter = self.file.put
        self.en_cours = False
        self.fini = False
        self.fermer_auto_ms = fermer_auto_ms
        self.fil = None

        r = racine
        r.title("Mise à jour de Monitoring")
        r.configure(bg=FOND)
        r.resizable(False, False)
        ico = chemin_ressource("monitoring.ico")
        if ico and os.name == "nt":
            try:
                r.iconbitmap(default=ico)
            except tk.TclError:
                pass
        r.protocol("WM_DELETE_WINDOW", self.fermer_demande)

        style = ttk.Style(r)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Maj.Horizontal.TProgressbar", troughcolor=CARTE, background=BLEU, bordercolor=BORD,
                        lightcolor=BLEU, darkcolor=BLEU, thickness=10)

        # bandeau dégradé bleu → rose
        self.bandeau = tk.Canvas(r, height=6, width=520, bg=FOND, highlightthickness=0, bd=0)
        self.bandeau.pack(fill="x")
        for x in range(520):
            self.bandeau.create_line(x, 0, x, 6, fill=melange(BLEU, ROSE, x / 519))

        haut = tk.Frame(r, bg=FOND, padx=26, pady=18)
        haut.pack(fill="x")
        tk.Label(haut, text="Mise à jour de Monitoring", bg=FOND, fg=TEXTE, font=(POLICE, 16, "bold"),
                 anchor="w").pack(fill="x")
        self.l_versions = tk.Label(haut, text=self._texte_versions(actuelle, nouvelle), bg=FOND, fg=DISCRET,
                                   font=(POLICE, 10), anchor="w")
        self.l_versions.pack(fill="x", pady=(2, 0))

        carte = tk.Frame(r, bg=CARTE, padx=18, pady=14, highlightthickness=1, highlightbackground=BORD)
        carte.pack(fill="x", padx=22)
        self.lignes = []
        for i, nom in enumerate(getattr(travail, "etapes", logique.ETAPES)):
            ligne = tk.Frame(carte, bg=CARTE)
            ligne.pack(fill="x", pady=2)
            s = tk.Label(ligne, text="○", width=2, bg=CARTE, fg=DISCRET, font=(POLICE, 12, "bold"))
            s.pack(side="left")
            col = tk.Frame(ligne, bg=CARTE)
            col.pack(side="left", fill="x", expand=True)
            t = tk.Label(col, text=f"{i + 1}. {nom}", bg=CARTE, fg=DISCRET, font=(POLICE, 11), anchor="w")
            t.pack(fill="x")
            d = tk.Label(col, text="", bg=CARTE, fg=DISCRET, font=(POLICE, 9), anchor="w", justify="left",
                         wraplength=400)
            d.pack(fill="x")
            self.lignes.append((s, t, d))

        bas = tk.Frame(r, bg=FOND, padx=22, pady=14)
        bas.pack(fill="x")
        self.barre = ttk.Progressbar(bas, style="Maj.Horizontal.TProgressbar", orient="horizontal",
                                     mode="determinate", maximum=1000, length=476)
        self.barre.pack(fill="x")
        self.l_detail = tk.Label(bas, text="", bg=FOND, fg=DISCRET, font=(POLICE, 9), anchor="w", justify="left",
                                 wraplength=476)
        self.l_detail.pack(fill="x", pady=(6, 0))

        # zone d'erreur (cachée tant que tout va bien)
        self.z_erreur = tk.Frame(r, bg=FOND, padx=22)
        self.l_err_titre = tk.Label(self.z_erreur, text="", bg=FOND, fg=ROUGE, font=(POLICE, 11, "bold"), anchor="w")
        self.l_err_titre.pack(fill="x")
        self.l_err = tk.Label(self.z_erreur, text="", bg=FOND, fg=TEXTE, font=(POLICE, 9), anchor="w", justify="left",
                              wraplength=476)
        self.l_err.pack(fill="x", pady=(2, 0))

        self.boutons = tk.Frame(r, bg=FOND, padx=22, pady=14)
        self.boutons.pack(fill="x", side="bottom")
        self.b_fermer = self._bouton(self.boutons, "Fermer", self.fermer, plein=False)
        self.b_reessayer = self._bouton(self.boutons, "Réessayer", self.reessayer, plein=True)
        self.b_journal = self._bouton(self.boutons, "Voir le journal", self.voir_journal, plein=False)   # lot O
        self.b_fermer.pack(side="right")
        self._montrer_boutons(False)

        r.update_idletasks()
        largeur, hauteur = 520, r.winfo_reqheight()
        x = (r.winfo_screenwidth() - largeur) // 2
        y = (r.winfo_screenheight() - hauteur) // 3
        r.geometry(f"{largeur}x{hauteur}+{max(0, x)}+{max(0, y)}")
        r.after(60, self._lire_file)
        if demarrer:
            r.after(150, self.demarrer)

    # ------------------------------------------------------------------ éléments
    @staticmethod
    def _texte_versions(actuelle, nouvelle):
        a, n = actuelle or "version installée inconnue", nouvelle or "?"
        return f"{a}  →  {n}"

    def _bouton(self, parent, texte, action, plein):
        b = tk.Label(parent, text=texte, bg=BLEU if plein else CARTE, fg=FOND if plein else TEXTE,
                     font=(POLICE, 10, "bold"), padx=18, pady=7, cursor="hand2",
                     highlightthickness=1, highlightbackground=BLEU if plein else BORD)
        survol = ROSE if plein else BORD
        repos = BLEU if plein else CARTE
        b.bind("<Enter>", lambda e: b.configure(bg=survol))
        b.bind("<Leave>", lambda e: b.configure(bg=repos))
        b.bind("<Button-1>", lambda e: action())
        return b

    def _montrer_boutons(self, erreur):
        if erreur:
            self.b_reessayer.pack(side="right", padx=(0, 10))
            self.b_journal.pack(side="left")
            self.z_erreur.pack(fill="x", before=self.boutons)
        else:
            self.b_reessayer.pack_forget()
            self.b_journal.pack_forget()
            self.z_erreur.pack_forget()

    def voir_journal(self):
        """Lot O : ouvre construction.log (échec de construction) ou maj.log."""
        ouvrir = getattr(self.travail, "ouvrir_journal", None)
        if ouvrir is not None:
            ok = ouvrir()
        else:
            ok = bool(self.travail.journal.chemin) and self.travail.sys.ouvrir(self.travail.journal.chemin)
        if not ok:
            self.l_detail.configure(text="Journal impossible à ouvrir : " + (self.travail.journal.chemin or "—"),
                                    fg=ORANGE)

    # ------------------------------------------------------------------ travail
    def demarrer(self):
        if self.en_cours:
            return
        self.en_cours = True
        self._montrer_boutons(False)
        self.b_fermer.configure(fg=DISCRET)
        self.fil = threading.Thread(target=self.travail.executer, daemon=True, name="maj")
        self.fil.start()

    def reessayer(self):
        if not self.en_cours and not self.fini:
            for i in range(self.travail.prochaine, len(self.lignes)):
                self.marquer(i, "attente", "")
            self.demarrer()

    def _lire_file(self):
        try:
            while True:
                self.traiter(self.file.get_nowait())
        except queue.Empty:
            pass
        if self.fil is not None and not self.fil.is_alive() and self.en_cours and self.file.empty():
            self.en_cours = False                   # fil fini (succès ou erreur déjà affichés)
            self.b_fermer.configure(fg=TEXTE)
        self.r.after(60, self._lire_file)

    def traiter(self, evt):
        genre = evt[0]
        if genre == "etape":
            _, i, etat, detail = evt
            self.marquer(i, etat, detail)
        elif genre == "progres":
            _, fraction, detail = evt
            self.barre["value"] = int(1000 * max(0.0, min(1.0, fraction)))
            if detail:
                self.l_detail.configure(text=detail, fg=DISCRET)
        elif genre == "erreur":
            _, titre, detail = evt
            self.l_err_titre.configure(text=titre)
            self.l_err.configure(text=detail)
            self.l_detail.configure(text="Journal : " + (self.travail.journal.chemin or "—"))
            self._montrer_boutons(True)
        elif genre == "fin":
            self.fini = True
            self.l_detail.configure(text=evt[1] + "  Cette fenêtre se ferme toute seule.", fg=VERT)
            self.barre["value"] = 1000
            if self.fermer_auto_ms:
                self.r.after(self.fermer_auto_ms, self.fermer)

    def marquer(self, i, etat, detail):
        s, t, d = self.lignes[i]
        sym, coul = SYMBOLES.get(etat, SYMBOLES["attente"])
        s.configure(text=sym, fg=coul)
        t.configure(fg=TEXTE if etat != "attente" else DISCRET,
                    font=(POLICE, 11, "bold" if etat == "en_cours" else "normal"))
        if detail or etat == "attente":
            d.configure(text=detail, fg=ORANGE if etat == "attention" else (ROUGE if etat == "erreur" else DISCRET))

    # ------------------------------------------------------------------ fermeture
    def fermer_demande(self):
        if self.en_cours and getattr(self.travail, "interruptible", False):
            # correction 8 : pendant la vérification / l'attente du verrou, rien n'est encore touché : on peut fermer
            self.travail.annule = True
            self.en_cours = False
            try:
                self.r.destroy()
            except tk.TclError:
                pass
            return
        if self.en_cours:
            self.l_detail.configure(text="Mise à jour en cours : la fenêtre se fermera toute seule à la fin.",
                                    fg=ORANGE)
            return
        self.fermer()

    def fermer(self):
        if self.en_cours:
            return self.fermer_demande()
        if not self.fini:                       # lot O : échec après la fermeture de Monitoring → il est relancé
            relancer = getattr(self.travail, "relancer_ancienne", None)
            if relancer is not None:
                try:
                    relancer()
                except Exception:   # noqa: BLE001
                    pass
        try:
            self.r.destroy()
        except tk.TclError:
            pass


def flux_surs():
    """Correction 4 : en --windowed (PyInstaller, Python 3.9), sys.stdout / sys.stderr valent None ; argparse écrit
    son erreur dans stderr et plantait (AttributeError) au lieu de sortir proprement (code 2). Redirigés vers
    os.devnull."""
    for nom in ("stdout", "stderr"):
        if getattr(sys, nom) is None:
            setattr(sys, nom, open(os.devnull, "w", encoding="utf-8"))


def arguments(argv=None):
    flux_surs()
    p = argparse.ArgumentParser(description="Mise à jour de Monitoring")
    p.add_argument("--pid", type=int, default=None)
    p.add_argument("--source", default=None)
    p.add_argument("--actuelle", default=None)
    p.add_argument("--nouvelle", default=None)
    p.add_argument("--cible", default=None)
    p.add_argument("--anciennes", default=None)
    p.add_argument("--journal", default=None)
    p.add_argument("--construire", action="store_true",
                   help="lot O : construire d'abord si le code du partage est plus récent")
    p.add_argument("--racine", default=None, help="dossier monitoring du partage (essais)")
    p.add_argument("--revenir", type=int, default=None, metavar="MAJEUR",
                   help="J7 : réinstaller la version gardée de ce numéro majeur (2 : la 2.0) depuis anciennes")
    return p.parse_args(argv)


def preparer(a):
    """Objet logique.MiseAJour + versions affichées, d'après les arguments."""
    ch = logique.chemins_par_defaut()
    exe_dir = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else None
    source = a.source or logique.source_par_defaut(exe_dir)
    cible = a.cible or ch["cible"]
    if a.revenir is not None:                                   # J7 : retour à la 2.0 (depuis la 3.0 ou le .cmd)
        return preparer_retour(a, ch, cible)
    if a.construire:                                            # lot O : construction puis installation
        travail = construction.Enchainement(a.racine or construction.RACINE_PARTAGE, cible,
                                            a.anciennes or ch["anciennes"], pid=a.pid,
                                            journal=logique.Journal(a.journal or ch["journal"]))
        actuelle = a.actuelle or logique.lire_version(cible)
        nouvelle = a.nouvelle or construction.lire_version_code(
            construction.fichier_version_code(travail.travail_dir)) or logique.lire_version(travail.source_partage)
        return travail, actuelle, nouvelle
    travail = logique.MiseAJour(source, cible, a.anciennes or ch["anciennes"], pid=a.pid,
                                journal=logique.Journal(a.journal or ch["journal"]),
                                registre=logique.registre_du_partage(source))      # lot P
    actuelle = a.actuelle or logique.lire_version(cible)
    nouvelle = a.nouvelle or logique.lire_version(source)
    return travail, actuelle, nouvelle


def preparer_retour(a, ch, cible):
    """J7 : source = la version gardée dans anciennes (app3/retour.py, la même recherche que la 3.0). Rien à revenir
    → logique.Refus : l'erreur est dite AVANT toute fermeture (Monitoring reste ouvert, rien n'est touché)."""
    from app3 import retour
    anciennes = a.anciennes or ch["anciennes"]
    journal = logique.Journal(a.journal or ch["journal"])
    actuelle = a.actuelle or logique.lire_version(cible)
    voulue = f"{a.revenir}.x"
    if retour.deja_en(a.revenir, cible):
        return (logique.Refus(f"Déjà en {logique.lire_version(cible)}",
                              f"La version installée ({cible}) est déjà une {voulue} : rien à faire.", journal),
                actuelle, voulue)
    trouvee = retour.trouver(anciennes, a.revenir)
    if trouvee is None:
        return (logique.Refus(f"Aucune {voulue} gardée sur ce PC",
                              f"Rien dans {anciennes} : rien n'a été changé, Monitoring reste tel quel. Réinstaller "
                              "la 2.0 depuis la page des versions de GitHub (Monitoring-2.0.zip).", journal),
                actuelle, voulue)
    travail = logique.MiseAJour(trouvee["chemin"], cible, anciennes, pid=a.pid, journal=journal)
    return travail, actuelle, trouvee["version"]


def principal(argv=None):
    a = arguments(argv)
    try:
        os.makedirs(logique.chemins_par_defaut()["travail"], exist_ok=True)
        os.chdir(logique.chemins_par_defaut()["travail"])      # jamais dans le dossier qu'on va déplacer
    except OSError:
        pass
    travail, actuelle, nouvelle = preparer(a)
    travail.journal.ecrire(f"MiseAJour.exe : {actuelle} -> {nouvelle} (pid {a.pid})")
    racine = tk.Tk()
    FenetreMaj(racine, travail, actuelle, nouvelle)
    racine.mainloop()


if __name__ == "__main__":
    principal()
