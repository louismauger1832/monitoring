"""Onglet Bloc-notes de Monitoring 3.0 (J5 lot B, 24/12/2026) : notes rangées par projet, « fait », envoi à une
discussion Claude choisie.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoins 21 et 25) : il écrit « énormément » dans le bloc-notes (idées de prompt quand il n'a plus de
  tokens), sur le PC du lycée (partage de connexion du téléphone, coupures) comme sur le PC fixe ; il veut ranger ses
  notes par projet, cocher celles qui sont faites, et en envoyer une à la discussion Claude de son choix.
  Ce qui ne doit jamais arriver : perdre une note (ancienne note 2.0, note écrite hors ligne, texte tapé puis appli
  fermée) ; une note qui saute sous la souris au moment de la cocher ; une demande au relais pour rien.
  Règles toujours vraies :
    1. Rien n'est perdu : toute saisie est écrite sur le disque du PC (notes_v3.json, écriture atomique) AVANT
       d'être envoyée ; une modification ne quitte la file d'attente que quand le relais l'a acceptée ; un refus est
       gardé et montré, jamais jeté ; un conflit de texte entre les deux PC donne une 2e note, pas un écrasement ; on
       ne supprime pas, on met à la corbeille (restaurable).
    2. Une seule source de vérité par état : le magasin du relais (GET /v3/notes) ; l'écran montre SA copie avec les
       modifications en attente appliquées par-dessus (Carnet.vue(), calculée, jamais stockée à part).
    3. Le fil de l'interface ne touche jamais le réseau (requetes.Acces) ; au plus une lecture et un envoi en vol.
    4. Rien ne bouge sous la souris : lignes de hauteur fixe, ordre fixe (date de création) ; une note cochée reste à
       sa place tant que la souris est sur la liste (ListeStable), puis rejoint « Faites ».
    5. Économe : lecture des seules notes changées (?depuis=rev), toutes les 20 s et seulement onglet affiché ; page
       cachée : rien, sauf vider la file d'attente (geste de Louis) quand le réseau revient.
  Architecture retenue : magasin sur le relais + carnet local (copie + file d'opérations idempotentes). Comparé à :
  notes seulement sur le PC (rejeté : les deux PC ne verraient pas les mêmes notes) ; notes seulement sur le relais,
  écrites en direct (rejeté : une note tapée au lycée pendant une coupure serait perdue ou bloquée).
  Envoi à une discussion : POST /v3/notes/<id>/envoyer ; la note est lue par la discussion à son prochain message
  (hook, voir jalons/J15_v3/spec_notes_v3.md) ; l'appli montre « en attente » puis « lue à HH:MM ».
J22 lot B (01/01/2027, retour de Louis n° 8) :
  Besoin : une note lue par un agent est exécutée ; à la fin, l'agent la coche « faite » (ou « pas finie ») et peut
  laisser un retour collé à la note. Louis range ses notes dans des onglets de premier niveau Projets · Finalisés,
  chacun avec les mêmes sous-onglets par projet, et une Corbeille générale, à part (ni dans l'un ni dans l'autre).
  Règles ajoutées :
    6. Une note est dans UN seul onglet de premier niveau, calculé depuis la vue (règle 2) : supprimée -> Corbeille ;
       sinon faite -> Finalisés ; sinon -> Projets. Aucun état « onglet de la note » n'est gardé à part.
    7. Le retour de l'agent (champ « retour » du relais, liste de {texte, date, session, fait}) est montré tel quel,
       sous le texte de la note, dans une zone de hauteur FIXE (défile si long) : rien ne bouge quand il arrive ;
       « pas finie » (dernier retour fait = false) se voit dans la liste et dans la note. Champs absents (ancien
       relais) : rien n'est montré, rien ne casse.
    8. Les onglets Projets · Finalisés · Corbeille sont dans l'en-tête (widget `droite`, comme Système) ; un clic
       sur l'onglet déjà choisi ne fait rien (double-clic sans effet).
  « À ranger » n'est un sous-onglet NI de Projets NI de Finalisés (correction C6, décision de l'engineer conforme au
  départ : « tous les projets, sans l'onglet arrangé ») : une note pas encore rangée se trouve dans « Toutes » de son
  onglet, rien n'est caché ; « À ranger » reste le projet par défaut d'une note nouvelle (liste déroulante).
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import copy
import html
import hashlib
import json
import os
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QFontMetrics, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QHBoxLayout, QPlainTextEdit,
                               QScrollArea, QSizePolicy, QTextEdit, QVBoxLayout, QWidget)

from . import reglages
from .page_processus import conf_de, fenetre_reduite
from .page_tailscale import BoutonFixe, ListeStable
from .requetes import Acces, en_dict
from .ui import cartes, theme
from .ui.cartes import SousOnglets, TexteStatut
from .ui.theme import pluriel

FICHIER = "notes_v3.json"
VERSION_CARNET = 1
PERIODE_S = 20.0                  # lecture des notes changées, onglet affiché
RELANCE_S = 30.0                  # file d'attente non vide et relais injoignable : nouvel essai
DISCUSSIONS_S = 60.0              # liste des discussions (GET /v3/claude) : relue au plus toutes les 60 s
DELAI_TEXTE_MS = 800              # texte enregistré 0,8 s après la dernière frappe
DELAI_ENVOI_MS = 600              # envoi au relais 0,6 s après le dernier changement
TEXTE_MAX = 8000
OPS_MAX = 50
A_RANGER = "À ranger"
FICHIER_GENERAL = "fichier"
TOUTES, CORBEILLE = "__toutes", "__corbeille"
PROJETS, FINALISES, ONGLET_CORBEILLE = "projets", "finalises", "corbeille"
ONGLETS = ((PROJETS, "Projets"), (FINALISES, "Finalisés"))      # + Corbeille, à part (à droite)
TITRES_ONGLET = {PROJETS: "Projets", FINALISES: "Finalisés", ONGLET_CORBEILLE: "Corbeille"}
RETOUR_LIGNES = 4                 # hauteur fixe de la zone « Retour de l'agent » (en lignes de texte)
CLE_BROUILLON_20 = "brouillon_note"      # brouillon de la 2.0 (config.json) : repris une fois comme note
LIBELLES = {A_RANGER: "À ranger", "monitoring": "Monitoring", "Orbit": "Orbit", "site_familial": "Site familial",
            "devis_serv": "Devis", "cloud": "Cloud", "cartable": "Cartable", "tension_servs": "Relais",
            "agentic_workflow": "Agents", "Projet": "Général", "linux": "Linux", "statut": "Statut"}
ETATS_DISC = {"au_travail": "au travail", "au_repos": "au repos", "attente": "attend Louis", "fermee": "fermée",
              "inconnu": "ouverte"}


LISTE_MIN = 120                   # largeur minimale d'une liste déroulante du panneau de la note


def id_envoi(nid, session, texte):
    """Identifiant d'un geste « envoyer CETTE note (ce texte) à CETTE discussion » : le même geste refait (double-clic,
    réponse perdue) a le même identifiant, et le relais ne l'envoie pas deux fois."""
    return "e-" + hashlib.sha1(f"{nid}\0{session}\0{texte}".encode("utf-8")).hexdigest()[:20]


def libelle_projet(p):
    p = str(p or A_RANGER)
    return LIBELLES.get(p) or (p[:1].upper() + p[1:])


def heure_txt(iso_, maintenant=None):
    """« 18:22 » aujourd'hui, « 23/12 18:22 » cette année, « 23/12/2025 » avant."""
    try:
        d = datetime.fromisoformat(str(iso_))
    except ValueError:
        return "—"
    n = maintenant or datetime.now()
    if d.date() == n.date():
        return d.strftime("%H:%M")
    return d.strftime("%d/%m %H:%M") if d.year == n.year else d.strftime("%d/%m/%Y")


def premiere_ligne(texte, n=140):
    for l in str(texte or "").split("\n"):
        if l.strip():
            l = " ".join(l.split())
            return l if len(l) <= n else l[:n - 1] + "…"
    return "(vide)"


def nettoyer(texte):
    """Comme le relais (notes_v3.nettoyer) : rien n'est refusé là-bas pour une raison qu'on aurait pu voir ici."""
    texte = str(texte).replace("\r\n", "\n").replace("\r", "\n")
    import unicodedata
    return "".join(c for c in texte if c in "\n\t" or unicodedata.category(c) != "Cc").strip()


def texte_envoi(e, maintenant=None):
    titre = e.get("titre") or "discussion"
    if e.get("etat") == "lue":
        return f"lue par « {titre} » à {heure_txt(e.get('lue'), maintenant)}"
    if e.get("etat") == "ecrite":
        return f"écrite dans le fichier lu par la prochaine discussion ({heure_txt(e.get('heure'), maintenant)})"
    return f"envoyée à « {titre} » à {heure_txt(e.get('heure'), maintenant)} · lue à son prochain message"


def poser_actif(bouton, actif, genre):
    """Bouton « primaire » inactif (J6, D11) : en pâle, le fond bleu restait avec un texte à peine plus clair, et on
    ne voyait pas qu'il était inactif. Inactif = bouton neutre (fond clair, texte éteint) ; actif = son genre."""
    voulu = genre if actif else ""
    if (bouton.property("genre") or "") != voulu:
        bouton.setProperty("genre", voulu)
        largeur_fixe = bouton.maximumWidth() if bouton.maximumWidth() < 16777215 else None
        bouton.definir_texte(bouton.texte)         # repolit le style du thème
        if largeur_fixe:                           # Bouton._theme remet une largeur minimale : la largeur fixe revient
            bouton.setFixedWidth(largeur_fixe)
    bouton.setEnabled(actif)


