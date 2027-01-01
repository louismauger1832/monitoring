"""Bloc-notes v3 de Monitoring 3.0 (J5 lot B, 24/12/2026) : magasin des notes, CÔTÉ SERVEUR, bibliothèque standard.

Implémentation de référence de la spécification `jalons/J15_v3/spec_notes_v3.md` : le faux relais d'essai
(faux_notes_v3.py) s'en sert tel quel ; l'engineer peut la brancher dans le relais (monitoring_v3_notes.py) sans
réécriture. Aucune dépendance hors bibliothèque standard. Python 3.9.

Besoin (Louis, besoins 21 et 25) : il écrit « énormément » dans le bloc-notes (idées de prompt quand il n'a plus de
tokens) ; il veut les notes rangées par projet, marquer « fait », en envoyer une à une discussion Claude choisie.
Ce qui ne doit jamais arriver : perdre une note (ni une ancienne note 2.0, ni une modification faite hors ligne).

Règles toujours vraies :
  1. Rien n'est jamais effacé : pas de suppression, seulement « supprimee » (corbeille, restaurable) ; le fichier
     2.0 `notes_monitoring.txt` n'est QUE lu (le hook READMEBEFOREEACHEXEC continue de le signaler) ; chaque écriture
     du magasin garde la version précédente (`notes.json.prec`).
  2. Les notes 2.0 sont reprises sans perte : chaque bloc « --- JJ/MM/AAAA HH:MM:SS · appareil --- » devient une
     note (identifiant tiré du bloc : la reprise est idempotente, relancée seulement quand le fichier change) ; tout
     texte hors bloc est repris aussi. Preuve : `reconstruire_txt(blocs) == contenu du fichier`.
  3. Un seul compteur de révision `rev` : chaque note changée prend rev = ++rev ; GET ?depuis=r rend seulement les
     notes de rev > r (économe en données mobiles).
  4. Créer est idempotent (l'identifiant vient du client : un envoi répété après une coupure ne double rien).
     Modifier : « fait », « projet », « supprimee » = dernier qui écrit gagne (sans perte possible) ; « texte » =
     refusé si le texte du serveur a changé depuis la révision vue par le client (`base`) : le client garde alors
     son texte dans une nouvelle note (conflit_texte), jamais d'écrasement silencieux.
  5. Envoi à une discussion : la note est AJOUTÉE (jamais réécrite) à la boîte de la discussion
     `<boites>/<session>.jsonl` (600) ; le hook UserPromptSubmit de la session la lit à son prochain message et
     l'écrit dans `<session>.lu` : l'envoi passe alors de « en_attente » à « lue ». Session « fichier » = l'ancien
     chemin 2.0 (ajout à `notes_monitoring.txt`, lu par la prochaine session qui démarre).
"""
import hashlib
import hmac
import json
import os
import re
import shutil
import threading
import unicodedata
from datetime import datetime

VERSION_MAGASIN = 1
TEXTE_MAX = 8000                 # comme POST /v2/note
PROJET_MAX = 40
TITRE_MAX = 80
OPS_MAX = 50                     # opérations par POST /v3/notes
NOTES_MAX = 5000
ENVOIS_MAX = 20                  # envois gardés par note (les plus anciens oubliés)
A_RANGER = "À ranger"
FICHIER_GENERAL = "fichier"      # « session » spéciale : ancien chemin 2.0 (notes_monitoring.txt)
CHAMPS = ("texte", "projet", "fait", "supprimee")
RE_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")
RE_SESSION = re.compile(r"^[0-9a-fA-F-]{8,64}$")
RE_ENTETE = re.compile(r"^--- (\d\d/\d\d/\d{4} \d\d:\d\d:\d\d) · (.*) ---$")
GARDES = ("\n", "\t")


class ErreurNote(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


# ------------------------------------------------------------------ textes (mêmes règles que monitoring_notes)
def nettoyer(texte):
    """Caractères de contrôle retirés (sauf \\n, \\t), \\r\\n -> \\n, espaces des bords retirés."""
    texte = str(texte).replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in texte if c in GARDES or unicodedata.category(c) != "Cc").strip()


def ligne_seule(texte, n):
    """Une seule ligne, sans contrôle, n caractères au plus (projet, titre, appareil)."""
    t = "".join(c for c in str(texte or "") if unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp"))
    t = re.sub(r"\s+", " ", t).strip()
    return t[:n]


def valider_texte(texte):
    if not isinstance(texte, str):
        raise ErreurNote(400, "Champ « texte » attendu (chaîne)")
    t = nettoyer(texte)
    try:
        t.encode("utf-8")
    except UnicodeEncodeError:
        raise ErreurNote(400, "Texte illisible (UTF-8 attendu)") from None
    if not t:
        raise ErreurNote(400, "Note vide")
    if len(t) > TEXTE_MAX:
        raise ErreurNote(413, f"Note trop longue ({TEXTE_MAX} caractères au plus)")
    return t


def valider_projet(projet):
    if projet is None:
        return A_RANGER
    if not isinstance(projet, str):
        raise ErreurNote(400, "Champ « projet » attendu (chaîne)")
    return ligne_seule(projet, PROJET_MAX) or A_RANGER


def valider_cree(v):
    """Date de création donnée par le client (note recréée après une remise à zéro du relais), sinon None."""
    if not isinstance(v, str) or len(v) > 32:
        return None
    try:
        return iso(datetime.fromisoformat(v))
    except ValueError:
        return None


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


RE_ENVOI = re.compile(r"^e-[A-Za-z0-9_-]{8,40}$")
RE_NONCE = re.compile(r"^[0-9a-f]{32,64}$")
CONTEXTE_CLE = b"boite-v1"       # décision de l'engineer (J5, 30/12/2026) : clé de preuve dérivée du jeton


def cle_preuve(jeton):
    """HMAC-SHA256(jeton, "boite-v1") : le jeton ne sert qu'à dériver la clé des preuves."""
    return hmac.new(jeton.encode("utf-8"), CONTEXTE_CLE, hashlib.sha256).digest()


def preuve(jeton, nonce, id_envoi, session, empreinte_texte):
    """HMAC-SHA256(cle_preuve(jeton), "nonce|id|session|empreinte") en hexadécimal (même calcul dans le hook)."""
    message = f"{nonce}|{id_envoi}|{session}|{empreinte_texte}".encode("utf-8")
    return hmac.new(cle_preuve(jeton), message, hashlib.sha256).hexdigest()


def iso(dt=None):
    return (dt or datetime.now()).replace(microsecond=0).isoformat()


# ------------------------------------------------------------------ reprise des notes 2.0 (notes_monitoring.txt)
def lire_blocs_txt(contenu):
    """[(horodatage ISO ou None, appareil, texte)] dans l'ordre du fichier. Le texte avant le premier en-tête (s'il y
    en a) est un bloc sans horodatage : rien n'est laissé de côté."""
    blocs = []
    courant = [None, "", []]
    debut = True
    for ligne in contenu.split("\n"):
        m = RE_ENTETE.match(ligne)
        if m:
            if debut:
                if "\n".join(courant[2]).strip():
                    blocs.append((None, "", "\n".join(courant[2]).strip()))
                debut = False
            else:
                blocs.append((courant[0], courant[1], "\n".join(courant[2]).strip()))
            h = datetime.strptime(m.group(1), "%d/%m/%Y %H:%M:%S")
            courant = [iso(h), m.group(2), []]
        else:
            courant[2].append(ligne)
    if debut:
        if "\n".join(courant[2]).strip():
            blocs.append((None, "", "\n".join(courant[2]).strip()))
    else:
        blocs.append((courant[0], courant[1], "\n".join(courant[2]).strip()))
    return blocs


def reconstruire_txt(blocs):
    """Inverse de lire_blocs_txt pour un fichier écrit par monitoring_notes.ajouter (preuve de reprise sans perte)."""
    morceaux = []
    for h, qui, texte in blocs:
        if h is None:
            morceaux.append(texte + "\n")
        else:
            d = datetime.fromisoformat(h)
            morceaux.append(f"\n--- {d:%d/%m/%Y %H:%M:%S} · {qui} ---\n{texte}\n")
    return "".join(morceaux)


def id_bloc(horodatage, texte):
    """Identifiant stable d'un bloc 2.0 (même bloc -> même note, à chaque reprise)."""
    return "v2-" + hashlib.sha1(f"{horodatage}\0{texte}".encode("utf-8")).hexdigest()[:20]


# Même logique que tension_servs/monitoring_agents.projet_devine (le relais réel peut l'importer à la place).
ALIAS = {"famille": "site_familial", "familial": "site_familial", "relais": "tension_servs",
         "tableau": "agentic_workflow", "workflow": "agentic_workflow", "atelier": "devis_serv",
         "devis": "devis_serv", "nextcloud": "cloud", "gardien": "statut", "gardiens": "statut",
         "orbit": "Orbit", "cartable": "cartable"}


def _mots(t):
    return set(re.findall(r"[a-zà-ÿ0-9]{4,}", str(t or "").lower().replace("_", " ").replace("-", " ")))


def devine_projet(texte, projets):
    m = _mots(texte)
    for p in projets:
        mp = _mots(p) - {"serv", "servs"}
        if mp and mp <= m:
            return p
    for a, p in ALIAS.items():
        if a in m and p in projets:
            return p
    return None


# ------------------------------------------------------------------ magasin
class Magasin(object):
    """Notes du serveur dans un fichier JSON (écriture atomique, version précédente gardée). Sûr entre fils."""

    def __init__(self, chemin, txt=None, boites=None, projets=(), horloge=datetime.now):
        self.chemin = str(chemin)
        self.txt = str(txt) if txt else None
        self.boites = str(boites) if boites else None
        self.projets_connus = [p for p in projets if p]
        self.horloge = horloge
        self.verrou = threading.RLock()
        self.rev = 0
        self.notes = {}                     # id -> note (avec « revs » internes)
        self.import_txt = {"taille": None, "mtime": None}
        self.ids_txt_emis = []              # blocs écrits par un envoi « fichier » : pas repris comme notes
        self._lus = {}                      # session -> (mtime, taille) de <session>.lu déjà pris en compte
        self._restaure = False
        self._charger()
        if self._restaure:
            self._ecrire()                  # notes.json refait depuis .prec (un redémarrage ne repart pas de zéro)
        self.reprendre_txt()

    # ---- fichier
    @staticmethod
    def _lire_json(chemin):
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or d.get("version") != VERSION_MAGASIN:
            raise ValueError("version inconnue")
        return d

    def _charger(self):
        """Règle 1 : jamais de départ à vide si des notes ont existé. notes.json absent mais .prec présent : refus
        (fichier déplacé ou effacé par erreur : à restaurer à la main) ; notes.json illisible : repli sur .prec
        (le fichier abîmé est mis de côté, pas effacé)."""
        prec = self.chemin + ".prec"
        try:
            d = self._lire_json(self.chemin)
        except FileNotFoundError:
            if os.path.exists(prec):
                raise ErreurNote(500, "notes.json absent alors que notes.json.prec existe : refus de démarrer "
                                      "vide (restaurer notes.json depuis .prec)") from None
            return
        except (OSError, ValueError):
            try:
                d = self._lire_json(prec)
            except (OSError, ValueError):
                raise ErreurNote(500, "Magasin des notes illisible, et sa version précédente aussi : rien n'est "
                                      "écrasé") from None
            os.replace(self.chemin, self.chemin + ".illisible_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
            self._restaure = True
        self.rev = int(d.get("rev") or 0)
        self.notes = {n["id"]: n for n in d.get("notes") or [] if isinstance(n, dict) and n.get("id")}
        self.import_txt = d.get("import_txt") or self.import_txt
        self.ids_txt_emis = list(d.get("ids_txt_emis") or [])

    def _ecrire(self):
        dossier = os.path.dirname(self.chemin) or "."
        os.makedirs(dossier, exist_ok=True)
        tmp = self.chemin + ".tmp"
        d = {"version": VERSION_MAGASIN, "rev": self.rev, "notes": list(self.notes.values()),
             "import_txt": self.import_txt, "ids_txt_emis": self.ids_txt_emis[-2000:]}
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(self.chemin):
            shutil.copy2(self.chemin, self.chemin + ".prec")
        os.replace(tmp, self.chemin)

    def _maintenant(self):
        return iso(self.horloge())

    def _toucher(self, n, champs=()):
        self.rev += 1
        n["rev"] = self.rev
        n["modifie"] = self._maintenant()
        for c in champs:
            n.setdefault("revs", {})[c] = self.rev

    # ---- reprise des notes 2.0
    def reprendre_txt(self):
        """Reprend les blocs nouveaux de notes_monitoring.txt (seulement si le fichier a changé). Nombre repris."""
        if not self.txt:
            return 0
        with self.verrou:
            try:
                st = os.stat(self.txt)
            except FileNotFoundError:
                return 0
            if (st.st_size, st.st_mtime) == (self.import_txt.get("taille"), self.import_txt.get("mtime")):
                return 0
            with open(self.txt, encoding="utf-8", errors="replace") as f:
                contenu = f.read()
            emis = set(self.ids_txt_emis)
            n = 0
            for h, qui, texte in lire_blocs_txt(contenu):
                if not texte:
                    continue
                nid = id_bloc(h, texte)
                if nid in self.notes or nid in emis:
                    continue
                note = {"id": nid, "texte": texte,                          # jamais coupé (règle 2)
                        "projet": devine_projet(texte, self.projets_connus) or A_RANGER,
                        "fait": False, "supprimee": False, "cree": h or self._maintenant(), "origine": "v2",
                        "appareil": ligne_seule(qui, TITRE_MAX), "envois": []}
                self.notes[nid] = note
                self._toucher(note, CHAMPS)
                note["modifie"] = note["cree"]
                n += 1
            self.import_txt = {"taille": st.st_size, "mtime": st.st_mtime}
            self._ecrire()
            return n

    # ---- lecture
    @staticmethod
    def publique(n):
        return {k: v for k, v in n.items() if k != "revs"}

    def projets(self):
        vus = [A_RANGER] + list(self.projets_connus)
        for n in self.notes.values():
            if n.get("projet") and n["projet"] not in vus:
                vus.append(n["projet"])
        return vus

    def lire(self, depuis=None):
        """GET /v3/notes[?depuis=r] : {"rev", "complet", "notes", "projets"}."""
        with self.verrou:
            self.reprendre_txt()
            self.suivre_lectures()
            complet = not isinstance(depuis, int) or depuis < 0 or depuis > self.rev
            notes = [self.publique(n) for n in self.notes.values() if complet or n.get("rev", 0) > depuis]
            notes.sort(key=lambda n: n.get("rev", 0))
            return {"rev": self.rev, "complet": complet, "notes": notes, "projets": self.projets(),
                    "envoi": {"fichier": bool(self.txt), "discussions": bool(self.boites)}}

    # ---- opérations
    def appliquer(self, ops, appareil=""):
        """POST /v3/notes {"ops": [...]} -> {"rev", "resultats": [...]}. Chaque opération réussit ou échoue seule."""
        if not isinstance(ops, list) or not ops:
            raise ErreurNote(400, "Champ « ops » attendu (liste non vide)")
        if len(ops) > OPS_MAX:
            raise ErreurNote(413, f"Trop d'opérations ({OPS_MAX} au plus par envoi)")
        with self.verrou:
            self.reprendre_txt()
            res = []
            change = False
            for op in ops:
                try:
                    r = self._op(op, ligne_seule(appareil, TITRE_MAX))
                    change = change or r.pop("_change", False)
                    res.append(r)
                except ErreurNote as e:
                    res.append({"id": op.get("id") if isinstance(op, dict) else None, "ok": False,
                                "code": e.code, "erreur": e.message})
            if change:
                self._ecrire()
            return {"rev": self.rev, "resultats": res}

    def _op(self, op, appareil):
        if not isinstance(op, dict):
            raise ErreurNote(400, "Opération illisible")
        nid = op.get("id")
        if not isinstance(nid, str) or not RE_ID.match(nid):
            raise ErreurNote(400, "Identifiant de note invalide")
        genre = op.get("op")
        if genre == "creer":
            if nid in self.notes:                       # règle 4 : idempotent
                return {"id": nid, "ok": True, "note": self.publique(self.notes[nid]), "deja": True}
            if len(self.notes) >= NOTES_MAX:
                raise ErreurNote(507, f"Bloc-notes plein ({NOTES_MAX} notes)")
            note = {"id": nid, "texte": valider_texte(op.get("texte")), "projet": valider_projet(op.get("projet")),
                    "fait": bool(op.get("fait", False)), "supprimee": bool(op.get("supprimee", False)),
                    "cree": valider_cree(op.get("cree")) or self._maintenant(),
                    "origine": "v3", "appareil": appareil, "envois": []}
            self.notes[nid] = note
            self._toucher(note, CHAMPS)
            return {"id": nid, "ok": True, "note": self.publique(note), "_change": True}
        if genre == "modifier":
            note = self.notes.get(nid)
            if note is None:
                raise ErreurNote(404, "Note inconnue")
            champs = op.get("champs")
            if not isinstance(champs, dict) or not champs or set(champs) - set(CHAMPS):
                raise ErreurNote(400, "Champs modifiables : texte, projet, fait, supprimee")
            base = op.get("base") if isinstance(op.get("base"), int) else 0
            nouveaux = {}
            if "texte" in champs:
                nouveaux["texte"] = valider_texte(champs["texte"])
            if "projet" in champs:
                nouveaux["projet"] = valider_projet(champs["projet"])
            for c in ("fait", "supprimee"):
                if c in champs:
                    if not isinstance(champs[c], bool):
                        raise ErreurNote(400, f"Champ « {c} » attendu (vrai / faux)")
                    nouveaux[c] = champs[c]
            conflit = False
            if "texte" in nouveaux and note.get("revs", {}).get("texte", 0) > base \
                    and nouveaux["texte"] != note["texte"]:
                conflit = True                           # règle 4 : jamais d'écrasement silencieux
                del nouveaux["texte"]
            changes = [c for c, v in nouveaux.items() if note.get(c) != v]
            for c in changes:
                note[c] = nouveaux[c]
            if changes:
                self._toucher(note, changes)
            r = {"id": nid, "ok": True, "note": self.publique(note), "_change": bool(changes)}
            if conflit:
                r["conflit_texte"] = True
            return r
        raise ErreurNote(400, "Opération inconnue (creer | modifier)")

    # ---- J22 (S6, pour l'appli, lot B) : l'agent qui a exécuté une note la coche et y laisse un retour
    def retour_agent(self, nid, texte=None, session="", fait=True):
        """Comme l'outil `outils/note.py faite <id> [--pas-finie] [--retour "texte"]` du lot S (faux relais
        seulement) : la note passe fait=true (sauf pas finie), « fait_par » = la session, un retour
        {texte ≤ 2000, date, session (id court), fait} s'ajoute à « retour ». Même verrou, même rev."""
        with self.verrou:
            note = self.notes.get(nid)
            if note is None:
                raise ErreurNote(404, "Note inconnue")
            ses = ligne_seule(session or "", 8)
            changes = []
            if texte:
                t = nettoyer(texte)[:2000]
                note.setdefault("retour", []).append({"texte": t, "date": self._maintenant(), "session": ses,
                                                      "fait": bool(fait)})
                changes.append("retour")
            if fait and not note.get("fait"):
                note["fait"] = True
                changes.append("fait")
            if fait:
                note["fait_par"] = ses or "agent"
                changes.append("fait_par")
            if changes:
                self._toucher(note, changes)
                self._ecrire()
            return self.publique(note)

    # ---- envoi à une discussion
    def envoyer(self, nid, session, titre="", appareil="", sessions_connues=None, id_envoi=None):
        """POST /v3/notes/<id>/envoyer {"session", "envoi"} -> {"ok", "envoi", "note", "rev", "deja"?}.
        sessions_connues : {id: titre} des discussions que le relais connaît (None : pas de contrôle, essais).
        id_envoi : identifiant du GESTE, fait par le client, OBLIGATOIRE (400 sans) ; déjà vu : rien de plus (deja)."""
        with self.verrou:
            note = self.notes.get(nid)
            if note is None:
                raise ErreurNote(404, "Note inconnue")
            # J5 v2 (décision de l'engineer, 30/12/2026) : « envoi » OBLIGATOIRE ; sans lui, rien ne protège d'un double
            # envoi (double-clic, réponse perdue) : 400
            if id_envoi is None:
                raise ErreurNote(400, "Champ « envoi » attendu (identifiant du geste, e-…)")
            if not isinstance(id_envoi, str) or not RE_ENVOI.match(id_envoi):
                raise ErreurNote(400, "Identifiant d'envoi invalide")
            for n in self.notes.values():
                for e in n.get("envois") or []:
                    if e.get("id") == id_envoi:
                        return {"ok": True, "deja": True, "envoi": e, "note": self.publique(n), "rev": self.rev}
            if note.get("supprimee"):
                raise ErreurNote(409, "Note dans la corbeille : restaure-la d'abord")
            if not isinstance(session, str) or not (session == FICHIER_GENERAL or RE_SESSION.match(session)):
                raise ErreurNote(400, "Discussion invalide")
            maintenant = self.horloge()
            envoi = {"id": id_envoi,
                     "session": session, "heure": iso(maintenant), "appareil": ligne_seule(appareil, TITRE_MAX),
                     "empreinte": empreinte(note["texte"])}
            if session == FICHIER_GENERAL:
                if not self.txt:
                    raise ErreurNote(503, "Fichier du bloc-notes indisponible sur ce relais")
                h = iso(maintenant)
                texte = "\n".join(" " + l if l.startswith("---") else l for l in note["texte"].split("\n"))
                bloc = f"\n--- {maintenant:%d/%m/%Y %H:%M:%S} · {ligne_seule(appareil, TITRE_MAX) or '?'} ---\n{texte}\n"
                self.ids_txt_emis.append(id_bloc(h, texte.strip()))   # comme lire_blocs_txt
                self._ajouter(self.txt, bloc)
                envoi.update(titre="Fichier lu par la prochaine discussion", etat="ecrite", lue=None)
            else:
                if not self.boites:
                    raise ErreurNote(503, "Envoi aux discussions indisponible sur ce relais")
                if sessions_connues is not None and session not in sessions_connues:
                    raise ErreurNote(404, "Discussion inconnue (fermée depuis plus de 48 h ?)")
                titre = ligne_seule((sessions_connues or {}).get(session) or titre, TITRE_MAX) or "discussion"
                os.makedirs(self.boites, mode=0o700, exist_ok=True)
                ligne = json.dumps({"envoi": envoi["id"], "note": nid, "heure": envoi["heure"],
                                    "appareil": envoi["appareil"], "projet": note.get("projet"),
                                    "texte": note["texte"]}, ensure_ascii=False) + "\n"
                self._ajouter(os.path.join(self.boites, session + ".jsonl"), ligne)
                envoi.update(titre=titre, etat="en_attente", lue=None)
            note["envois"] = (note.get("envois") or []) + [envoi]
            note["envois"] = note["envois"][-ENVOIS_MAX:]
            self._toucher(note)
            self._ecrire()
            return {"ok": True, "envoi": envoi, "note": self.publique(note), "rev": self.rev}

    def envoi_valide(self, id_envoi, session, empreinte_texte):
        """Pour le hook (GET /v3/notes/envois/<id>) : vrai seulement si CET envoi a été fait par le relais, pour
        CETTE discussion et CE texte. Une ligne ajoutée à la main dans une boîte ne passe pas."""
        with self.verrou:
            for n in self.notes.values():
                for e in n.get("envois") or []:
                    if e.get("id") == id_envoi:
                        return e.get("session") == session and e.get("empreinte") == empreinte_texte
            return False

    def preuve_envoi(self, id_envoi, session, empreinte_texte, nonce, jeton):
        """GET /v3/notes/envois/<id>?session=&empreinte=&nonce= (défi-réponse du hook, sans jeton dans la demande) :
        preuve(jeton, nonce, id, session, empreinte) (clé dérivée HMAC(jeton, "boite-v1")) si CET envoi existe pour
        CETTE session et CE texte, sinon None. Le jeton ne sort jamais du relais ; le hook recalcule le HMAC de son côté et compare."""
        if not isinstance(nonce, str) or not RE_NONCE.match(nonce) or not jeton:
            return None
        if not self.envoi_valide(id_envoi, session, empreinte_texte):
            return None
        return preuve(jeton, nonce, id_envoi, session, empreinte_texte)

    @staticmethod
    def _ajouter(chemin, texte):
        """Ajout seulement (O_APPEND), fichier ordinaire, 600, fsync (comme monitoring_notes.ajouter)."""
        fd = os.open(chemin, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            vue = memoryview(texte.encode("utf-8"))
            while vue:
                vue = vue[os.write(fd, vue):]
            os.fsync(fd)
        finally:
            os.close(fd)

    def suivre_lectures(self):
        """Envois « en_attente » devenus « lue » (le hook a écrit <session>.lu). Lit seulement les .lu changés."""
        if not self.boites:
            return 0
        attente = {}
        for n in self.notes.values():
            for e in n.get("envois") or []:
                if e.get("etat") == "en_attente":
                    attente.setdefault(e["session"], []).append((n, e))
        n_lues = 0
        for session, liste in attente.items():
            chemin = os.path.join(self.boites, session + ".lu")
            try:
                st = os.stat(chemin)
            except FileNotFoundError:
                continue
            if self._lus.get(session) == (st.st_mtime, st.st_size):
                continue
            self._lus[session] = (st.st_mtime, st.st_size)
            lues = {}
            with open(chemin, encoding="utf-8", errors="replace") as f:
                for ligne in f:
                    try:
                        d = json.loads(ligne)
                    except ValueError:
                        continue
                    if isinstance(d, dict) and d.get("envoi"):
                        lues[d["envoi"]] = d.get("heure")
            for note, e in liste:
                if e["id"] in lues:
                    e["etat"], e["lue"] = "lue", lues[e["id"]]
                    self._toucher(note)
                    n_lues += 1
        if n_lues:
            self._ecrire()
        return n_lues