_DERNIER_NS = [0]


def id_croissant():
    """Identifiant de note qui croît avec le temps (J6, D11) : le relais garde « cree » à la seconde près, et
    l'ordre fixe trie (cree, id) ; avec un id au hasard, trois notes de la même seconde sortaient dans le désordre.
    « n3- » + 16 chiffres hexadécimaux du temps en ns (strictement croissant dans ce processus) + 6 au hasard
    (deux PC dans la même nanoseconde) : 25 caractères, accepté par le relais ([A-Za-z0-9_-]{8,40})."""
    ns = max(time.time_ns(), _DERNIER_NS[0] + 1)
    _DERNIER_NS[0] = ns
    return f"n3-{ns:016x}{uuid.uuid4().hex[:6]}"


# ================================================================== carnet (sans Qt, sans réseau : testable seul)
class Carnet(object):
    """Copie locale du magasin du relais + file des opérations en attente, dans UN fichier (règle 1)."""

    def __init__(self, chemin, nouvel_id=None, horloge=datetime.now):
        self.chemin = Path(chemin)
        self.nouvel_id = nouvel_id or id_croissant
        self.horloge = horloge
        self.serveur = {}             # id -> note telle que le relais l'a rendue
        self.rev = None               # révision du dernier GET (None : jamais lu)
        self.projets_relais = []
        self.attente = []             # opérations non encore acceptées (ordre de saisie)
        self.en_vol = 0               # nombre d'opérations (en tête de file) parties dans l'envoi en cours
        self.refus = []               # opérations refusées par le relais (gardées et montrées, règle 1)
        self.brouillon = ""           # zone « Nouvelle note »
        self.brouillons_notes = {}    # id -> texte de la note ouverte qui ne peut pas encore partir (> 8000)
        self.avances = {}             # id -> [(base envoyée, révision obtenue)] : nos propres textes acceptés
        self.repris_20 = []           # empreintes des brouillons 2.0 déjà repris
        self.envoi_relais = {"fichier": True, "discussions": True}
        self.derniere_synchro = None  # heure locale (epoch) du dernier GET réussi
        self.mise_de_cote = None      # copie faite avant une reprise (relais remis à zéro)
        self.illisible = None         # chemin où un fichier illisible a été mis de côté (jamais effacé)
        self.charger()

    # ---- fichier
    @staticmethod
    def _lire_json(chemin):
        d = json.loads(Path(chemin).read_text(encoding="utf-8"))
        if not isinstance(d, dict) or d.get("version") != VERSION_CARNET:
            raise ValueError("version")
        return d

    def charger(self):
        try:
            d = self._lire_json(self.chemin)
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            # Fichier abîmé : mis de côté (pas effacé) ; on reprend sa version précédente, sinon la copie du relais.
            cote = self.chemin.with_name(f"{self.chemin.name}.illisible_{int(time.time())}")
            try:
                os.replace(self.chemin, cote)
                self.illisible = str(cote)
            except OSError:
                pass
            try:
                d = self._lire_json(self.chemin.with_name(self.chemin.name + ".prec"))
            except (OSError, ValueError):
                return
        self.serveur = {n["id"]: n for n in d.get("serveur") or [] if isinstance(n, dict) and n.get("id")}
        self.rev = d.get("rev") if isinstance(d.get("rev"), int) else None
        self.projets_relais = [p for p in d.get("projets") or [] if isinstance(p, str)]
        self.attente = [o for o in d.get("attente") or [] if isinstance(o, dict) and o.get("id")]
        self.refus = [r for r in d.get("refus") or [] if isinstance(r, dict)]
        self.brouillon = d.get("brouillon") if isinstance(d.get("brouillon"), str) else ""
        b = d.get("brouillons_notes")
        self.brouillons_notes = {k: v for k, v in b.items() if isinstance(v, str)} if isinstance(b, dict) else {}
        self.repris_20 = [x for x in d.get("repris_20") or [] if isinstance(x, str)]

    def ecrire(self):
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        d = {"version": VERSION_CARNET, "rev": self.rev, "projets": self.projets_relais,
             "serveur": list(self.serveur.values()), "attente": self.attente, "refus": self.refus,
             "brouillon": self.brouillon, "brouillons_notes": self.brouillons_notes, "repris_20": self.repris_20[-20:]}
        tmp = self.chemin.with_name(self.chemin.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        if self.chemin.exists():
            try:
                shutil.copy2(self.chemin, self.chemin.with_name(self.chemin.name + ".prec"))
            except OSError:
                pass
        os.replace(tmp, self.chemin)

    # ---- vue (règle 2 : copie du relais + attente appliquée par-dessus)
    def vue(self):
        v = copy.deepcopy(self.serveur)
        for op in self.attente:
            if op["op"] == "creer":
                if op["id"] not in v:
                    v[op["id"]] = {"id": op["id"], "texte": op["texte"], "projet": op.get("projet") or A_RANGER,
                                   "fait": bool(op.get("fait")), "supprimee": bool(op.get("supprimee")), "cree": op.get("cree"),
                                   "envois": [], "origine": "v3"}
                v[op["id"]]["_attente"] = True
            elif op["op"] == "modifier" and op["id"] in v:
                v[op["id"]].update(op["champs"])
                v[op["id"]]["_attente"] = True
        return v

    def en_attente(self, nid):
        return any(o["id"] == nid for o in self.attente)

    def sur_relais(self, nid):
        return nid in self.serveur

    # ---- saisie
    def creer(self, texte, projet=None):
        t = nettoyer(texte)
        if not t:
            raise ValueError("La note est vide.")
        if len(t) > TEXTE_MAX:
            raise ValueError(f"Trop long : {TEXTE_MAX} caractères au plus.")
        nid = self.nouvel_id()
        self.attente.append({"op": "creer", "id": nid, "texte": t, "projet": projet or A_RANGER, "fait": False,
                             "cree": self.horloge().replace(microsecond=0).isoformat()})
        return nid

    def modifier(self, nid, base=None, **champs):
        """Change texte / projet / fait / supprimee. Fusionné avec une opération pas encore partie (une seule
        opération par note dans la file la plupart du temps : peu de données). base = révision de la note que Louis
        avait sous les yeux en écrivant (texte) : le relais refuse d'écraser un texte changé depuis."""
        if "texte" in champs:
            champs["texte"] = nettoyer(champs["texte"])
            if not champs["texte"]:
                raise ValueError("Une note vide n'est pas enregistrée (utilise la corbeille).")
            if len(champs["texte"]) > TEXTE_MAX:
                raise ValueError(f"Trop long : {TEXTE_MAX} caractères au plus.")
        if nid not in self.vue():
            raise KeyError(nid)
        for i in range(len(self.attente) - 1, self.en_vol - 1, -1):     # seulement ce qui n'est pas parti
            op = self.attente[i]
            if op["id"] != nid:
                continue
            if op["op"] == "creer":
                for k, v in champs.items():
                    if k != "supprimee":
                        op[k] = v
                if "supprimee" not in champs:
                    return
                champs = {"supprimee": champs["supprimee"]}
                break
            op["champs"].update(champs)
            if base is not None:
                op["base"] = min(op.get("base", base), base)
            return
        if base is None:
            base = (self.serveur.get(nid) or {}).get("rev", 0)
        self.attente.append({"op": "modifier", "id": nid, "champs": dict(champs), "base": base})

    def prendre_brouillon_20(self, texte):
        """Brouillon de la 2.0 (config.json) repris UNE fois comme note « À ranger » (jamais effacé là-bas)."""
        t = nettoyer(texte or "")
        if not t:
            return None
        h = hashlib.sha1(t.encode("utf-8")).hexdigest()[:16]
        if h in self.repris_20:
            return None
        self.repris_20.append(h)
        ids = [self.creer(t[i:i + TEXTE_MAX], A_RANGER) for i in range(0, len(t), TEXTE_MAX) if t[i:i + TEXTE_MAX].strip()]
        return ids[0] if ids else None      # plus de 8000 caractères : coupé en plusieurs notes, rien de perdu

    # ---- échanges avec le relais
    def lot(self):
        """Opérations à envoyer (en tête de file), marquées en vol ; [] si un envoi est déjà parti ou rien à faire."""
        if self.en_vol or not self.attente:
            return []
        ops = self.attente[:OPS_MAX]
        self.en_vol = len(ops)
        return [{k: v for k, v in o.items()} for o in ops]

    def recu_lot(self, code, d):
        """Réponse de POST /v3/notes. Rend un message d'erreur (ou None). Rien n'est retiré de la file sans un « ok »
        du relais pour CETTE opération (règle 1)."""
        n, self.en_vol = self.en_vol, 0
        partis, reste = self.attente[:n], self.attente[n:]
        if code != 200 or not isinstance(d, dict) or not isinstance(d.get("resultats"), list) \
                or len(d["resultats"]) != len(partis):
            return (d.get("erreur") if isinstance(d, dict) else None) or "Envoi impossible."
        garder, nouvelles = [], []
        for op, r in zip(partis, d["resultats"]):
            r = r if isinstance(r, dict) else {}
            if r.get("ok") and isinstance(r.get("note"), dict):
                self.serveur[op["id"]] = r["note"]
                texte_envoye = op["op"] == "creer" or "texte" in op.get("champs", {})
                if texte_envoye and not r.get("conflit_texte") and isinstance(r["note"].get("rev"), int):
                    # notre propre texte est accepté : ce qui en dérive (file, note ouverte) part de sa révision
                    self._avancer(op["id"], op.get("base", 0) if op["op"] == "modifier" else 0, r["note"]["rev"],
                                  reste)
                if r.get("conflit_texte") and op["op"] == "modifier":
                    # l'autre PC a changé le texte entre-temps : le nôtre devient une 2e note (rien d'écrasé)
                    nid = self.nouvel_id()
                    nouvelles.append({"op": "creer", "id": nid, "texte": op["champs"]["texte"],
                                      "projet": op["champs"].get("projet") or r["note"].get("projet") or A_RANGER,
                                      "fait": False, "cree": self.horloge().replace(microsecond=0).isoformat()})
                continue
            c = r.get("code")
            if c == 404 and op["op"] == "modifier":
                # le relais ne connaît plus la note (magasin remis à zéro ?) : on la recrée entière
                v = self.vue().get(op["id"]) or {}
                if v.get("texte"):
                    nouvelles.append({"op": "creer", "id": op["id"], "texte": v["texte"],
                                      "projet": v.get("projet") or A_RANGER, "fait": bool(v.get("fait")),
                                      "cree": v.get("cree")})
                    self.serveur.pop(op["id"], None)
                    continue
            if c in (400, 413):
                refus = {"op": op, "erreur": r.get("erreur") or f"refusé ({c})",
                         "heure": self.horloge().replace(microsecond=0).isoformat()}
                self.refus.append(refus)
                self._journal_refus(refus)
                continue
            garder.append(op)          # 5xx, 507, inconnu : on réessaiera
        self.attente = garder + nouvelles + reste
        if isinstance(d.get("rev"), int) and self.rev is not None and d["rev"] < self.rev:
            self.rev = None            # le relais est revenu en arrière : relire tout
        return None if not garder else "Le relais n'a pas tout accepté : nouvel essai bientôt."

    def _avancer(self, nid, base, rev, file_):
        self.avances.setdefault(nid, []).append((base, rev))
        del self.avances[nid][:-20]
        for o in file_:
            if o["id"] == nid and o["op"] == "modifier" and o.get("base", 0) >= base:
                o["base"] = max(o.get("base", 0), rev)

    def avancer_base(self, nid, base):
        """Base d'un texte en cours d'écriture sur ce PC, avancée par nos propres envois acceptés (pas de faux conflit
        avec soi-même ; un texte de l'autre PC, lui, n'avance rien)."""
        change = True
        while change:
            change = False
            for b, r in self.avances.get(nid, []):
                if b <= base < r:
                    base, change = r, True
        return base

    def _journal_refus(self, refus):
        try:
            with open(self.chemin.with_name("notes_v3_refus.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(refus, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def recu_liste(self, d, maintenant=None):
        """Réponse de GET /v3/notes : copie du relais remplacée (complet) ou complétée (changements).
        Le relais n'efface jamais une note : une note que ce PC connaissait et qu'un état complet n'a plus veut dire
        que le magasin a été remis à zéro. Le carnet est alors mis de côté et ces notes sont recréées (même id)."""
        notes = [n for n in d.get("notes") or [] if isinstance(n, dict) and n.get("id")]
        recul = isinstance(d.get("rev"), int) and self.rev is not None and d["rev"] < self.rev
        if d.get("complet"):
            nouveau = {n["id"]: n for n in notes}
            perdues = [nid for nid in self.serveur if nid not in nouveau]
            if perdues or recul:
                self._reprendre(perdues)
            self.serveur = nouveau
        else:
            if recul:
                self.rev = None          # incohérent : tout relire au prochain tour
                return
            for n in notes:
                self.serveur[n["id"]] = n
        if isinstance(d.get("rev"), int):
            self.rev = d["rev"]
        if isinstance(d.get("projets"), list):
            self.projets_relais = [p for p in d["projets"] if isinstance(p, str)]
        if isinstance(d.get("envoi"), dict):
            self.envoi_relais = d["envoi"]
        self.derniere_synchro = maintenant if maintenant is not None else time.time()

    def _reprendre(self, perdues):
        """Copie du carnet (notes_v3.json.avant_reprise_<date>) puis notes perdues par le relais remises en file."""
        self.mise_de_cote = str(self.chemin.with_name(
            f"{self.chemin.name}.avant_reprise_{self.horloge().strftime('%Y%m%d_%H%M%S')}"))
        try:
            if self.chemin.exists():
                shutil.copy2(self.chemin, self.mise_de_cote)
            else:
                Path(self.mise_de_cote).write_text(json.dumps({"serveur": list(self.serveur.values())},
                                                              ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        vue = self.vue()
        deja = {o["id"] for o in self.attente if o["op"] == "creer"}
        ops = []
        for nid in perdues:
            n = vue.get(nid) or self.serveur.get(nid) or {}
            if nid in deja or not n.get("texte"):
                continue
            ops.append({"op": "creer", "id": nid, "texte": n["texte"], "projet": n.get("projet") or A_RANGER,
                        "fait": bool(n.get("fait")), "supprimee": bool(n.get("supprimee")), "cree": n.get("cree")})
        # devant la file (après ce qui est déjà parti) : les modifications en attente s'appliquent ensuite
        self.attente[self.en_vol:self.en_vol] = ops
        self.avances.clear()
        for o in self.attente:
            if o["op"] == "modifier":
                o["base"] = 0

    def recu_envoi(self, d):
        if isinstance(d.get("note"), dict) and d["note"].get("id"):
            self.serveur[d["note"]["id"]] = d["note"]

    # ---- rangement
    def projets(self, vue=None):
        """[(nom, à faire, total)] : « À ranger » d'abord, puis ceux qui ont des notes, puis ceux du relais."""
        vue = vue if vue is not None else self.vue()
        compte = {}
        for n in vue.values():
            if n.get("supprimee"):
                continue
            c = compte.setdefault(n.get("projet") or A_RANGER, [0, 0])
            c[1] += 1
            if not n.get("fait"):
                c[0] += 1
        noms = [A_RANGER] + sorted((p for p in compte if p != A_RANGER), key=lambda p: libelle_projet(p).lower())
        return [(p, compte.get(p, [0, 0])[0], compte.get(p, [0, 0])[1]) for p in noms]

    def choix_projets(self):
        """Tous les noms proposés dans la liste déroulante (relais + utilisés)."""
        vus = [A_RANGER]
        for p in self.projets_relais + [p for p, _a, _t in self.projets()]:
            if p not in vus:
                vus.append(p)
        return vus


def onglet_de(n):
    """Règle 6 : l'onglet de premier niveau d'une note, calculé (jamais gardé à part)."""
    if n.get("supprimee"):
        return ONGLET_CORBEILLE
    return FINALISES if n.get("fait") else PROJETS


def notes_de(vue, onglet, filtre=TOUTES):
    """Notes de l'onglet (Projets · Finalisés · Corbeille) et du sous-onglet (projet ou Toutes ; la corbeille n'a
    pas de sous-onglet), dans l'ordre fixe : création la plus récente d'abord (règle 4)."""
    choisies = [n for n in vue.values() if onglet_de(n) == onglet
                and (onglet == ONGLET_CORBEILLE or filtre == TOUTES or (n.get("projet") or A_RANGER) == filtre)]
    choisies.sort(key=lambda n: (str(n.get("cree") or ""), n["id"]), reverse=True)
    return choisies


def sous_onglets(vue, onglet, projets_relais=()):
    """[(clé, libellé, compte)] des sous-onglets : Toutes, puis TOUS les projets (ceux du relais et ceux qui ont des
    notes), par ordre alphabétique, jamais « À ranger » (C6 : ces notes sont dans Toutes). compte = notes de
    l'onglet."""
    if onglet == ONGLET_CORBEILLE:
        return []
    compte, noms = {}, set(p for p in projets_relais if isinstance(p, str) and p)
    for n in vue.values():
        p = n.get("projet") or A_RANGER
        noms.add(p)
        if onglet_de(n) == onglet:
            compte[p] = compte.get(p, 0) + 1
    noms.discard(A_RANGER)
    res = [(TOUTES, "Toutes", sum(compte.values()))]
    res += [(p, libelle_projet(p), compte.get(p, 0)) for p in sorted(noms, key=lambda p: libelle_projet(p).lower())]
    return res


def retours_de(n):
    """Retours d'agent valides d'une note (champ « retour » du relais, absent sur un ancien relais) : liste de
    {texte, date, session, fait}, dans l'ordre du relais (le plus ancien d'abord)."""
    r = (n or {}).get("retour")
    if isinstance(r, dict):
        r = [r]
    if not isinstance(r, list):
        return []
    return [x for x in r if isinstance(x, dict) and isinstance(x.get("texte"), str)]


def pas_finie(n):
    """Dernier retour « fait : false » (l'agent a dit qu'il restait à faire) et note toujours à faire."""
    r = retours_de(n)
    return bool(r) and r[-1].get("fait") is False and not (n or {}).get("fait")


def fait_par_txt(n):
    """« faite par Claude (session 5f0c1e2a) 18:22 » depuis fait_par (relais : null | {"qui": "agent" | "appli",
    "session", "date"} ; texte accepté aussi) ; « cochée dans l'appli » si qui = appli ; "" sinon."""
    fp = (n or {}).get("fait_par")
    if not fp or not (n or {}).get("fait"):
        return ""
    if isinstance(fp, dict):
        ses, date = fp.get("session"), fp.get("date")
        if fp.get("qui") == "appli":
            return "cochée dans l'appli" + (f" {heure_txt(date)}" if date else "")
    else:
        ses, date = fp, None
    t = "faite par Claude"
    if isinstance(ses, str) and ses and ses not in ("claude", "agent"):
        t += f" (session {ses[:8]})"
    if date:
        t += f" {heure_txt(date)}"
    return t


def retours_html(retours, maintenant=None):
    """Zone « Retour de l'agent » : le plus récent en haut ; texte de l'agent échappé (jamais interprété)."""
    morceaux = []
    for r in reversed(retours):
        tete = [heure_txt(r.get("date"), maintenant) if r.get("date") else "date inconnue"]
        if r.get("fait") is True:
            tete.append("faite")
        elif r.get("fait") is False:
            tete.append("PAS FINIE")
        if isinstance(r.get("session"), str) and r.get("session"):
            tete.append(f"session {r['session'][:8]}")
        if r.get("fait") is None:
            tete.append("info")
        texte = html.escape(r.get("texte") or "").replace("\n", "<br>") or "<i>(sans texte)</i>"
        morceaux.append(f"<p style='margin:0 0 6px 0'><b>{html.escape(' · '.join(tete))}</b><br>{texte}</p>")
    return "".join(morceaux)


def discussions_de(rep):
    """Réponse de /v3/claude -> [(id, titre, projet, vivante, etat)] : ouvertes d'abord, puis la plus récente."""
    res = []
    for p in (rep or {}).get("projets") or []:
        if not isinstance(p, dict):
            continue
        for d in p.get("discussions") or []:
            # J5 (30/12/2026) : « session » = UUID complet (boîte lue par le hook) ; « id » = 8 caractères (contrat J3)
            if isinstance(d, dict) and (d.get("session") or d.get("id")):
                res.append((d.get("session") or d["id"], str(d.get("titre") or "discussion"), str(p.get("nom") or ""),
                            bool(d.get("vivante")), str(d.get("etat") or ""), str(d.get("derniere_activite") or "")))
    res.sort(key=lambda x: (not x[3], [-ord(c) for c in x[5]]))
    return [x[:5] for x in res]


def chemin_carnet():
    return reglages.dossier() / FICHIER


def brouillon_20():
    try:
        d = json.loads(reglages.chemin().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    v = d.get(CLE_BROUILLON_20) if isinstance(d, dict) else None
    return v if isinstance(v, str) else ""


# ================================================================== composants
def feuille_listes():
    """Listes déroulantes du thème (la feuille commune ne règle pas QComboBox)."""
    def rgba(q):
        return f"rgba({q.red()},{q.green()},{q.blue()},{q.alpha()})"
    r = 0 if theme.est_vif() else 8
    return (f"QComboBox {{ background: {rgba(theme.c('surface'))}; color: {rgba(theme.c('texte'))};"
            f" border: 1px solid {rgba(theme.c('carte_bord'))}; border-radius: {r}px; padding: 0 10px;"
            f" min-height: {theme.m('bouton_h') - 2}px; max-height: {theme.m('bouton_h') - 2}px; }}"
            f"QComboBox:hover, QComboBox:focus {{ border-color: {rgba(theme.c('accent'))}; }}"
            f"QComboBox QAbstractItemView {{ background: {rgba(theme.c('surface'))}; color: {rgba(theme.c('texte'))};"
            f" border: 1px solid {rgba(theme.c('bulle_bord'))}; selection-background-color: {rgba(theme.c('accent'))};"
            f" selection-color: {rgba(theme.c('sur_accent'))}; outline: none; }}")


class CaseFait(QAbstractButton):
    """Rond à cocher « fait » (20 px) : vide = à faire ; plein vert + coche = fait."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Marquer comme fait")
        theme.coller(self, lambda *_a: self.update())

    def sizeHint(self):
        return QSize(22, 22)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(2.5, 2.5, 17, 17)
        vif = theme.est_vif()
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.c("ok"))
            p.drawRoundedRect(r, 0 if vif else 8.5, 0 if vif else 8.5)
            p.setPen(QPen(theme.c("sur_accent") if not vif else theme.c("fond"), 2, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            x, y = r.left(), r.top()
            p.drawPolyline([QPointF(x + 4.5, y + 9), QPointF(x + 7.5, y + 12), QPointF(x + 13, y + 5.5)])
        else:
            p.setPen(QPen(theme.c("accent") if self.underMouse() else theme.c("doux"), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 0 if vif else 8.5, 0 if vif else 8.5)
        p.end()

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()


class BoutonProjet(QAbstractButton):
    """Ligne de la liste des projets : nom à gauche, nombre de notes à faire à droite ; choisi = accent."""

    def __init__(self, cle, parent=None):
        super().__init__(parent)
        self.cle = cle
        self.nom, self.compte = "", ""
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        self.f = theme.police("texte", 13.5, 600)
        self.fc = theme.police("mono", 12, 600)
        self.setFixedHeight(34)
        self.update()

    def definir(self, nom, compte):
        if (nom, compte) != (self.nom, self.compte):
            self.nom, self.compte = nom, compte
            self.update()

    def sizeHint(self):
        return QSize(160, 34)

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, 1.5, -.5, -1.5)
        vif = theme.est_vif()
        if self.isChecked():
            if vif:
                p.fillRect(QRectF(r.left(), r.top() + 6, 2, r.height() - 12), theme.c("accent"))
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.c("onglet_actif_fond"))
                p.drawRoundedRect(r, 10, 10)
        elif self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.alpha(theme.c("accent"), .10))
            p.drawRoundedRect(r, 0 if vif else 10, 0 if vif else 10)
        couleur = theme.c("accent_txt") if self.isChecked() else theme.c("texte")
        fm = QFontMetricsF(self.fc)
        lc = fm.horizontalAdvance(self.compte) if self.compte else 0
        p.setFont(self.f)
        p.setPen(couleur)
        zone = QRectF(r.left() + 12, r.top(), r.width() - 24 - lc - 8, r.height())
        p.drawText(zone, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   QFontMetricsF(self.f).elidedText(self.nom, Qt.TextElideMode.ElideRight, zone.width()))
        if self.compte:
            p.setFont(self.fc)
            p.setPen(theme.c("accent_txt") if self.isChecked() else theme.c("doux"))
            p.drawText(QRectF(r.right() - 12 - lc, r.top(), lc, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.compte)
        p.end()


class LigneNote(QWidget):
    """Case « fait » · première ligne du texte + « Projet · 24/12 18:22 · en attente / envoyée ». Hauteur fixe."""

    def __init__(self, cle, page, parent=None):
        super().__init__(parent)
        self.cle, self.page = cle, page
        self.choisie = False
        self._gris = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(12)
        self.case = CaseFait()
        self.case.clicked.connect(lambda oui: self.page.cocher(self.cle, oui))
        lay.addWidget(self.case, 0, Qt.AlignmentFlag.AlignVCenter)
        tx = QVBoxLayout()
        tx.setSpacing(1)
        self.titre = cartes.TexteLeger("", "texte", "texte_px", 600)
        self.detail = cartes.TexteLeger("", "doux", 12.5, 500)
        tx.addStretch(1)
        tx.addWidget(self.titre)
        tx.addWidget(self.detail)
        tx.addStretch(1)
        lay.addLayout(tx, 1)
        self.setFixedHeight(54)
        theme.coller(self, lambda *_a: self.update())

    def maj(self, n):
        if n is None:
            return
        self.definir_choisie(self.cle == self.page.choisie)   # ligne posée par lot après rafraichir() : juste aussi
        fait = bool(n.get("fait"))
        if self.case.isChecked() != fait:
            self.case.setChecked(fait)
        t = premiere_ligne(n.get("texte"))
        if self.titre.text() != t:
            self.titre.setText(t)
        morceaux = [libelle_projet(n.get("projet")), heure_txt(n.get("cree"))]
        if n.get("_attente"):
            morceaux.append("pas encore synchronisée")
        envois = n.get("envois") or []
        if envois:
            e = envois[-1]
            morceaux.append("lue par Claude" if e.get("etat") == "lue" else "envoyée à Claude")
        finie = pas_finie(n)
        if finie:
            morceaux.append("pas finie")
        if retours_de(n):
            morceaux.append("retour de Claude")
        d = " · ".join(morceaux)
        if self.detail.text() != d:
            self.detail.setText(d)
        rd = "att_txt" if finie else "doux"
        if self.detail.role != rd:
            self.detail.role = rd
            self.detail.update()
        role = "discret" if fait or n.get("supprimee") else "texte"
        if self.titre.role != role:
            self.titre.role = role
            self.titre.update()

    def griser(self, oui):
        self._gris = oui

    def definir_choisie(self, oui):
        if oui != self.choisie:
            self.choisie = oui
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.page.choisir_note(self.cle)
        super().mousePressEvent(e)

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()

    def paintEvent(self, e):
        if not (self.choisie or self.underMouse()):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 3, 0, -3)
        vif = theme.est_vif()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.alpha(theme.c("accent"), .14 if self.choisie else .07))
        p.drawRoundedRect(r, 0 if vif else 10, 0 if vif else 10)
        if self.choisie:
            p.fillRect(QRectF(r.left(), r.top() + 8, 2.5, r.height() - 16), theme.c("accent"))
        p.end()


class _QuandRedimensionne(QObject):
    """Rappel à chaque changement de taille du widget surveillé (libellés recoupés à la nouvelle largeur)."""

    def __init__(self, quand, parent=None):
        super().__init__(parent)
        self.quand = quand

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Resize:
            self.quand()
        return False


class _CtrlEntree(QObject):
    """Ctrl+Entrée dans la zone : ajouter ; Entrée seule : nouvelle ligne (comme la 2.0)."""

    def __init__(self, quand, parent=None):
        super().__init__(parent)
        self.quand = quand

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.quand()
            return True
        return False


def liste_deroulante(editable=False):
    c = QComboBox()
    c.setEditable(editable)
    c.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(10)
    c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return c


# ================================================================== page
class PageBlocNotes(QWidget):
    def __init__(self, etat=None, conf=None, acces=None, carnet=None, horloge=time.monotonic, parent=None):
        super().__init__(parent)
        self.etat = etat
        self.acces = acces if acces is not None else Acces(conf_de(conf if conf is not None else {}), self)
        self.horloge = horloge
        self.carnet = carnet if carnet is not None else Carnet(chemin_carnet())
        if self.carnet.prendre_brouillon_20(brouillon_20()):
            self._ecrire()
        self.onglet = PROJETS            # Projets · Finalisés · Corbeille (règle 6)
        self.filtre = TOUTES             # sous-onglet : projet ou Toutes
        self.choisie = None              # id de la note ouverte à droite
        self.erreur = None               # dernier message d'échec (lecture ou envoi)
        self.discussions = []
        self.t_discussions = -1e9
        self.t_lecture = -1e9
        self._texte_ouvert = None        # texte de la note ouverte tel qu'affiché (pour savoir si Louis l'a changé)
        self._rev_ouvert = 0             # révision de ce texte sur le relais (base d'une modification)
        self.message_envoi = ("", "doux")
        self._retour_html = None         # dernier contenu posé dans la zone « Retour de l'agent »

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        self.statut = TexteStatut("Lecture du bloc-notes…", droite=False)
        o.addWidget(self.statut, 1)
        lay.addWidget(self.outils)
        # ---- onglets de premier niveau, dans l'en-tête (règle 8) : Projets · Finalisés, puis Corbeille à part
        self.droite = QWidget()
        self.droite.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ld = QHBoxLayout(self.droite)
        ld.setContentsMargins(0, 0, theme.m("page_cote"), 0)
        ld.setSpacing(6)
        ld.addStretch(1)                       # onglets serrés à droite (la pile d'en-têtes est plus large)
        self.onglets = SousOnglets(ONGLETS, courant=PROJETS)
        self.onglets.change.connect(self.choisir_onglet)
        ld.addWidget(self.onglets)
        ld.addSpacing(22)
        self.b_onglet_corbeille = cartes.Bouton("Corbeille")
        self.b_onglet_corbeille.setProperty("serre", True)
        self.b_onglet_corbeille._theme()
        self.b_onglet_corbeille.setCheckable(True)
        self.b_onglet_corbeille.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.b_onglet_corbeille.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.b_onglet_corbeille.setToolTip("Notes mises à la corbeille, de tous les projets (restaurables)")
        self.b_onglet_corbeille.clicked.connect(lambda _=False: self.choisir_onglet(ONGLET_CORBEILLE))
        ld.addWidget(self.b_onglet_corbeille)

        g = cartes.Grille()
        lay.addWidget(g, 1)
        # ---- colonne 1 : sous-onglets par projet (Corbeille : une explication à la place)
        self.c_projets = cartes.Carte("Projets")
        # D7 (J6) : pas de QButtonGroup exclusif (Tab n'entrait que sur le bouton coché) ; un seul projet coché,
        # tenu ici par le code (_remplir_projets), Tab passe par chaque projet, Espace le choisit.
        self.boutons = {}
        self.boite_projets = QVBoxLayout()
        self.boite_projets.setSpacing(2)
        self.boite_projets.setContentsMargins(0, 0, 4, 0)
        w = QWidget()
        w.setLayout(self.boite_projets)
        zone = QScrollArea()
        zone.setWidgetResizable(True)
        zone.setFrameShape(QScrollArea.Shape.NoFrame)
        zone.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        zone.setWidget(w)
        self.zone_projets = zone
        self.c_projets.corps.addWidget(zone, 1)
        self.t_corbeille = cartes.Texte("Corbeille générale : les notes mises de côté, de tous les projets. Rien "
                                        "n'y est effacé ; « Restaurer » remet une note à sa place.", "doux", 13, 500)
        self.t_corbeille.setWordWrap(True)
        self.t_corbeille.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.c_projets.corps.addWidget(self.t_corbeille, 1)
        self.t_corbeille.hide()
        self.c_projets.setMinimumWidth(200)
        # ---- colonne 2 : nouvelle note + liste
        self.c_nouvelle = cartes.Carte("Nouvelle note", "Ctrl+Entrée")
        self.zone = QPlainTextEdit()
        self.zone.setPlaceholderText("Une idée de prompt, une chose à faire… (gardée sur ce PC même hors ligne)")
        self.zone.setTabChangesFocus(True)
        self.zone.setFixedHeight(76)
        self._filtre_ctrl = _CtrlEntree(self.ajouter, self)
        self.zone.installEventFilter(self._filtre_ctrl)
        self.c_nouvelle.corps.addWidget(self.zone)
        bas = QHBoxLayout()
        bas.setSpacing(10)
        self.projet_nouvelle = liste_deroulante(editable=True)
        self.projet_nouvelle.setToolTip("Projet de la nouvelle note (tape un nom pour en créer un)")
        bas.addWidget(self.projet_nouvelle, 1)
        self.compteur = cartes.Texte(f"0 / {TEXTE_MAX}", "discret", 12, 500, "mono")
        bas.addWidget(self.compteur)
        self.b_ajouter = cartes.Bouton("Ajouter", "primaire")
        self.b_ajouter.clicked.connect(self.ajouter)
        bas.addWidget(self.b_ajouter)
        self.c_nouvelle.corps.addLayout(bas)

        self.c_liste = cartes.Carte("Notes", "toutes")
        # C4 (J22) : UNE liste par onglet de premier niveau (Projets · Finalisés · Corbeille), montrée seule : changer
        # d'onglet ne détruit ni ne refait aucune ligne (avant : une seule liste, 80 lignes détruites et 40 refaites à
        # chaque changement d'onglet, gel > 100 ms avec 160 notes). self.liste = celle de l'onglet choisi.
        self.listes = {}
        for o in (PROJETS, FINALISES, ONGLET_CORBEILLE):
            lst = ListeStable(lambda k: LigneNote(k, self), 1, "Aucune note ici. Écris-en une au-dessus.")
            lst.setVisible(o == self.onglet)
            self.listes[o] = lst
            self.c_liste.corps.addWidget(lst, 1)
        # ---- colonne 3 : la note ouverte
        self.c_note = cartes.Carte("Note")
        vide = QWidget()
        lv = QVBoxLayout(vide)
        lv.setContentsMargins(0, 0, 0, 0)
        self.t_vide = cartes.Texte("Choisis une note dans la liste pour la lire, la ranger, la cocher ou l'envoyer à "
                                   "une discussion Claude.", "doux", 13, 500)
        self.t_vide.setWordWrap(True)
        lv.addWidget(self.t_vide)
        lv.addStretch(1)
        self.vide_note, self.panneau = vide, self._panneau_note()    # l'un OU l'autre (une seule pile : la fenêtre)
        self.c_note.corps.addWidget(vide, 1)
        self.c_note.corps.addWidget(self.panneau, 1)
        self.panneau.hide()

        g.ajouter(self.c_projets, 0, 0, 2, 1)
        g.ajouter(self.c_nouvelle, 0, 1)
        g.ajouter(self.c_liste, 1, 1)
        g.ajouter(self.c_note, 0, 2, 2, 1)
        g.grille.setColumnStretch(0, 0)
        g.grille.setColumnStretch(1, 5)
        g.grille.setColumnStretch(2, 4)
        g.grille.setRowStretch(1, 1)

        # ---- minuteurs (aucun au repos page cachée, sauf relance d'une file d'attente : règle 5)
        self._t_lecture = QTimer(self)
        self._t_lecture.setInterval(int(PERIODE_S * 1000))
        self._t_lecture.timeout.connect(self.tic)
        self._t_envoi = QTimer(self)
        self._t_envoi.setSingleShot(True)
        self._t_envoi.setInterval(DELAI_ENVOI_MS)
        self._t_envoi.timeout.connect(self.vider_file)
        self._t_relance = QTimer(self)
        self._t_relance.setSingleShot(True)
        self._t_relance.setInterval(int(RELANCE_S * 1000))
        self._t_relance.timeout.connect(self.vider_file)
        self._t_texte = QTimer(self)
        self._t_texte.setSingleShot(True)
        self._t_texte.setInterval(DELAI_TEXTE_MS)
        self._t_texte.timeout.connect(self.garder_saisies)

        self.zone.setPlainText(self.carnet.brouillon)
        self.zone.textChanged.connect(self._zone_change)
        self.editeur.textChanged.connect(self._editeur_change)
        self._maj_ajouter()
        if etat is not None:
            etat.connexion_change.connect(self._sur_connexion)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.garder_saisies)
        theme.coller(self, self._theme)
        self._theme()
        self.rafraichir()
        self.projet_nouvelle.setCurrentText(libelle_projet(A_RANGER))
        if self.carnet.attente:
            self._t_envoi.start()

    def _panneau_note(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(theme.m("carte_gap"))
        self.editeur = QPlainTextEdit()
        self.editeur.setTabChangesFocus(True)
        self.editeur.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v.addWidget(self.editeur, 1)
        # règle 7 : retour de l'agent collé sous la note, zone de hauteur fixe (posée par _theme), lecture seule
        lr = QHBoxLayout()
        lr.setSpacing(10)
        self.t_retour_titre = cartes.TexteLeger("Retour de l'agent", "titre_carte", 12.5, 600)
        lr.addWidget(self.t_retour_titre, 1)
        self.t_retour_etat = TexteStatut("", "doux", 12.5, 600, droite=True)
        self.t_retour_etat.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        lr.addWidget(self.t_retour_etat)
        v.addLayout(lr)
        self.retour = QTextEdit()
        self.retour.setReadOnly(True)
        self.retour.setAcceptRichText(False)
        self.retour.setTabChangesFocus(True)
        self.retour.setPlaceholderText("Aucun retour d'agent pour cette note. Un agent qui l'exécute peut la "
                                       "cocher faite et laisser ici une info.")
        self.retour.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        v.addWidget(self.retour)
        l0 = QHBoxLayout()                       # ligne d'info : hauteur fixe (TexteLeger), compteur à droite
        l0.setSpacing(10)
        self.info_note = cartes.TexteLeger("", "doux", 12.5, 500)
        l0.addWidget(self.info_note, 1)
        self.compteur_note = cartes.TexteLeger("", "discret", 12, 500, "mono")
        self.compteur_note.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        l0.addWidget(self.compteur_note)
        v.addLayout(l0)
        l1 = QHBoxLayout()
        l1.setSpacing(10)
        self.projet_note = liste_deroulante(editable=True)
        self.projet_note.setToolTip("Ranger la note dans un autre projet")
        self.projet_note.activated.connect(lambda _i: self._projet_note_choisi())
        self.projet_note.lineEdit().editingFinished.connect(self._projet_note_choisi)
        l1.addWidget(self.projet_note, 1)
        self.b_fait = BoutonFixe("Marquer fait", ("Marquer fait", "Fait ✓"))   # largeur du plus long : rien ne bouge
        self.b_fait.setCheckable(True)
        self.b_fait.clicked.connect(lambda oui: self.cocher(self.choisie, oui))
        l1.addWidget(self.b_fait)
        v.addLayout(l1)
        v.addSpacing(4)
        v.addWidget(cartes.Texte("Envoyer à une discussion Claude", "titre_carte", 13, 600))
        l2 = QHBoxLayout()
        l2.setSpacing(10)
        self.disc = liste_deroulante()
        self.disc.setToolTip("Discussions Claude (ouvertes d'abord, puis la plus récente)")
        l2.addWidget(self.disc, 1)
        self.b_envoyer = BoutonFixe("Envoyer", ("Envoyer", "Envoyée ✓"), "primaire")
        self.disc.currentIndexChanged.connect(lambda _i: self.rafraichir())
        self._filtre_disc = _QuandRedimensionne(self._raccourcir_discussions, self)
        self.disc.installEventFilter(self._filtre_disc)
        self.b_envoyer.clicked.connect(self.envoyer)
        l2.addWidget(self.b_envoyer)
        v.addLayout(l2)
        self.t_envoi = cartes.Texte("", "doux", 12.5, 500)
        self.t_envoi.setWordWrap(True)
        self.t_envoi.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        v.addWidget(self.t_envoi)                # hauteur fixe de 2 lignes (posée par _theme)
        l3 = QHBoxLayout()
        l3.setSpacing(10)
        self.b_copier = BoutonFixe("Copier", ("Copier", "Copié"))
        self.b_copier.setToolTip("Copier le texte de la note")
        self.b_copier.clicked.connect(self.copier)
        l3.addWidget(self.b_copier)
        l3.addStretch(1)
        self.b_corbeille = BoutonFixe("Corbeille", ("Corbeille", "Restaurer"), "danger")
        self.b_corbeille.setToolTip("Mettre la note à la corbeille (restaurable, jamais effacée)")
        self.b_corbeille.clicked.connect(self.basculer_corbeille)
        l3.addWidget(self.b_corbeille)
        v.addLayout(l3)
        return w

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))
        f = feuille_listes()
        for c in (self.projet_nouvelle, self.projet_note, self.disc):
            c.setStyleSheet(f)
            c.setFont(theme.police("texte", 13, 500))
        for z in (self.zone, self.editeur):
            z.setFont(theme.police("texte", 14 if not theme.est_vif() else 13.5, 500))
        self.retour.setFont(theme.police("texte", 12.5, 500))
        self.retour.setFixedHeight(RETOUR_LIGNES * QFontMetrics(self.retour.font()).lineSpacing() + 18)
        self.t_retour_etat.setFixedWidth(QFontMetrics(theme.police("texte", 12.5, 600)).horizontalAdvance(
            "88 retours") + 6)
        fm = QFontMetrics(theme.police("texte", 12.5, 500))
        self.t_envoi.setFixedHeight(3 * fm.lineSpacing() + 2)       # 3 lignes réservées (règle 4)
        self.compteur_note.setFixedWidth(fm.horizontalAdvance("8 888 / 8 000") + 4)
        # colonne de la note assez large pour ses boutons de largeur fixe (rien ne déborde, même à 960 px)
        # (largeur minimale calculée par Qt sur le panneau entier : listes, boutons fixes, marges ; aucune somme à
        # la main qui oublierait un élément)
        for c in (self.projet_note, self.disc):
            c.setMinimumWidth(LISTE_MIN)
        self.panneau.layout().activate()
        m = self.c_note.corps.contentsMargins()
        self.c_note.setMinimumWidth(self.panneau.layout().minimumSize().width() + m.left() + m.right())
        self._raccourcir_discussions()

    # ------------------------------------------------------------------ visibilité et réseau (règles 3 et 5)
    def showEvent(self, e):
        super().showEvent(e)
        if not self._t_lecture.isActive():
            self._t_lecture.start()
        self.tic()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t_lecture.stop()
        self.garder_saisies()

    def tic(self):
        if not self.isVisible() or fenetre_reduite(self):
            return
        if self.carnet.attente:
            self.vider_file()
        self.lire()
        if self.horloge() - self.t_discussions >= DISCUSSIONS_S:
            self.lire_discussions()

    def lire(self):
        chemin = "/v3/notes" if self.carnet.rev is None else f"/v3/notes?depuis={self.carnet.rev}"
        if self.acces.lire(chemin, lambda c, d, e: self._liste_recue(*en_dict(c, d, e)), cle="notes_liste") is not None:
            self.t_lecture = self.horloge()

    def _liste_recue(self, code, d):
        if code == 200 and isinstance(d.get("notes"), list):
            self.erreur = None
            self.carnet.recu_liste(d)
            self._ecrire()
        else:
            self.erreur = d.get("erreur") or f"Bloc-notes injoignable ({code})."
        self.rafraichir()

    def lire_discussions(self):
        if self.acces.lire("/v3/claude", lambda c, d, e: self._discussions_recues(*en_dict(c, d, e)),
                           cle="notes_claude") is not None:
            self.t_discussions = self.horloge()

    def _discussions_recues(self, code, d):
        if code == 200:
            self.discussions = discussions_de(d)
            self._remplir_discussions()

    def _sur_connexion(self):
        if self.etat is not None and self.etat.connexion == "en_ligne" and self.carnet.attente:
            self.vider_file()

    def vider_file(self):
        """Envoie la file d'attente (geste de Louis : même page cachée). Une seule demande en vol."""
        self._t_relance.stop()
        if self.acces.en_vol("notes_ops"):
            return
        ops = self.carnet.lot()
        if not ops:
            return
        if self.acces.envoyer("/v3/notes", {"ops": ops}, lambda c, d, e: self._lot_recu(*en_dict(c, d, e)),
                              cle="notes_ops") is None:
            self.carnet.en_vol = 0

    def _lot_recu(self, code, d):
        msg = self.carnet.recu_lot(code, d)
        if self.choisie is not None:     # nos propres textes acceptés avancent la base de la note ouverte
            self._rev_ouvert = self.carnet.avancer_base(self.choisie, self._rev_ouvert)
        self._ecrire()
        if code == 200 and msg is None:
            self.erreur = None
            if self.carnet.attente:
                self._t_envoi.start()        # le reste de la file (plus de 50 opérations, ou conflit)
        else:
            self.erreur = msg or d.get("erreur") or "Envoi impossible."
            self._t_relance.start()
        self.rafraichir()

    def _ecrire(self):
        try:
            self.carnet.ecrire()
        except OSError as ex:
            self.erreur = f"Écriture du bloc-notes impossible sur ce PC ({type(ex).__name__})."

    # ------------------------------------------------------------------ saisie
    def _zone_change(self):
        self._maj_ajouter()
        self._t_texte.start()

    def _maj_ajouter(self):
        """Compteur et bouton « Ajouter » (inactif et neutre tant que la zone est vide), aussi à l'ouverture."""
        n = len(self.zone.toPlainText())
        self.compteur.setText(f"{n} / {TEXTE_MAX}")
        self.compteur.definir_role("danger_txt" if n > TEXTE_MAX else "discret")
        poser_actif(self.b_ajouter, bool(self.zone.toPlainText().strip()) and n <= TEXTE_MAX, "primaire")

    def _editeur_change(self):
        self._maj_compteur_note()
        if self.choisie is not None and self.editeur.toPlainText() != self._texte_ouvert:
            self._t_texte.start()

    def _maj_compteur_note(self):
        n = len(nettoyer(self.editeur.toPlainText()))
        t = f"{theme.nombre(n)} / {theme.nombre(TEXTE_MAX)}"
        if self.compteur_note.text() != t:
            self.compteur_note.setText(t)
        role = "danger_txt" if n > TEXTE_MAX else "discret"
        if self.compteur_note.role != role:
            self.compteur_note.role = role
            self.compteur_note.update()

    def garder_saisies(self):
        """Brouillon et texte de la note ouverte écrits sur le disque (et le texte mis en file)."""
        self._t_texte.stop()
        change = False
        if self.carnet.brouillon != self.zone.toPlainText():
            self.carnet.brouillon = self.zone.toPlainText()
            change = True
        if self.choisie is not None:
            nid, t = self.choisie, self.editeur.toPlainText()
            brouillons = self.carnet.brouillons_notes
            if t != self._texte_ouvert:
                if len(nettoyer(t)) > TEXTE_MAX:
                    # règle 1 : trop long pour partir, mais gardé sur le disque (brouillon de la note) et signalé
                    if brouillons.get(nid) != t:
                        brouillons[nid] = t
                        change = True
                elif t.strip():
                    try:
                        self.carnet.modifier(nid, base=self.carnet.avancer_base(nid, self._rev_ouvert), texte=t)
                        self._texte_ouvert = t
                        brouillons.pop(nid, None)
                        change = True
                        self._t_envoi.start()
                    except (KeyError, ValueError):
                        pass
            elif nid in brouillons:
                del brouillons[nid]
                change = True
        if change:
            self._ecrire()
            self.rafraichir()

    def ajouter(self):
        t = self.zone.toPlainText()
        try:
            choix = self.projet_nouvelle.currentText().strip()
            nid = self.carnet.creer(t, self._nom_projet(choix) if choix else self._projet_par_defaut())
        except ValueError as ex:
            self.message_envoi = (str(ex), "danger_txt")
            self.rafraichir()
            return None
        self.zone.blockSignals(True)
        self.zone.clear()
        self.zone.blockSignals(False)
        self.carnet.brouillon = ""
        self._zone_change()
        self._t_texte.stop()
        self._ecrire()
        self._t_envoi.start()
        if self.onglet != PROJETS:       # la nouvelle note est « à faire » : elle se voit dans Projets
            self.choisir_onglet(PROJETS)
        self.choisir_note(nid)
        return nid

    def cocher(self, nid, oui):
        if nid is None:
            return
        try:
            self.carnet.modifier(nid, fait=bool(oui))
        except KeyError:
            return
        self._ecrire()
        self._t_envoi.start()
        self.rafraichir()

    def _projet_note_choisi(self):
        if self.choisie is None:
            return
        p = self.projet_note.currentText().strip() or A_RANGER
        p = self._nom_projet(p)
        v = self.carnet.vue().get(self.choisie) or {}
        if p != (v.get("projet") or A_RANGER):
            self.carnet.modifier(self.choisie, projet=p)
            self._ecrire()
            self._t_envoi.start()
            self.rafraichir()

    def basculer_corbeille(self):
        if self.choisie is None:
            return
        v = self.carnet.vue().get(self.choisie) or {}
        self.carnet.modifier(self.choisie, supprimee=not v.get("supprimee"))
        self._ecrire()
        self._t_envoi.start()
        self.rafraichir()

    def copier(self):
        if self.choisie is not None:
            QGuiApplication.clipboard().setText(self.editeur.toPlainText())
            self.message_envoi = ("Texte copié.", "ok_txt")
            self.rafraichir()

    def _nom_projet(self, texte):
        """Libellé affiché (« Site familial ») -> nom rangé (« site_familial ») ; nom nouveau gardé tel quel."""
        for p in self.carnet.choix_projets():
            if texte in (p, libelle_projet(p)):
                return p
        return texte[:40]

    def _projet_par_defaut(self):
        return self.filtre if self.onglet != ONGLET_CORBEILLE and self.filtre not in (TOUTES, CORBEILLE) else A_RANGER

    # ------------------------------------------------------------------ envoi à une discussion
    def envoyer(self):
        if self.choisie is None:
            return
        self.garder_saisies()
        if not self.carnet.sur_relais(self.choisie) or self.carnet.en_attente(self.choisie):
            self.message_envoi = ("La note n'est pas encore sur le serveur : envoi possible dès la synchronisation.",
                                  "att_txt")
            self.vider_file()
            self.rafraichir()
            return
        i = self.disc.currentIndex()
        session = self.disc.itemData(i) if i >= 0 else None
        if not session:
            self.message_envoi = ("Choisis une discussion.", "att_txt")
            self.rafraichir()
            return
        nid = self.choisie
        geste = id_envoi(nid, session, (self.carnet.serveur.get(nid) or {}).get("texte", ""))
        if self._deja_envoyee(nid, geste):
            return                       # même note, même texte, même discussion : déjà fait (double-clic)
        # identifiant du geste : un 2e envoi identique (double-clic, réponse perdue) est reconnu par le relais
        if self.acces.envoyer(f"/v3/notes/{nid}/envoyer", {"session": session, "envoi": geste,
                                                           "titre": self.disc.currentText()},
                              lambda c, d, e: self._envoi_recu(nid, *en_dict(c, d, e)), cle="notes_envoi") is None:
            self.message_envoi = ("Un envoi est déjà en cours.", "att_txt")
        else:
            self.message_envoi = ("Envoi…", "doux")
        self.rafraichir()                # bouton désactivé tant que l'envoi est en vol

    def _raccourcir_discussions(self):
        """Chaque libellé coupé par « … » à la largeur RÉELLEMENT affichée (texte complet en infobulle) : aucun texte
        coupé net."""
        fm = QFontMetrics(self.disc.font())
        largeur = max(40, self.disc.width() - 46)          # flèche + marges intérieures
        for i in range(self.disc.count()):
            complet = self.disc.itemData(i, Qt.ItemDataRole.ToolTipRole) or self.disc.itemText(i)
            court = fm.elidedText(complet, Qt.TextElideMode.ElideRight, largeur)
            if self.disc.itemText(i) != court:
                self.disc.setItemText(i, court)

    def _deja_envoyee(self, nid, geste):
        return any(e.get("id") == geste for e in (self.carnet.serveur.get(nid) or {}).get("envois") or [])

    def _geste_courant(self):
        if self.choisie is None or self.disc.currentIndex() < 0:
            return None
        return id_envoi(self.choisie, self.disc.currentData(),
                        (self.carnet.serveur.get(self.choisie) or {}).get("texte", ""))

    def _envoi_recu(self, nid, code, d):
        if code == 200 and d.get("ok"):
            self.carnet.recu_envoi(d)
            self._ecrire()
            e = d.get("envoi") or {}
            self.message_envoi = (("Déjà envoyée : " if d.get("deja") else "Envoyée : ") + texte_envoi(e), "ok_txt")
        else:
            self.message_envoi = (d.get("erreur") or f"Envoi impossible ({code}).", "danger_txt")
        self.rafraichir()

    def _remplir_discussions(self, garder=True):
        garde = self.disc.currentData() if garder else None
        v = self.carnet.vue().get(self.choisie) or {}
        projet = v.get("projet")
        self.disc.blockSignals(True)
        self.disc.clear()
        for sid, titre, p, vivante, etat in self.discussions:
            complet = f"{titre} · {libelle_projet(p)} · {ETATS_DISC.get(etat, etat) if vivante else 'fermée'}"
            self.disc.addItem(complet, sid)
            self.disc.setItemData(self.disc.count() - 1, complet, Qt.ItemDataRole.ToolTipRole)
        if self.carnet.envoi_relais.get("fichier", True):
            complet = "Fichier lu par la prochaine discussion (comme la 2.0)"
            self.disc.addItem(complet, FICHIER_GENERAL)
            self.disc.setItemData(self.disc.count() - 1, complet, Qt.ItemDataRole.ToolTipRole)
        i = self.disc.findData(garde) if garde else -1
        if i < 0:
            for k, (sid, _t, p, vivante, _e) in enumerate(self.discussions):
                if vivante and p == projet:
                    i = k
                    break
        self.disc.setCurrentIndex(max(0, i))
        self.disc.blockSignals(False)
        self._raccourcir_discussions()

    # ------------------------------------------------------------------ navigation
    def choisir_onglet(self, onglet):
        """Projets · Finalisés · Corbeille (règle 8). Le sous-onglet choisi est gardé s'il existe dans le nouvel
        onglet (sinon retour à Toutes)."""
        if onglet not in TITRES_ONGLET:
            return
        change = onglet != self.onglet
        self.onglet = onglet
        if self.onglets.courant != onglet:
            self.onglets.choisir(onglet)             # Corbeille : aucun des deux boutons n'est coché
        if self.b_onglet_corbeille.isChecked() != (onglet == ONGLET_CORBEILLE):
            self.b_onglet_corbeille.setChecked(onglet == ONGLET_CORBEILLE)   # 2e clic : reste choisi
        if not change:
            return
        self.rafraichir()
        self.projet_nouvelle.setCurrentText(libelle_projet(self._projet_par_defaut()))

    def choisir_projet(self, cle):
        """Sous-onglet (projet ou TOUTES) ; CORBEILLE = l'onglet Corbeille (ancienne clé, gardée pour la navigation)."""
        if cle == CORBEILLE:
            self.choisir_onglet(ONGLET_CORBEILLE)
            return
        if self.onglet == ONGLET_CORBEILLE:
            self.choisir_onglet(PROJETS)
        self.filtre = cle
        self.rafraichir()
        self.projet_nouvelle.setCurrentText(libelle_projet(self._projet_par_defaut()))

    def choisir_note(self, nid):
        if nid == self.choisie:
            return
        self.garder_saisies()
        self.choisie = nid
        self.message_envoi = ("", "doux")
        self._ouvrir_note(force=True)
        self._remplir_discussions(garder=False)      # discussion ouverte du projet de la note
        self.rafraichir()

    def filtrer(self, filtre):
        """{"onglet": projets|finalises|corbeille} | {"projet": nom} | {"note": id} (navigation depuis un autre
        onglet)."""
        f = filtre or {}
        if f.get("onglet"):
            self.choisir_onglet(f["onglet"])
        if f.get("projet"):
            self.choisir_projet(f["projet"])
        if f.get("note"):
            self.choisir_note(f["note"])

    # ------------------------------------------------------------------ affichage
    def _ouvrir_note(self, force=False):
        v = self.carnet.vue().get(self.choisie) if self.choisie else None
        if v is None:
            self._montrer_panneau(False)
            return
        self._montrer_panneau(True)
        modifie = self.editeur.toPlainText() != self._texte_ouvert
        if force or (not modifie and not self.editeur.hasFocus() and self.editeur.toPlainText() != v.get("texte")):
            self.editeur.blockSignals(True)
            # un texte trop long gardé sur ce PC (brouillon de la note) passe avant celui du relais (règle 1)
            self.editeur.setPlainText(self.carnet.brouillons_notes.get(self.choisie) or v.get("texte") or "")
            self.editeur.blockSignals(False)
            self._maj_compteur_note()
            self._texte_ouvert = v.get("texte") or ""
            self._rev_ouvert = (self.carnet.serveur.get(self.choisie) or {}).get("rev", 0)
        elif not modifie and self._texte_ouvert == (self.carnet.serveur.get(self.choisie) or {}).get("texte"):
            # le texte affiché est celui du relais à cette révision : c'est elle qui sert de base (règle 1)
            self._rev_ouvert = self.carnet.serveur[self.choisie].get("rev", 0)

    def _montrer_panneau(self, oui):
        if self.panneau.isHidden() == oui:
            self.vide_note.setVisible(not oui)
            self.panneau.setVisible(oui)

    def _remplir_projets(self, vue):
        voulus = sous_onglets(vue, self.onglet, self.carnet.projets_relais)
        corbeille = self.onglet == ONGLET_CORBEILLE
        if self.zone_projets.isHidden() != corbeille:
            self.zone_projets.setVisible(not corbeille)
            self.t_corbeille.setVisible(corbeille)
        titre = TITRES_ONGLET[self.onglet]
        if self.c_projets.titre != titre:
            self.c_projets.definir_titre(titre)
        if corbeille:
            return
        if [k for k, _n, _c in voulus] != list(self.boutons):
            while self.boite_projets.count():
                it = self.boite_projets.takeAt(0)
                if it.widget():
                    it.widget().hide()               # caché tout de suite (deleteLater attend la boucle)
                    it.widget().deleteLater()
            self.boutons = {}
            for k, _nom, _c in voulus:
                b = BoutonProjet(k)
                b.clicked.connect(lambda _=False, c=k: self.choisir_projet(c))
                b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                self.boutons[k] = b
                self.boite_projets.addWidget(b)
            self.boite_projets.addStretch(1)
        for k, nom, compte in voulus:
            self.boutons[k].definir(nom, str(compte) if compte else "")
        if self.filtre not in self.boutons:
            self.filtre = TOUTES
        for k, b in self.boutons.items():
            if b.isChecked() != (k == self.filtre):
                b.setChecked(k == self.filtre)

    def _remplir_choix(self, combo, courant):
        noms = [libelle_projet(p) for p in self.carnet.choix_projets()]
        if [combo.itemText(i) for i in range(combo.count())] != noms:
            combo.blockSignals(True)
            garde = combo.currentText()
            combo.clear()
            combo.addItems(noms)
            combo.setCurrentText(garde)
            combo.blockSignals(False)
        if courant is not None and not combo.hasFocus() and combo.currentText() != courant:
            combo.blockSignals(True)
            combo.setCurrentText(courant)
            combo.blockSignals(False)

    @property
    def liste(self):
        """Liste de l'onglet choisi (C4 : une par onglet)."""
        return self.listes[self.onglet]

    def _montrer_liste(self):
        for o, lst in self.listes.items():
            if lst.isHidden() == (o == self.onglet):
                lst.setVisible(o == self.onglet)

    def rafraichir(self):
        vue = self.carnet.vue()
        self._montrer_liste()
        self._remplir_projets(vue)
        self._remplir_choix(self.projet_nouvelle, None)
        notes = notes_de(vue, self.onglet, self.filtre)
        self.liste.definir([(n["id"], n) for n in notes])
        for k, w in self.liste.lignes.items():
            w.definir_choisie(k == self.choisie)
        if self.onglet == ONGLET_CORBEILLE:
            etiquette = f"corbeille · {pluriel(len(notes), 'note')}"
            vide = "La corbeille est vide."
        else:
            nom = "toutes" if self.filtre == TOUTES else libelle_projet(self.filtre)
            if self.onglet == FINALISES:
                etiquette = f"{nom} · {pluriel(len(notes), 'faite')}"
                vide = "Aucune note faite ici pour l'instant."
            else:
                etiquette = f"{nom} · {pluriel(len(notes), 'à faire', 'à faire')}"
                vide = "Aucune note à faire ici. Écris-en une au-dessus."
        self.c_liste.definir_etiquette(etiquette)
        self.liste.definir_vide(vide)
        self._montrer_note(vue)
        self._montrer_statut(vue)

    def _montrer_note(self, vue):
        v = vue.get(self.choisie) if self.choisie else None
        if v is None:
            self._montrer_panneau(False)
            self.c_note.definir_etiquette(None)
            return
        self._ouvrir_note()
        self.c_note.definir_etiquette(libelle_projet(v.get("projet")))
        self._remplir_choix(self.projet_note, libelle_projet(v.get("projet")))
        fait = bool(v.get("fait"))
        self.b_fait.setChecked(fait)
        self.b_fait.definir_texte("Fait ✓" if fait else "Marquer fait")
        morceaux = [f"créée {heure_txt(v.get('cree'))}"]
        if v.get("appareil"):
            morceaux.append(f"sur {v['appareil']}")
        if fait_par_txt(v):
            morceaux.append(fait_par_txt(v))
        if v.get("origine") == "v2":
            morceaux.append("reprise de la 2.0")
        if v.get("_attente"):
            morceaux.append("pas encore synchronisée")
        info, role_info = " · ".join(morceaux), "doux"
        if len(nettoyer(self.editeur.toPlainText())) > TEXTE_MAX:
            info = f"Trop long ({theme.nombre(TEXTE_MAX)} caractères au plus) : gardé sur ce PC, raccourcis pour " \
                   "l'enregistrer"
            role_info = "danger_txt"
        if self.info_note.text() != info:
            self.info_note.setText(info)
        if self.info_note.role != role_info:
            self.info_note.role = role_info
            self.info_note.update()
        self._montrer_retour(v)
        self.b_corbeille.definir_texte("Restaurer" if v.get("supprimee") else "Corbeille")
        sur_relais = self.carnet.sur_relais(self.choisie) and not self.carnet.en_attente(self.choisie)
        deja = sur_relais and self._deja_envoyee(self.choisie, self._geste_courant())
        self.b_envoyer.definir_texte("Envoyée ✓" if deja else "Envoyer")
        self.b_envoyer.setEnabled(sur_relais and not deja and not v.get("supprimee") and self.disc.count() > 0
                                  and not self.acces.en_vol("notes_envoi"))
        lignes = [texte_envoi(e) for e in (v.get("envois") or [])[-1:]]
        t, role = self.message_envoi
        if not t:
            if not sur_relais:
                t, role = "Envoi possible dès que la note est sur le serveur.", "doux"
            elif lignes:
                t, role = "Dernier envoi : " + lignes[0], "doux"
            elif not self.discussions:
                t, role = "Lecture des discussions…", "doux"
        if self.t_envoi.text() != t:
            self.t_envoi.setText(t)
        if self.t_envoi.role != role:
            self.t_envoi.definir_role(role)

    def _montrer_retour(self, v):
        """Règle 7 : retours de l'agent sous la note ; réécrit seulement s'il a changé (position de lecture gardée)."""
        r = retours_de(v)
        h = retours_html(r)
        if self._retour_html != h:
            self._retour_html = h
            if h:
                self.retour.setHtml(h)
            else:
                self.retour.clear()
        if pas_finie(v):
            t, role = "pas finie", "att_txt"
        elif r:
            t, role = pluriel(len(r), "retour"), "doux"
        else:
            t, role = "", "doux"
        if self.t_retour_etat.text() != t:
            self.t_retour_etat.setText(t)
        if self.t_retour_etat.role != role:
            self.t_retour_etat.role = role
            self.t_retour_etat.update()

    def _montrer_statut(self, vue):
        n = sum(1 for x in vue.values() if not x.get("supprimee"))
        attente = len(self.carnet.attente)
        morceaux = [pluriel(n, "note"), pluriel(sum(1 for p in self.carnet.projets(vue) if p[2]), "projet")]
        role = "doux"
        if attente:
            if self.erreur:
                morceaux.append(f"{pluriel(attente, 'changement gardé', 'changements gardés')} sur ce PC "
                                f"(relais injoignable : envoi au retour du réseau)")
                role = "att_txt"
            else:
                morceaux.append(f"{pluriel(attente, 'changement')} en cours d'envoi")
        elif self.erreur:
            morceaux.append(self.erreur)
            role = "danger_txt" if self.carnet.rev is None else "att_txt"
        elif self.carnet.derniere_synchro:
            morceaux.append("synchronisé à " + time.strftime("%H:%M", time.localtime(self.carnet.derniere_synchro)))
        elif self.carnet.rev is None:
            morceaux = ["Lecture du bloc-notes…"]
        if self.carnet.refus:
            morceaux.append(f"{pluriel(len(self.carnet.refus), 'changement refusé', 'changements refusés')} par "
                            f"le relais (gardés dans {FICHIER})")
            role = "att_txt"
        t = " · ".join(morceaux)
        if self.statut.text() != t:
            self.statut.setText(t)
        self.statut.definir_role(role)
