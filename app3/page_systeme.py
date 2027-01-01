"""Onglet Système de Monitoring 3.0 (J4 lot A2, 24/12/2026) : état du serveur, latence, applis, coffre et jeton du devis.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoins 9, 21, 34 ; plan § B.9) : d'un coup d'œil, savoir si le serveur va bien (mises à jour,
  sécurité SSH, sauvegardes, gardiens, disque, programme root et son empreinte), suivre le temps de réponse des sites
  (courbes 24 h / 7 j, même précision que la 2.0), voir si ses 3 applis sont à jour sur chaque PC, retrouver ses
  secrets (coffre de la 2.0) et donner le jeton du devis au téléphone ou au PC du patron.
  Ce qui ne doit jamais arriver : le jeton du devis affiché sans geste de Louis, gardé (cache, fichier, journal,
  message d'erreur, mémoire de la page) ou laissé à l'écran ; un secret du coffre recopié ailleurs que dans le
  Gestionnaire d'identification de Windows ; une demande au relais quand l'onglet n'est pas affiché.
  Règles toujours vraies :
    1. Jeton du devis : lu par GET /v3/jeton-devis SEULEMENT au clic sur « Voir » ou « Copier », une lecture par
       clic ; il n'existe que dans le texte affiché (30 s au plus, puis recaché et oublié : aucun attribut, aucune
       variable ne le garde) ou dans le presse-papiers (vidé au bout de 30 s s'il le contient encore, comparé par
       empreinte sha256, sans en garder la valeur) ; page quittée = recaché tout de suite.
    2. Coffre : un seul coffre, celui de la 2.0 (keyring « Monitoring-coffre », libellés dans config.json clé
       « coffre_libelles ») : la 3.0 lit et écrit les MÊMES entrées, aucune copie de valeur.
    3. Chaque partie dit sa propre panne (« lecture impossible : … ») sans cacher les autres.
    4. Lectures seulement quand la vue est affichée : État toutes les 60 s (/v3/systeme, gardé 5 s par le relais),
       Latence toutes les 2 min (/v2/latence, comme la 2.0), Applis toutes les 10 min (/v3/applis, gardé 30 min).
    5. Rien ne bouge sous la souris (ListeStable de l'onglet Tailscale ; boutons à largeur fixe ; « Supprimer » en
       2 clics à deux endroits : « Annuler » prend sa place, « Confirmer » prend celle de « Remplacer », à gauche).
  Architecture : 4 vues (État · Latence · Applis · Coffre) choisies par LE sous-menu commun (SousOnglets dans
  l'en-tête, comme Batterie), une seule montrée ; chaque vue a son propre minuteur actif seulement quand elle est
  visible (comparé à : une seule grande page qui défile, rejetée car illisible à 1366 × 768 ; une lecture unique de
  tout, rejetée car la latence et les applis n'ont pas le même rythme). Le jeton du devis ne passe que par des
  variables locales du rappel (pas d'attribut) : rien à effacer, donc rien à oublier d'effacer.
J22 lot B (01/01/2027, retour de Louis n° 9) : vue « Entretien » : mettre à jour les paquets, redémarrer et
éteindre le serveur depuis l'appli (programme root SÉPARÉ à 3 actions fixes, installé par Louis ; routes
POST /v3/systeme/{maj,redemarrer,eteindre} {"confirme": true}).
  Ce qui ne doit jamais arriver : une action lancée sans confirmation explicite ; une action lancée deux fois par un
  double-clic ; un bouton actif qui ne peut pas marcher (programme root absent, hors ligne) ; l'appli qui croit le
  serveur revenu alors qu'il n'est pas encore reparti.
  Règles ajoutées :
    6. Un geste = une demande : le bouton d'action ARME une confirmation dans une place RÉSERVÉE sous les boutons
       (« Confirmer » ne recouvre jamais le bouton cliqué) ; pendant la confirmation, les boutons d'action sont grisés
       (le 2e clic d'un double-clic tombe sur un bouton inactif) ; « Confirmer » envoie {"confirme": true}, une seule
       demande en vol (clé « systeme_action »), puis grisé jusqu'à la réponse. Confirmation oubliée au bout de
       CONFIRMATION_S, ou en quittant la vue (Échap aussi).
    7. Un bouton qui ne peut pas servir est grisé AVEC sa raison (infobulle et ligne de la carte) : champ
       « actions_root » absent (ancien relais), programme root pas installé, hors ligne, mise à jour en cours.
    8. Après « Redémarrer » / « Éteindre » accepté (202), la vue sonde /v3/systeme toutes les 5 s (vue affichée) et ne
       dit « serveur revenu » qu'après avoir vu le relais injoignable au moins une fois (sinon c'était encore
       l'ancien démarrage).
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import hashlib
import json
import os
import re
import secrets as _secrets
import threading
import time
from datetime import datetime

from PySide6.QtCore import QCoreApplication, QMimeData, QObject, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLineEdit, QPlainTextEdit, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import client, reglages, requetes
from .page_processus import conf_de, fenetre_reduite
from .page_tailscale import (MAX_INFO, BoutonCopier, BoutonFixe, ListeStable, heure_courte, il_y_a, iso, poser_etiquette,
                             poser_role,
                             suivre_etiquettes)
from .requetes import Acces, en_dict
from .ui import cartes, theme
from .ui.cartes import SousOnglets, TexteStatut
from .ui.graphique import Graphique, Serie
from .page_batterie import TexteBorne
from .ui.listes import CONFIRMATION_S
from .ui.theme import nombre, pluriel
from .vue_ensemble import borner, couper_au_bord

PERIODE_ETAT_S = 60.0
PERIODE_LATENCE_S = 120.0
PERIODE_APPLIS_S = 600.0
JETON_AFFICHE_S = 30             # jeton du devis : recaché au bout de 30 s (le relais dit masquer_apres_s)
PRESSE_PAPIERS_S = 30            # presse-papiers vidé au bout de 30 s (jeton du devis et coffre)
JETON_LARGEUR_MIN = 330          # px : Voir + Copier + « recaché dans 30 s » sur une ligne
COFFRE_AFFICHE_S = 10            # valeur du coffre affichée 10 s (comme la 2.0)
MASQUE = "••••••••••"            # toujours 10 points : la longueur ne se devine pas
PERIODES_LATENCE = (("24", "24 h"), ("168", "7 j"))
TONS = {"ok": "ok", "attention": "attention", "panne": "danger", "inconnu": "eteint"}
TONS_SAUVEGARDE = {"ok": "ok", "vieille": "attention", "absente": "danger", "erreur": "danger",
                   "desactivee": "eteint", "inconnue": "eteint"}
TONS_GARDIEN = {"ok": "ok", "attente": "attention", "fige": "danger", "arrete": "danger", "suspendu": "danger",
                "ignore": "eteint", "inconnu": "eteint"}
ETATS_GARDIEN = {"ok": "actif", "attente": "à confirmer", "fige": "figé", "arrete": "arrêté", "suspendu": "suspendu",
                 "ignore": "ignoré", "inconnu": "inconnu"}
NIVEAUX_TXT = {"ok": "rien d'anormal", "attention": "à regarder", "panne": "en panne", "inconnu": "état inconnu"}
PERIODE_MAINT_S = 60.0
PERIODE_SUIVI_S = 5.0          # mise à jour en cours, ou redémarrage / extinction demandés
JOURNAL_LIGNES = 200           # journal de la mise à jour : dernières lignes gardées (réponse bornée)
JOURNAL_LARGEUR = 300
# C5 (J22) : lignes réservées (hauteur fixe) des textes longs de la vue Entretien, assez pour ne jamais couper par
# « … » à 960 px (test : tests_appli3/test_j22_b_systeme.py::test_C5_aucun_texte_coupe)
LIGNES_RAISON = 3
LIGNES_QUESTION = 5
LIGNES_INTRO_ALIM = 5
ACTIONS = {"maj": ("Mettre à jour les paquets", "Lancer la mise à jour des paquets (apt-get update puis upgrade) ?",
                   "Mise à jour lancée"),
           "redemarrer": ("Redémarrer le serveur", "Redémarrer le serveur maintenant ? Les sites et l'appli seront coupés "
                          "environ 1 minute ; les discussions Claude ouvertes seront reprises automatiquement.",
                          "Redémarrage demandé"),
           "eteindre": ("Éteindre le serveur", "Éteindre le serveur maintenant ? Pour le rallumer, il faudra appuyer "
                        "sur le bouton du PC (aucun allumage à distance possible).", "Extinction demandée"),
           # J23 : relire la liste des paquets (apt-get update seul, rien n'est installé) ; sans confirmation (R2 :
           # seul Arrêter en demande une) : un clic = une demande, bouton grisé jusqu'à la fin du suivi
           "verifier": ("Vérifier maintenant", "", "Vérification lancée")}
VERIF_MAX_S = 600              # J23 : suivi de « Vérifier maintenant » abandonné (avec un message) après 10 min
N_APPLIS = 3                   # J7 : emplacements de la vue Applis ; identifiants et noms viennent du relais (/v3/applis)
MAX_APPLIS = N_APPLIS          # J7 : jamais de carte créée par une réponse (géante : les suivantes sont comptées, pas affichées)


# ================================================================== formats (purs)
def date_txt(t):
    """« 24/12/2026 » depuis « 2026-12-24 » ou une heure ISO ; « — » sinon."""
    if not isinstance(t, str) or not t:
        return "—"
    try:
        return datetime.fromisoformat(t[:19] if "T" in t else t).strftime("%d/%m/%Y")
    except ValueError:
        return "—"


def ms_txt(ms):
    if not isinstance(ms, (int, float)) or isinstance(ms, bool):
        return "—"
    return f"{nombre(ms / 1000, 1)} s" if ms >= 1000 else f"{int(round(ms))} ms"


def resume_latence(s):
    """« HTTPS moy. 210 ms · p95 300 ms · max 1,2 s · local 15 ms · 2 sans réponse » (2.0, plus le p95)."""
    if not isinstance(s, dict) or not s.get("nb"):
        return "Pas encore de mesures sur la période."
    h, l = s.get("https") or {}, s.get("local") or {}
    m = [f"HTTPS moy. {ms_txt(h.get('moyenne_ms'))}", f"p95 {ms_txt(h.get('p95_ms'))}",
         f"max {ms_txt(h.get('max_ms'))}", f"local {ms_txt(l.get('moyenne_ms'))}"]
    if s.get("sans_reponse_https"):
        m.append(f"{s['sans_reponse_https']} sans réponse")
    return " · ".join(m)


def points_latence(s):
    """([(t, https)], [(t, local)]) ; un point sans réponse reste un trou (None)."""
    h, l = [], []
    for p in (s or {}).get("points") or []:
        t = iso(p.get("t")) if isinstance(p, dict) else None
        if t is None:
            continue
        for liste, cle in ((h, "https"), (l, "local")):
            v = p.get(cle)
            liste.append((t, v if isinstance(v, (int, float)) and not isinstance(v, bool) else None))
    return h, l


def sans_parentheses(t):
    """Texte du relais où le pluriel est écrit « mot » suivi de « (s) » : CHAQUE mot ainsi marqué s'accorde avec le
    dernier nombre écrit avant lui (23 connexions réussies, 1 adresse : le relais écrit les deux mots marqués) ;
    sans nombre devant, la parenthèse est retirée. Un mot en s, x ou z ne prend rien (« 3 refus »)."""
    t = str(t or "")
    res, fin, n = [], 0, None
    for m in re.finditer(r"(\d+(?:[,.]\d+)?)|(\w+)\(s\)", t):
        res.append(t[fin:m.start()])
        if m.group(1):
            n = float(m.group(1).replace(",", "."))
            res.append(m.group(1))
        else:
            mot = m.group(2)
            pl = n is not None and n >= 2 and not mot.endswith(("s", "x", "z"))
            res.append(mot + ("s" if pl else ""))
        fin = m.end()
    res.append(t[fin:])
    return "".join(res)


def texte_paquet(p):
    v = f"{p.get('depuis') or '?'} → {p.get('version') or '?'}"
    return f"{p.get('nom') or '?'} · {v}" + (" · sécurité" if p.get("securite") else "")


# ------------------------------------------------------------------ J23 : fraîcheur des listes de paquets (R5)
LISTES_VIEILLES_H = 36          # R5 : listes apt plus vieilles que ça -> « à vérifier », jamais « 0 »


def age_listes_h(m):
    """Âge (heures) des listes apt selon le relais (« listes_age_h »), ou None s'il est inconnu."""
    a = (m or {}).get("listes_age_h") if isinstance(m, dict) else None
    return float(a) if isinstance(a, (int, float)) and not isinstance(a, bool) and a >= 0 else None


def a_verifier(m):
    """R5 : vrai si le nombre de paquets n'est pas sûr. « a_verifier » du relais s'il l'envoie (lot S), sinon
    calculé ici de la même façon (âge inconnu ou plus de 36 h)."""
    if not isinstance(m, dict):
        return True
    if isinstance(m.get("a_verifier"), bool):
        return m["a_verifier"]
    a = age_listes_h(m)
    return a is None or a > LISTES_VIEILLES_H


def fraicheur_txt(m):
    """« Liste vérifiée il y a 3 h » (âge des listes apt) ; « Fraîcheur de la liste inconnue » sinon."""
    a = age_listes_h(m)
    if a is None:
        return "Fraîcheur de la liste inconnue"
    return "Liste vérifiée à l'instant" if a * 3600 < 60 else "Liste vérifiée " + il_y_a(a * 3600)


def chiffre_paquets(m):
    """(grand chiffre, unité, détail, ton) de la carte des paquets. R5 : pas de « 0 » quand les listes sont trop
    vieilles (« ? à vérifier ») ; la fraîcheur (fraicheur_txt) est une ligne de la MÊME carte, toujours montrée.
    Textes courts : en police à chasse fixe, un grand chiffre ou un détail long élargissait la carte et faisait
    couper les cartes voisines (test_corrections_C3, 960 × 600)."""
    nb = m.get("nb") if isinstance(m, dict) else None
    if not isinstance(nb, int) or isinstance(nb, bool):
        return "?", "", "nombre inconnu", None
    if a_verifier(m):
        if nb == 0:
            return "?", "à vérifier", "liste trop vieille", "attention"
        return str(nb), "paquet" + ("s" if nb > 1 else ""), "au moins · à vérifier", "attention"
    nbs = m.get("nb_securite") or 0
    detail = ((f"dont {nombre(nbs)} de sécurité" if nbs else "aucune de sécurité") if nb else "système à jour")
    return str(nb), "paquet" + ("s" if nb > 1 else ""), detail, "attention" if nbs else ("ok" if nb == 0 else None)


def detail_gardien(g):
    b = g.get("battement") or {}
    m = [ETATS_GARDIEN.get(g.get("etat"), str(g.get("etat") or "—"))]
    if b.get("disponible") and isinstance(b.get("age_s"), (int, float)):
        m.append("battement " + il_y_a(b["age_s"]))
    elif b.get("disponible") is False:
        m.append("sans battement (état systemd)")
    n = len(g.get("relances") or [])
    if n:
        m.append(pluriel(n, "relance") + " récente" + ("s" if n > 1 else ""))
    if g.get("alerte"):
        m.append(str(g["alerte"]))
    elif g.get("etat") in ("arrete", "suspendu", "attente") and g.get("detail"):
        m.append(str(g["detail"]).split(" ; ")[0])      # la cause compte ; « figé » est déjà dit par l'état et l'âge
    return " · ".join(m)


def court(v, n=14):
    """Numéro de version affiché : n caractères au plus (un grand chiffre ou une pilule ne s'élargit jamais)."""
    v = str(v)
    return v if len(v) <= n else v[:n - 1] + "…"


def lignes_installees(a, pcs):
    """[(pc, texte, ton, etiquette, ton_etiquette)] d'une appli, un par PC connu (pcs : tous les PC vus)."""
    gh = (a.get("github") or {}).get("version")
    ghc = court(gh) if gh else gh
    par_pc = {str(i.get("pc")): i for i in a.get("installees") or [] if isinstance(i, dict)}
    res = []
    for pc in pcs:
        i = par_pc.get(pc)
        if i is None:
            res.append((pc, "pas encore vue sur ce PC", "eteint", "inconnue", "eteint"))
            continue
        vu = iso(i.get("vu"))
        quand = f" · vue le {heure_courte(vu)}" if vu else ""
        ki, kg = cle_version(i.get("version")), cle_version(gh)
        if ki is not None and kg is not None and ki > kg:      # version de développement, pas encore publiée
            res.append((pc, f"{court(i.get('version'), 24)} installée{quand}", "ok", "plus récente", "neutre"))
        elif i.get("a_jour"):
            res.append((pc, f"{court(i.get('version'), 24)} installée{quand}", "ok", "à jour", "ok"))
        elif gh:
            res.append((pc, f"{court(i.get('version'), 24)} installée{quand}", "attention", f"{ghc} à installer", "attention"))
        else:
            res.append((pc, f"{court(i.get('version'), 24)} installée{quand}", "eteint", "?", "neutre"))
    return res


def cle_version(v):
    """« 2.1 » -> (2, 1) ; « 3.0-dev » -> (3, 0) ; None si illisible (alors seul « a_jour » du relais compte)."""
    m = re.match(r"v?(\d{1,4}(?:\.\d{1,4}){0,3})", str(v or "").strip())
    if not m:
        return None
    k = [int(x) for x in m.group(1).split(".")]
    while len(k) > 1 and k[-1] == 0:
        k.pop()
    return tuple(k)


def sha_lignes(sha):
    """Empreinte sha256 en 2 lignes de 32 caractères (lisible, rien de coupé)."""
    s = str(sha or "")
    return (s[:32], s[32:]) if s else ("—", "")


# ================================================================== presse-papiers des secrets
def mime_secret(valeur):
    """Texte à copier, marqué « hors historique » pour Windows (Win+V et presse-papiers synchronisé), comme la 2.0."""
    m = QMimeData()
    m.setText(valeur)
    zero = b"\x00\x00\x00\x00"
    m.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', zero)
    m.setData('application/x-qt-windows-mime;value="CanIncludeInClipboardHistory"', zero)
    m.setData('application/x-qt-windows-mime;value="CanUploadToCloudClipboard"', zero)
    return m


def empreinte(v):
    return hashlib.sha256(v.encode("utf-8")).hexdigest() if isinstance(v, str) and v else None


class PressePapiers(QObject):
    """Un secret à la fois dans le presse-papiers, vidé au bout du délai ou quand l'appli quitte, S'IL Y EST
    ENCORE (ce que Louis a copié entre-temps reste). Garde seulement l'empreinte sha256, jamais la valeur."""

    def __init__(self, parent=None):
        super().__init__(parent or QCoreApplication.instance())
        self.empreinte = None
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.timeout.connect(self.effacer)
        QCoreApplication.instance().aboutToQuit.connect(self.effacer)

    def copier(self, valeur, s=PRESSE_PAPIERS_S):
        QGuiApplication.clipboard().setMimeData(mime_secret(valeur))
        self.empreinte = empreinte(valeur)
        self.t.start(int(s * 1000))

    def effacer(self):
        self.t.stop()
        e, self.empreinte = self.empreinte, None
        presse = QGuiApplication.clipboard()
        if e is not None and empreinte(presse.text()) == e:
            presse.clear()
            return True
        return False


_presse = None


def presse_papiers():
    global _presse
    if _presse is None:
        _presse = PressePapiers()
    return _presse


# ================================================================== coffre (logique de la 2.0, mêmes entrées)
SERVICE_COFFRE = reglages.SERVICE_COFFRE          # « Monitoring-coffre » (2.0 : app/coffre.py)
CLE_COFFRE = "coffre_libelles"
LIBELLES_DEPART = ["Jeton du relais", "Code admin devis", "Jeton devis", "Codes du site familial",
                   "Mot de passe d'application Nextcloud"]
LONGUEUR_MAX = 60


class KeyringMemoire(object):
    """Keyring factice en mémoire, choisi par MONITORING_COFFRE_ESSAI=memoire (tests, mesures, captures)."""

    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, v):
        self.d[(service, nom)] = v

    def delete_password(self, service, nom):
        self.d.pop((service, nom), None)


KEYRING_ESSAI = KeyringMemoire()


class ErreurCoffre(Exception):
    pass


def nettoyer_libelle(libelle):
    lib = " ".join(str(libelle or "").split())
    if not lib:
        raise ErreurCoffre("Libellé vide.")
    if len(lib) > LONGUEUR_MAX:
        raise ErreurCoffre(f"Libellé trop long ({LONGUEUR_MAX} caractères au plus).")
    return lib


class Coffre(object):
    """Coffre de la 2.0 (règle 2) : libellés dans config.json (clé « coffre_libelles », texte JSON
    [{"id", "libelle"}]), valeurs SEULEMENT dans keyring (service « Monitoring-coffre », nom d'utilisateur = id).
    Sans keyring utilisable (essais hors Windows) : valeurs gardées en mémoire le temps de la session (dit à l'écran).
    lire_brut() -> dict de config.json ; ecrire(**cles) -> écrit seulement ces clés (reglages.ecrire)."""

    def __init__(self, kr=None, lire_brut=None, ecrire=None):
        if kr is None and os.environ.get("MONITORING_COFFRE_ESSAI") == "memoire":
            kr = KEYRING_ESSAI           # tests et mesures : jamais le Gestionnaire d'identification réel
        if kr is None:
            try:
                import keyring as kr   # noqa: PLC0415  Windows : Gestionnaire d'identification
            except Exception:  # noqa: BLE001
                kr = None
        self.kr = kr
        self._lire_brut = lire_brut or reglages._brut
        self._ecrire = ecrire or reglages.ecrire
        self._memoire = {}
        self.durable = self.kr is not None
        self._entrees = self._lire_liste()
        self._liste_ecrite = bool(self._lire_brut().get(CLE_COFFRE))

    def _lire_liste(self):
        brut = self._lire_brut().get(CLE_COFFRE)
        if not brut:                                      # premier lancement : libellés proposés, vides
            ids = set()
            liste = []
            for lib in LIBELLES_DEPART:
                i = self._nouvel_id(ids)
                ids.add(i)
                liste.append({"id": i, "libelle": lib})
            return liste
        try:
            d = json.loads(brut) if isinstance(brut, str) else brut
        except ValueError:
            d = []
        liste, vus = [], set()
        for e in d if isinstance(d, list) else []:
            if isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("libelle"), str) \
                    and e["id"] and e["id"] not in vus:
                vus.add(e["id"])
                liste.append({"id": e["id"], "libelle": e["libelle"][:LONGUEUR_MAX]})
        return liste

    @staticmethod
    def _nouvel_id(existants):
        while True:
            i = "c" + _secrets.token_hex(5)
            if i not in existants:
                return i

    def _enregistrer(self):
        try:
            self._ecrire(**{CLE_COFFRE: json.dumps(self._entrees, ensure_ascii=False)})
        except OSError as e:
            raise ErreurCoffre(f"Liste non enregistrée dans {reglages.dossier()} ({e.strerror or e}).")
        self._liste_ecrite = True

    def entrees(self):
        return [dict(e) for e in self._entrees]

    def libelle(self, ident):
        for e in self._entrees:
            if e["id"] == ident:
                return e["libelle"]
        return None

    def _existe(self, ident):
        if self.libelle(ident) is None:
            raise ErreurCoffre("Entrée inconnue.")

    def ajouter(self, libelle):
        lib = nettoyer_libelle(libelle)
        if any(e["libelle"].lower() == lib.lower() for e in self._entrees):
            raise ErreurCoffre(f"« {lib} » existe déjà.")
        ident = self._nouvel_id({e["id"] for e in self._entrees})
        self._entrees.append({"id": ident, "libelle": lib})
        self._enregistrer()
        return ident

    def supprimer(self, ident):
        """Retire le libellé ET la valeur gardée par Windows."""
        self._existe(ident)
        self.effacer_valeur(ident)
        self._entrees = [e for e in self._entrees if e["id"] != ident]
        self._enregistrer()

    def definir_valeur(self, ident, valeur):
        """True si gardée par Windows, False si seulement pour cette session."""
        self._existe(ident)
        v = str(valeur or "").strip("\r\n")
        if not v.strip():
            raise ErreurCoffre("Valeur vide : rien à garder.")
        if not self._liste_ecrite:                        # les identifiants des libellés proposés deviennent fixes
            self._enregistrer()
        if self.kr is not None:
            try:
                self.kr.set_password(SERVICE_COFFRE, ident, v)
                self._memoire.pop(ident, None)
                return True
            except Exception:  # noqa: BLE001
                self.durable = False
        self._memoire[ident] = v
        return False

    def lire_valeur(self, ident):
        if ident in self._memoire:
            return self._memoire[ident]
        if self.kr is not None:
            try:
                return self.kr.get_password(SERVICE_COFFRE, ident) or None
            except Exception:  # noqa: BLE001
                return None
        return None

    def a_valeur(self, ident):
        return bool(self.lire_valeur(ident))

    def effacer_valeur(self, ident):
        self._memoire.pop(ident, None)
        if self.kr is not None:
            try:
                self.kr.delete_password(SERVICE_COFFRE, ident)
            except Exception:  # noqa: BLE001  pas de valeur gardée : rien à faire
                pass


# ================================================================== petits éléments
class LignePastille(QWidget):
    """Ligne simple : pastille · nom + détail · (étiquette à droite). maj((nom, detail, ton[, etiquette, ton_et]))."""

    def __init__(self, cle=None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.pastille = cartes.Pastille("eteint")
        lay.addWidget(self.pastille, 0, Qt.AlignmentFlag.AlignVCenter)
        tx = QVBoxLayout()
        tx.setSpacing(0)
        self.nom = cartes.TexteLeger("", "texte", 13.5, 600)
        self.detail = cartes.TexteLeger("", "doux", 12.5, 500)
        tx.addStretch(1)
        tx.addWidget(self.nom)
        tx.addWidget(self.detail)
        tx.addStretch(1)
        lay.addLayout(tx, 1)
        self.etiquette = cartes.Etiquette("", "neutre")
        self.etiquette.hide()
        lay.addWidget(self.etiquette, 0, Qt.AlignmentFlag.AlignVCenter)

    def maj(self, d):
        nom, detail, ton = d[0], d[1], d[2]
        self.pastille.definir(ton)
        if self.nom.text() != nom:
            self.nom.setText(nom)
        if self.detail.text() != detail:
            self.detail.setText(detail)
            self.detail.setToolTip(detail)
        if len(d) > 3 and d[3]:
            if self.etiquette.texte != d[3] or self.etiquette.ton != d[4]:
                self.etiquette.definir(d[3], d[4])
            self.etiquette.show()
        else:
            self.etiquette.hide()

    def griser(self, oui):
        poser_role(self.nom, "discret" if oui else "texte")


def ligne_doux():
    """Ligne de carte sur UNE ligne, coupée par « … » (texte entier en infobulle) : hauteur fixe, jamais de
    chevauchement quand la fenêtre est petite (960 × 600)."""
    return cartes.TexteLeger("", "doux", 12.5, 500)


def texte_doux(t="", px=12.5, role="doux"):
    w = cartes.Texte(t, role, px, 500)
    w.setWordWrap(True)
    return w


class Vue(QWidget):
    """Vue de l'onglet : minuteur seulement quand elle est affichée (règle 4) ; lire() posée par chaque vue."""
    periode_s = 60.0
    statut_change = Signal()

    def __init__(self, acces, horloge, parent=None):
        super().__init__(parent)
        self.acces, self.horloge = acces, horloge
        self.t_demande = -1e9
        self.statut = ("", "doux")
        self._minuteur = QTimer(self)
        self._minuteur.timeout.connect(self.tic)

    def showEvent(self, e):
        super().showEvent(e)
        if self.periode_s:
            self._minuteur.start(int(self.periode_s * 1000))
            self.tic(force=True)

    def hideEvent(self, e):
        super().hideEvent(e)
        self._minuteur.stop()

    def tic(self, force=False):
        if not self.isVisible() or fenetre_reduite(self):
            return
        if force and self.horloge() - self.t_demande < min(self.periode_s, 10):
            return                  # retour rapide sur la vue : la dernière réponse est fraîche
        if self.lire() is not None:
            self.t_demande = self.horloge()

    def lire(self):
        return None

    def dire(self, texte, role="doux"):
        self.statut = (texte, role)
        self.statut_change.emit()


# ================================================================== vue État
class VueEtat(Vue):
    periode_s = PERIODE_ETAT_S
    aller = Signal(str)                 # J22 : « Mettre à jour… » ouvre la vue Maintenance

    def __init__(self, acces, horloge, parent=None):
        super().__init__(acces, horloge, parent)
        self.rep = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille()
        self.c_maj = cartes.CarteChiffre("Mises à jour", "système")
        self.maj_lignes = [ligne_doux() for _ in range(5)]
        for t in self.maj_lignes:
            self.c_maj.corps.addWidget(t)
        self.c_maj.corps.addStretch(1)
        self.b_maintenance = BoutonFixe("Mettre à jour…", ("Mettre à jour…",))
        self.b_maintenance.setToolTip("Entretien : mettre à jour les paquets, redémarrer ou éteindre le serveur")
        self.b_maintenance.clicked.connect(lambda: self.aller.emit("maintenance"))
        self.c_maj.corps.addWidget(self.b_maintenance, 0, Qt.AlignmentFlag.AlignLeft)
        self.c_secu = cartes.CarteChiffre("Sécurité", "connexions SSH")
        self.secu_lignes = [ligne_doux() for _ in range(4)]
        for t in self.secu_lignes:
            self.c_secu.corps.addWidget(t)
        self.c_secu.corps.addStretch(1)
        self.c_sauv = cartes.Carte("Sauvegardes")
        self.sauv = ListeStable(LignePastille, 1, "Lecture…", max_lignes=MAX_INFO)   # défile : la carte ne grandit pas
        self.c_sauv.corps.addWidget(self.sauv, 1)
        self.sauv_externe = ligne_doux()
        self.c_sauv.corps.addWidget(self.sauv_externe)
        self.c_gard = cartes.Carte("Gardiens", "supervision")
        self.gard = ListeStable(LignePastille, 1, "Lecture…", max_lignes=MAX_INFO)
        self.c_gard.corps.addWidget(self.gard, 1)
        self.c_disque = cartes.CarteChiffre("Disque", "usure")
        self.disque_lignes = [ligne_doux() for _ in range(4)]
        for t in self.disque_lignes:
            self.c_disque.corps.addWidget(t)
        self.c_disque.corps.addStretch(1)
        self.c_root = cartes.Carte("Programme root", "arrêt root")
        ligne = QHBoxLayout()
        self.root_etat = cartes.Etiquette("…", "neutre")
        ligne.addWidget(self.root_etat)
        ligne.addStretch(1)
        self.b_sha = BoutonCopier()
        self.b_sha.setToolTip("Copier l'empreinte sha256")
        self.b_sha.clicked.connect(self.copier_sha)
        ligne.addWidget(self.b_sha)
        self.c_root.corps.addLayout(ligne)
        self.root_sha = [cartes.Texte("", "texte", 12, 500, "mono") for _ in range(2)]
        for t in self.root_sha:
            t.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.c_root.corps.addWidget(t)
        self.root_lignes = [ligne_doux() for _ in range(2)]
        for t in self.root_lignes:
            self.c_root.corps.addWidget(t)
        self.c_root.corps.addStretch(1)
        self._sha = ""
        for i, c in enumerate((self.c_maj, self.c_secu, self.c_sauv, self.c_gard, self.c_disque, self.c_root)):
            g.ajouter(c, i // 3, i % 3)
        for col in range(3):
            g.grille.setColumnStretch(col, 1)
        g.grille.setRowStretch(0, 1)
        g.grille.setRowStretch(1, 1)
        lay.addWidget(g)
        self._etiquettes = suivre_etiquettes(self, (self.c_maj, self.c_secu, self.c_sauv, self.c_gard,
                                                    self.c_disque, self.c_root))

    def lire(self):
        return self.acces.lire("/v3/systeme", lambda c, d, e: self.recu(*en_dict(c, d, e)), cle="systeme")

    def recu(self, code, d):
        if code != 200 or not isinstance(d.get("resume"), dict):
            err = d.get("erreur") or f"Réponse illisible ({code})."
            self.dire(f"Lecture impossible : {err}" + (" · données de " + heure_courte(self.rep.get("heure"))
                                                       if self.rep else ""), "danger_txt")
            return
        d = borner(d)
        self.rep = d
        r = d["resume"]
        self.dire(f"{sans_parentheses(r.get('texte')) or 'État du serveur'} · relevé à {heure_courte(d.get('heure'))}",
                  {"ok": "ok_txt", "attention": "att_txt"}.get(r.get("niveau"), "doux"))
        self._maj(d.get("majsys"))
        self._secu(d.get("securite"))
        self._sauv(d.get("sauvegardes"))
        self._gard(d.get("supervision"))
        self._disque(d.get("disque"))
        self._root(d.get("root"))

    @staticmethod
    def _lignes(widgets, textes, compact=None):
        """Remplit les lignes (une ligne chacune) ; en fenêtre basse (mode compact), seulement les `compact`
        premières (les plus utiles sont mises en tête)."""
        if compact is not None and theme.compact():
            textes = textes[:compact]
        for i, w in enumerate(widgets):
            t = textes[i] if i < len(textes) else ""
            if w.text() != t:
                w.setText(t)
                w.setToolTip(t)
            w.setVisible(bool(t))

    @staticmethod
    def _panne(p):
        if not isinstance(p, dict):
            return "partie absente de la réponse"
        return p.get("erreur") if p.get("erreur") and not p.get("resume") else None

    def _maj(self, m):
        err = self._panne(m)
        if err:
            self.c_maj.definir("?", "", f"lecture impossible : {err}", "danger")
            self._lignes(self.maj_lignes, [])
            return
        self.c_maj.definir(*chiffre_paquets(m))          # J23 (R5) : jamais « 0 » sans sa fraîcheur
        tete = ["Redémarrage requis"] if (m.get("redemarrage") or {}).get("requis") \
            else []
        fin = fraicheur_txt(m)            # R5 : la fraîcheur de la liste, toujours (toujours la dernière ligne)
        place = (3 if theme.compact() else len(self.maj_lignes)) - len(tete) - 1
        paquets = sorted(m.get("paquets") or [], key=lambda p: (not p.get("securite"), str(p.get("nom"))))
        if len(paquets) > place:
            montres = paquets[:max(0, place - 1)]
            reste = len(paquets) - len(montres)
            lignes_p = [texte_paquet(p) for p in montres] + [f"… et {pluriel(reste, 'autre paquet', 'autres paquets')}"]
        else:
            lignes_p = [texte_paquet(p) for p in paquets]
        self._lignes(self.maj_lignes, tete + lignes_p + [fin])

    def _secu(self, s):
        err = self._panne(s)
        if err:
            self.c_secu.definir("?", "", f"lecture impossible : {err}", "danger")
            self._lignes(self.secu_lignes, [])
            return
        rec = s.get("recent") or {}
        niveau = (s.get("resume") or {}).get("niveau")
        self.c_secu.definir(str(rec.get("refus_24h", "?")), "refus en 24 h", NIVEAUX_TXT.get(niveau, "état inconnu"),
                            "attention" if niveau == "attention" else ("ok" if niveau == "ok" else None))
        # J6 (960 × 600) : lignes courtes, le plus utile d'abord ; le résumé du relais (souvent long) en dernier
        t = [f"{pluriel(rec.get('reussies_24h') or 0, 'réussie')}/24 h · {pluriel(rec.get('refus_1h') or 0, 'refus', 'refus')}/h"]
        der = (s.get("dernieres_reussies") or [None])[0]
        if isinstance(der, dict):
            t.append(f"{der.get('utilisateur')} · {der.get('appareil') or der.get('ip')} ({der.get('methode')})")
        t.append(sans_parentheses((s.get("resume") or {}).get("texte")))
        ssh = s.get("ssh") or {}
        if ssh:
            t.append("SSH " + ("actif, écoute " + ", ".join(ssh.get("ecoute") or []) if ssh.get("actif")
                               else "arrêté"))
        self._lignes(self.secu_lignes, [x for x in t if x], compact=2)

    def _sauv(self, s):
        err = self._panne(s)
        if err:
            self.sauv.definir_vide(f"Lecture impossible : {err}")
            self.sauv.definir([])
            self.sauv_externe.setText("")
            return
        mauvais = [e for e in s.get("elements") or [] if isinstance(e, dict)
                   and TONS_SAUVEGARDE.get(e.get("etat")) in ("attention", "danger")]
        poser_etiquette(self.c_sauv, f"{nombre(len(mauvais))} à regarder" if mauvais else "à jour")
        items = []
        for e in s.get("elements") or []:
            if not isinstance(e, dict):
                continue
            quand = heure_courte(e.get("derniere")) if e.get("derniere") else ""
            items.append((str(e.get("id")), (str(e.get("nom") or e.get("id")),
                                             f"{quand} · {e.get('detail') or ''}".strip(" ·"),
                                             TONS_SAUVEGARDE.get(e.get("etat"), "eteint"))))
        self.sauv.definir_vide("Aucune sauvegarde suivie.")
        self.sauv.definir(items)
        ext = s.get("disque_externe") or {}
        self.sauv_externe.setText(("Disque externe présent" if ext.get("present") else "Pas de disque externe")
                                  + (f" : {ext.get('detail')}" if ext.get("detail") and not ext.get("present") else ""))

    def _gard(self, s):
        err = self._panne(s)
        if err:
            self.gard.definir_vide(f"Lecture impossible : {err}")
            self.gard.definir([])
            return
        if not s.get("active", True):
            poser_etiquette(self.c_gard, "supervision arrêtée")
        else:
            poser_etiquette(self.c_gard, f"{pluriel(s.get('relances_24h') or 0, 'relance')} en 24 h")
        items = [(str(g.get("unite")), (str(g.get("nom") or g.get("unite")), detail_gardien(g),
                                         TONS_GARDIEN.get(g.get("etat"), "eteint")))
                 for g in s.get("gardiens") or [] if isinstance(g, dict)]
        self.gard.definir_vide(str(s.get("raison") or "Aucun gardien suivi."))
        self.gard.definir(items)

    def _disque(self, s):
        err = self._panne(s)
        disques = [x for x in (s or {}).get("disques") or [] if isinstance(x, dict)]
        if err or not disques:
            self.c_disque.definir("?", "", f"lecture impossible : {err}" if err else
                                  ((s or {}).get("resume") or {}).get("texte") or "aucun disque lu", "danger" if err else None)
            self._lignes(self.disque_lignes, [])
            return
        d0 = disques[0]
        niveau = (s.get("resume") or {}).get("niveau")
        self.c_disque.definir(nombre(d0.get("usure_pct")), "%", NIVEAUX_TXT.get(niveau, "état inconnu"),
                              TONS.get(niveau))
        t = [f"{nombre(d0.get('temperature_c'))} °C · {nombre(d0.get('heures'))} h · "
             f"{nombre(d0.get('ecrit_to'), 1)} To écrits",
             f"Réserve {nombre(d0.get('reserve_pct'))} % · {pluriel(d0.get('erreurs_media') or 0, 'erreur')} média",
             f"{d0.get('modele') or d0.get('nom')} · {nombre((d0.get('capacite_o') or 0) / 1e9)} Go",
             sans_parentheses((s.get("resume") or {}).get("texte"))]
        self._lignes(self.disque_lignes, [x for x in t if x], compact=3)

    def _root(self, r):
        if not isinstance(r, dict) or (r.get("erreur") and "installe" not in r):
            self.root_etat.definir("Illisible", "eteint")
            self._lignes(self.root_lignes, [f"lecture impossible : {(r or {}).get('erreur') or 'partie absente'}"])
            self._sha = ""
            for t in self.root_sha:
                t.setText("")
            self.b_sha.setEnabled(False)
            return
        if r.get("installe"):
            self.root_etat.definir("Installé", "ok" if r.get("conforme") is not False else "attention")
        elif r.get("sha256"):
            self.root_etat.definir("Présent mais pas sûr", "danger")
        else:
            self.root_etat.definir("Pas installé", "eteint")
        self._sha = str(r.get("sha256") or "")
        for w, t in zip(self.root_sha, sha_lignes(self._sha) if self._sha else ("aucune empreinte (pas de fichier)", "")):
            w.setText(t)
        self.b_sha.setEnabled(bool(self._sha))
        conf = r.get("conforme")
        t = ["Identique à la référence relue" if conf else
             ("Différent de la référence : ne pas l'utiliser" if conf is False else
              "Pas de référence : comparaison impossible")]
        if r.get("message"):
            t.append(str(r["message"]))
        elif r.get("modifie_le"):
            t.append(f"Installé le {heure_courte(r.get('modifie_le'))} · {nombre(r.get('taille_o'))} octets")
        self._lignes(self.root_lignes, t, compact=1)

    def copier_sha(self):
        if self._sha:
            QGuiApplication.clipboard().setText(self._sha)
            self.b_sha.montrer_copie()


# ================================================================== vue Latence
class CarteLatence(cartes.Carte):
    def __init__(self, sid, nom, parent=None):
        super().__init__(nom, "temps de réponse", parent)
        self.sid = sid
        self.definir_legende([("HTTPS", "accent"), ("local", "ok")])
        self.graphique = Graphique(interactif=True, hauteur_min="graph_hist_min", largeur_min_s=1800)
        self.corps.addWidget(self.graphique, 1)
        self.resume = couper_au_bord(cartes.Texte("Chargement…", "doux", 12.5, 500))   # « … » à 960 px en vif
        self.corps.addWidget(self.resume)

    def definir(self, s, heure, h):
        fin = iso(heure) or time.time()
        hp, lp = points_latence(s)
        self.graphique.message = "Pas encore de mesures pour ce site."
        self.graphique.definir([Serie("HTTPS", hp, "accent", "ms", 0), Serie("local", lp, "ok", "ms", 0, aire=False)],
                               maintenant=fin, debut=fin - h * 3600, fin=fin, ymin=0)
        t = resume_latence(s)
        if self.resume.text() != t:
            self.resume.setText(t)


class VueLatence(Vue):
    periode_s = PERIODE_LATENCE_S
    SITES = (("devis", "Serveur de devis"), ("site", "Site familial"), ("orbit", "Orbit"), ("cloud", "Cloud"))

    def __init__(self, acces, horloge, parent=None):
        super().__init__(acces, horloge, parent)
        self.h = 24
        self.rep = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        o.setContentsMargins(0, 0, 0, 0)
        self.periodes = SousOnglets(PERIODES_LATENCE, courant="24")
        self.periodes.change.connect(self.choisir_h)
        o.addWidget(self.periodes)
        o.addStretch(1)
        lay.addWidget(self.outils)
        g = cartes.Grille()
        self.cartes = {}
        for i, (sid, nom) in enumerate(self.SITES):
            c = CarteLatence(sid, nom)
            self.cartes[sid] = c
            g.ajouter(c, i // 2, i % 2)
        g.grille.setColumnStretch(0, 1)
        g.grille.setColumnStretch(1, 1)
        lay.addWidget(g, 1)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, 0)

    def choisir_h(self, cle):
        self.h = int(cle)
        self.t_demande = -1e9
        self.tic()

    def lire(self):
        h = self.h
        return self.acces.lire(f"/v2/latence?h={h}", lambda c, d, e: self.recu(h, *en_dict(c, d, e)),
                               cle=f"latence{h}")

    def recu(self, h, code, d):
        if h != self.h:
            return                   # réponse d'une période quittée entre-temps
        if code != 200 or not isinstance(d.get("sites"), list):
            err = d.get("erreur") or f"Réponse illisible ({code})."
            self.dire(f"Temps de réponse : lecture impossible ({err})", "danger_txt")
            if self.rep is None:
                for c in self.cartes.values():
                    c.resume.setText(f"Lecture impossible : {err}")
            return
        self.rep = d                 # pas de borner() ici : seuls le nom (court) et des nombres sont affichés
        par_id = {str(s.get("id")): s for s in d["sites"] if isinstance(s, dict)}
        for sid, c in self.cartes.items():
            s = par_id.get(sid)
            c.definir(s, d.get("heure"), h)
            if s and s.get("nom"):
                c.definir_titre(court(s["nom"], 40))
        pas = d.get("pas_s")
        self.dire(f"Temps de réponse des sites sur {'24 h' if h == 24 else '7 jours'} · points de "
                  f"{int(pas // 60) if isinstance(pas, (int, float)) else '?'} min · relevé à "
                  f"{heure_courte(d.get('heure'))} · mesures gardées depuis le {date_txt(d.get('depuis'))}")


# ================================================================== vue Applis
class CarteAppli(cartes.CarteChiffre):
    """J7 (31/12/2026) : un EMPLACEMENT de la vue Applis. Aucun identifiant ni nom d'appli n'est écrit dans le code
    (la copie publiée sur GitHub les remplacerait) : le relais les donne, dans son ordre."""

    def __init__(self, aid=None, parent=None):
        super().__init__("Appli", "version GitHub", parent)
        self.aid = aid
        self.detail.setWordWrap(True)
        self.titre_pcs = cartes.Texte("Installée sur", "discret", 12, 600)
        self.corps.addWidget(self.titre_pcs)
        self.pcs = ListeStable(LignePastille, 1, "Aucun PC vu.", max_lignes=MAX_INFO)
        self.corps.addWidget(self.pcs, 1)
        self.message = texte_doux()
        self.corps.addWidget(self.message)

    def poser(self, a, pcs):
        gh = a.get("github") or {}
        v = gh.get("version")
        if gh.get("erreur") and not v:
            self.definir("?", "", f"GitHub illisible : {gh['erreur']}", "danger")
        else:
            d = f"publiée le {date_txt(gh.get('date'))}" if gh.get("date") else "date de publication inconnue"
            if gh.get("erreur"):
                d += f" · dernière lecture impossible : {gh['erreur']}"
            self.definir(court(v) if v else "—", "", d, None)
        self.pcs.definir([(pc, (pc, txt, ton, et, ton_et)) for pc, txt, ton, et, ton_et in lignes_installees(a, pcs)])
        msg = str(a.get("message") or "")
        self.message.setText(msg)
        self.message.setVisible(bool(msg))


class VueApplis(Vue):
    periode_s = PERIODE_APPLIS_S

    def __init__(self, acces, horloge, parent=None):
        super().__init__(acces, horloge, parent)
        self.rep = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille()
        self.grille = g
        self.emplacements = []                   # cartes dans l'ordre d'affichage (= ordre du relais)
        self.cartes = {}                         # identifiant reçu du relais -> carte
        for i in range(N_APPLIS):
            self._ajouter_emplacement()
        g.grille.setRowStretch(1, 1)
        lay.addWidget(g, 1)
        self._etiquettes = suivre_etiquettes(self, list(self.emplacements))

    def _ajouter_emplacement(self):
        i = len(self.emplacements)
        c = CarteAppli()
        self.emplacements.append(c)
        self.grille.ajouter(c, 0, i)
        self.grille.grille.setColumnStretch(i, 1)
        if getattr(self, "_etiquettes", None) is not None:       # carte ajoutée après coup : étiquette suivie aussi
            self._etiquettes_plus = getattr(self, "_etiquettes_plus", []) + [suivre_etiquettes(self, [c])]
        return c

    def lire(self):
        return self.acces.lire("/v3/applis", lambda c, d, e: self.recu(*en_dict(c, d, e)), cle="applis")

    def recu(self, code, d):
        if code != 200 or not isinstance(d.get("applis"), list):
            err = d.get("erreur") or f"Réponse illisible ({code})."
            self.dire(f"Applis : lecture impossible ({err})", "danger_txt")
            return
        d = borner(d, 60)                        # versions, PC, messages : courts par nature
        self.rep = d
        liste = [a for a in d["applis"] if isinstance(a, dict) and a.get("id")]
        pcs = sorted({str(i.get("pc")) for a in liste for i in a.get("installees") or []
                      if isinstance(i, dict) and i.get("pc")})
        # Emplacement stable : une appli déjà vue garde sa carte ; une nouvelle prend la première carte libre
        # (une carte de plus seulement si toutes sont prises) ; une appli disparue garde sa carte, marquée absente.
        vus, cachees = set(), 0
        presents = {str(a["id"])[:80] for a in liste}
        for a in liste:
            aid = str(a["id"])[:80]
            c = self.cartes.get(aid)
            if c is None:                        # place libre : jamais servie, ou appli absente de cette réponse
                libres = [e for e in self.emplacements if e.aid is None or e.aid not in presents]
                if not libres:
                    cachees += 1
                    continue
                c = libres[0]
                self.cartes.pop(c.aid, None)
                c.aid = aid
                self.cartes[aid] = c
            vus.add(aid)
            c.definir_titre(court(str(a.get("nom") or aid), 40))
            c.poser(a, pcs)
        for aid, c in self.cartes.items():
            if aid not in vus:
                c.poser({"github": {"erreur": "absente de la réponse"}}, pcs)
        if cachees:
            self.dire(f"{pluriel(cachees, 'autre appli', 'autres applis')} dans la réponse du relais, non affichée"
                      f"{'s' if cachees > 1 else ''} (au plus {MAX_APPLIS} cartes).", "att_txt")
        elif not d.get("disponible", True):
            self.dire(str(d.get("message") or "Versions GitHub indisponibles."), "att_txt")
        else:
            self.dire(f"Versions lues sur GitHub à {heure_courte(d.get('heure'))} (gardées 30 min par le serveur) · "
                      f"versions installées : envoyées par chaque appli au relais")


# ================================================================== vue Coffre (jeton du devis + coffre)
class ZoneJeton(QScrollArea):
    """Zone du jeton : taille demandée CONSTANTE (le jeton affiché ne fait pas grandir la carte), défile au-delà."""

    def sizeHint(self):
        return QSize(240, 52)

    def minimumSizeHint(self):
        return QSize(60, 48)


class TexteCoupe(QWidget):
    """Texte peint, coupé n'importe où (un jeton n'a pas d'espace) sur autant de lignes qu'il faut ; aucune largeur
    minimale (la carte n'est jamais poussée), aucune interaction (ni sélection, ni menu contextuel)."""

    DRAPEAUX = int(Qt.AlignmentFlag.AlignLeft.value | Qt.AlignmentFlag.AlignTop.value | Qt.TextFlag.TextWrapAnywhere.value)

    def __init__(self, texte="", parent=None):
        super().__init__(parent)
        self._t = texte
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        sp = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        self.f = theme.police("mono", 15, 600)
        self.updateGeometry()
        self.update()

    def text(self):
        return self._t

    def setText(self, t):
        if t != self._t:
            self._t = t
            self.updateGeometry()
            self.update()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return QFontMetrics(self.f).boundingRect(QRect(0, 0, max(1, w), 100000), self.DRAPEAUX, self._t).height() + 4

    def sizeHint(self):
        return QSize(200, self.heightForWidth(self.width() or 200))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.f)
        p.setPen(theme.c("texte"))
        p.drawText(QRectF(self.rect()), self.DRAPEAUX, self._t)
        p.end()


class CarteJetonDevis(cartes.Carte):
    """Jeton du serveur de devis (règle 1). Aucun attribut ne garde le jeton : il vit dans self.valeur (texte
    affiché) au plus JETON_AFFICHE_S secondes, ou dans le presse-papiers (vidé après PRESSE_PAPIERS_S)."""
    _reponse = Signal(str, object)     # (geste, (code, donnees, erreur)) depuis le fil jetable

    def __init__(self, acces, parent=None):
        super().__init__("Jeton du devis", "serveur de devis", parent)
        self.acces = acces
        self.attente = None            # "voir" | "copier" : geste en cours (réponse ignorée si annulé)
        self._reponse.connect(self._recu, Qt.ConnectionType.QueuedConnection)
        self.reste_s = 0
        self.corps.addWidget(texte_doux(f"Lu sur le serveur au clic, jamais gardé : affiché {JETON_AFFICHE_S} s, "
                                        f"presse-papiers vidé après {PRESSE_PAPIERS_S} s."))
        ligne = QHBoxLayout()
        ligne.setSpacing(10)
        self.b_voir = BoutonFixe("Voir", ("Voir", "Cacher", "Lecture…"), "primaire")
        self.b_copier = BoutonFixe("Copier", ("Copier", "Lecture…"))
        self.b_voir.clicked.connect(self.voir)
        self.b_copier.clicked.connect(self.copier)
        ligne.addWidget(self.b_voir)
        ligne.addWidget(self.b_copier)
        self.compte = TexteStatut("", droite=True)       # « recaché dans 12 s », sur la ligne des boutons
        ligne.addWidget(self.compte, 1)
        self.corps.addLayout(ligne)
        self.message = ligne_doux()
        self.message.hide()          # montré seulement s'il y a quelque chose à dire (sous les boutons)
        self.corps.addWidget(self.message)
        # Le jeton est SOUS les boutons, dans une zone qui défile : quelle que soit sa longueur (16 à 512
        # caractères), rien ne bouge quand il apparaît. Ni sélection ni menu : le seul chemin vers le
        # presse-papiers est « Copier » (marqué hors historique, vidé après 30 s).
        self.valeur = TexteCoupe(MASQUE)
        self.zone_valeur = ZoneJeton()
        self.zone_valeur.setWidgetResizable(True)
        self.zone_valeur.setFrameShape(QScrollArea.Shape.NoFrame)
        self.zone_valeur.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.zone_valeur.setWidget(self.valeur)
        self.zone_valeur.setMinimumHeight(48)
        self.corps.addWidget(self.zone_valeur, 1)
        self.t_cacher = QTimer(self)
        self.t_cacher.setSingleShot(True)
        self.t_cacher.timeout.connect(self.cacher)
        self.t_compte = QTimer(self)
        self.t_compte.setInterval(1000)
        self.t_compte.timeout.connect(self._decompter)

    def affiche(self):
        return self.valeur.text() != MASQUE

    def voir(self):
        if self.affiche() or self.attente == "voir":
            self.cacher()
            return
        self._demander("voir")

    def copier(self):
        self._demander("copier")

    def _demander(self, geste):
        """Une lecture par geste, dans un fil JETABLE (requetes.faire, même client que requetes.Acces) : quand il a
        rendu la réponse, son cadre disparaît ; un fil permanent d'Acces garderait la dernière réponse dans ses
        variables locales jusqu'à la requête suivante (règle 1 : aucune référence au jeton ne doit rester)."""
        if self.attente is not None:
            return                   # une lecture à la fois
        self.attente = geste
        (self.b_voir if geste == "voir" else self.b_copier).definir_texte("Lecture…")
        self._dire("")
        relais, jeton_relais = self.acces.conf()
        faire = getattr(self.acces, "_faire", requetes.faire)
        signal = self._reponse

        def travail():
            try:
                r = faire(relais, jeton_relais, "GET", "/v3/jeton-devis", None, requetes.DELAI_S)
                res = (r[0], r[1], None)
            except client.ErreurRelais as ex:
                res = (ex.code, None, ex.message)
            except Exception as ex:  # noqa: BLE001  jamais d'exception hors du fil
                res = (None, None, f"Requête impossible ({type(ex).__name__}).")
            r = None
            try:
                signal.emit(geste, res)
            except RuntimeError:     # carte détruite pendant la lecture
                pass
        threading.Thread(target=travail, name="relais-jeton-devis", daemon=True).start()

    def _recu(self, geste, res):
        # Le jeton ne vit que dans les variables locales de ce rappel (règle 1).
        code, donnees, erreur = res
        res = None
        voulu, self.attente = self.attente == geste, None
        self._remettre_boutons()
        code, d = en_dict(code, donnees, erreur)
        donnees = None
        if not voulu:
            return                   # geste annulé (page quittée, « Cacher ») avant la réponse : rien n'est montré
        j = d.get("jeton") if code == 200 else None
        if not isinstance(j, str) or not j:
            self._dire(f"Jeton indisponible : {d.get('erreur') or f'réponse illisible ({code})'}", "danger_txt")
            return
        duree = d.get("masquer_apres_s")
        duree = min(JETON_AFFICHE_S, int(duree)) if isinstance(duree, (int, float)) and duree > 0 else JETON_AFFICHE_S
        d = None
        if geste == "copier":
            presse_papiers().copier(j)
            self._dire(f"Jeton copié : presse-papiers vidé dans {PRESSE_PAPIERS_S} s.", "ok_txt")
            return
        self.valeur.setText(j)
        self.b_voir.definir_texte("Cacher")
        self.reste_s = duree
        self.t_cacher.start(duree * 1000)
        self.t_compte.start()
        self._decompter(premier=True)

    def _decompter(self, premier=False):
        if not premier:
            self.reste_s -= 1
        self.compte.setText(f"recaché dans {max(0, self.reste_s)} s" if self.affiche() else "")

    def cacher(self):
        """Recache et oublie : le texte affiché (seule copie du jeton dans la page) est remplacé."""
        self.attente = None
        self.t_cacher.stop()
        self.t_compte.stop()
        self.valeur.setText(MASQUE)
        self.compte.setText("")
        self._remettre_boutons()

    def _remettre_boutons(self):
        self.b_voir.definir_texte("Cacher" if self.affiche() else "Voir")
        self.b_copier.definir_texte("Copier")

    def _dire(self, t, role="doux"):
        if self.message.role != role:
            self.message.role = role
            self.message.update()
        self.message.setText(t)
        self.message.setToolTip(t)
        self.message.setVisible(bool(t))

    def hideEvent(self, e):
        super().hideEvent(e)
        self.cacher()                # page quittée : rien ne reste affiché


class LigneCoffre(QWidget):
    """Une entrée : libellé, valeur masquée, Voir (10 s), Copier (30 s), Remplacer, Supprimer en 2 clics."""
    remplacer = Signal(str)
    retiree = Signal(str)
    message = Signal(str, str)

    def __init__(self, coffre, ident, parent=None):
        super().__init__(parent)
        self.coffre, self.ident = coffre, ident
        self.confirmation = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        tx = QVBoxLayout()
        tx.setSpacing(0)
        self.supprimee = False
        self.nom = cartes.TexteLeger("", "texte", 13.5, 600)
        self.nom.setMinimumWidth(96)
        self.val = cartes.TexteLeger("", "doux", 12.5, 500, "mono")      # une ligne, coupée par « … »
        tx.addStretch(1)
        tx.addWidget(self.nom)
        tx.addWidget(self.val)
        tx.addStretch(1)
        lay.addLayout(tx, 1)
        place = ("Remplacer", "Coller", "Confirmer")
        self.b_voir = BoutonFixe("Voir", ("Voir", "Cacher"))
        self.b_copier = BoutonFixe("Copier", ("Copier",))
        self.b_remplacer = BoutonFixe("Remplacer", place)
        self.b_suppr = BoutonFixe("Supprimer", ("Supprimer", "Annuler"), "danger")
        self.b_confirmer = BoutonFixe("Confirmer", place, "danger")
        # « Confirmer » prend la place de « Remplacer » (à gauche de « Annuler ») : une seule place, rien ne se décale
        self.place = QWidget()                # les deux boutons dans la même case, un seul visible
        g = QGridLayout(self.place)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(self.b_remplacer, 0, 0)
        g.addWidget(self.b_confirmer, 0, 0)
        self.b_confirmer.hide()
        for b in (self.b_voir, self.b_copier, self.place, self.b_suppr):
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        self.b_voir.clicked.connect(self.basculer)
        self.b_copier.clicked.connect(self.copier)
        self.b_remplacer.clicked.connect(lambda: self.remplacer.emit(self.ident))
        self.b_suppr.clicked.connect(self.supprimer_1)
        self.b_confirmer.clicked.connect(self.supprimer_2)
        self.t_masque = QTimer(self)
        self.t_masque.setSingleShot(True)
        self.t_masque.timeout.connect(self.masquer)
        self.t_conf = QTimer(self)
        self.t_conf.setSingleShot(True)
        self.t_conf.timeout.connect(self.annuler)

    def maj(self, _d=None):
        if self.supprimee:
            return
        a = self.coffre.a_valeur(self.ident)
        self.nom.setText(self.coffre.libelle(self.ident) or "")
        self.nom.setToolTip(self.coffre.libelle(self.ident) or "")
        self.b_voir.setEnabled(a)
        self.b_copier.setEnabled(a)
        self.b_remplacer.definir_texte("Remplacer" if a else "Coller")
        if not self.t_masque.isActive():
            self.val.setText(MASQUE if a else "vide · colle la valeur depuis l'outil du site")

    def griser(self, oui):
        """Ligne supprimée restée à sa place (souris sur la liste) : plus aucun bouton actif, « supprimée »."""
        if not oui or self.supprimee:
            return
        self.supprimee = True
        self.t_masque.stop()
        self.annuler()
        for b in (self.b_voir, self.b_copier, self.b_remplacer, self.b_confirmer, self.b_suppr):
            b.setEnabled(False)
        self.b_voir.definir_texte("Voir")
        self.nom.role = "discret"
        self.nom.update()
        self.val.setText("supprimée")

    def basculer(self):
        if self.t_masque.isActive():
            self.masquer()
            return
        v = self.coffre.lire_valeur(self.ident)       # lu au geste, jamais gardé en attribut
        if not v:
            return
        self.val.setText(v)
        v = None
        self.b_voir.definir_texte("Cacher")
        self.t_masque.start(COFFRE_AFFICHE_S * 1000)

    def masquer(self):
        self.t_masque.stop()
        self.b_voir.definir_texte("Voir")
        self.maj()

    def copier(self):
        v = self.coffre.lire_valeur(self.ident)
        if v:
            presse_papiers().copier(v)
            self.message.emit(f"« {self.coffre.libelle(self.ident)} » copié : presse-papiers vidé dans "
                              f"{PRESSE_PAPIERS_S} s.", "ok_txt")

    def supprimer_1(self):
        if self.confirmation:
            self.annuler()
            return
        self.confirmation = True
        self.b_suppr.setProperty("genre", "")
        self.b_suppr.definir_texte("Annuler")
        self.b_remplacer.hide()
        self.b_confirmer.show()
        self.t_conf.start(CONFIRMATION_S * 1000)

    def annuler(self):
        self.confirmation = False
        self.t_conf.stop()
        self.b_confirmer.hide()
        self.b_remplacer.show()
        self.b_suppr.setProperty("genre", "danger")
        self.b_suppr.definir_texte("Supprimer")

    def supprimer_2(self):
        if not self.confirmation:
            return
        self.annuler()
        lib = self.coffre.libelle(self.ident)
        try:
            self.coffre.supprimer(self.ident)
        except ErreurCoffre as e:
            self.message.emit(str(e), "danger_txt")
            return
        self.griser(True)            # tout de suite : un 2e clic (double-clic) ne trouve que des boutons inactifs
        self.message.emit(f"« {lib} » supprimé (libellé et valeur gardée par Windows).", "ok_txt")
        self.retiree.emit(self.ident)

    def hideEvent(self, e):
        super().hideEvent(e)
        if self.t_masque.isActive():
            self.masquer()
        if self.confirmation:
            self.annuler()


class CarteCoffre(cartes.Carte):
    def __init__(self, coffre, parent=None):
        super().__init__("Coffre", "Windows", parent)
        self.coffre = coffre
        self.edite = None
        self.corps.addWidget(texte_doux("Le même coffre que Monitoring 2.0 : chaque valeur est gardée par Windows sur "
                                        "CE PC, jamais dans un fichier ni envoyée au serveur. Voir : 10 s ; "
                                        f"Copier : presse-papiers vidé après {PRESSE_PAPIERS_S} s."))
        self.liste = ListeStable(lambda ident: self._fabriquer(ident), 1, "Coffre vide.", differer=True)
        self.corps.addWidget(self.liste, 1)
        # édition d'une valeur (Coller / Remplacer)
        self.edition = QWidget()
        he = QHBoxLayout(self.edition)
        he.setContentsMargins(0, 0, 0, 0)
        he.setSpacing(8)
        self.q_valeur = cartes.Texte("", "doux", 12.5, 500)
        self.champ = QLineEdit()
        self.champ.setEchoMode(QLineEdit.EchoMode.Password)
        self.champ.setPlaceholderText("Colle la valeur ici (Ctrl+V) : gardée par Windows")
        self.champ.returnPressed.connect(self.garder)
        self.b_garder = cartes.Bouton("Garder", "primaire")
        self.b_garder.clicked.connect(self.garder)
        self.b_annuler = cartes.Bouton("Annuler")
        self.b_annuler.clicked.connect(self.fermer_edition)
        he.addWidget(self.q_valeur)
        he.addWidget(self.champ, 1)
        he.addWidget(self.b_garder)
        he.addWidget(self.b_annuler)
        self.edition.hide()
        self.corps.addWidget(self.edition)
        # ajout d'une entrée
        ha = QHBoxLayout()
        ha.setSpacing(8)
        self.e_nouveau = QLineEdit()
        self.e_nouveau.setPlaceholderText("Nouvelle entrée (ex. Jeton Orbit, clé d'API…)")
        self.e_nouveau.returnPressed.connect(self.ajouter)
        self.b_ajouter = cartes.Bouton("Ajouter")
        self.b_ajouter.clicked.connect(self.ajouter)
        ha.addWidget(self.e_nouveau, 1)
        ha.addWidget(self.b_ajouter)
        self.corps.addLayout(ha)
        self.message = texte_doux()
        self.corps.addWidget(self.message)
        if not coffre.durable:
            self.dire("Gestionnaire d'identification indisponible sur ce système : les valeurs ne seront gardées que "
                      "pendant cette session.", "att_txt")

    def _fabriquer(self, ident):
        l = LigneCoffre(self.coffre, ident)
        l.remplacer.connect(self.ouvrir_edition)
        l.retiree.connect(lambda _i: self.reconstruire(geler=True))
        l.message.connect(self.dire)
        return l

    def showEvent(self, e):
        super().showEvent(e)
        self.reconstruire()          # aucun appel au Gestionnaire d'identification avant la 1re ouverture ;
                                     # une ligne supprimée restée grisée est rangée au retour sur la vue

    def largeur_lignes(self):
        """Largeur dont la carte a besoin pour que les boutons d'une ligne y tiennent (4 px de marge comprise).
        Mesurée sur une ligne GABARIT jamais montrée (mêmes boutons, même thème) : les vraies lignes sont posées
        après l'ouverture de la vue (J6, D3), la disposition doit être juste avant elles. Le gabarit ne lit jamais
        le coffre (pas de maj())."""
        if getattr(self, "_gabarit", None) is None:
            self._gabarit = LigneCoffre(self.coffre, "_gabarit", self)
            self._gabarit.hide()
        m = self.corps.contentsMargins()
        return self._gabarit.layout().minimumSize().width() + m.left() + m.right() + 4 + 12 + 4

    def reconstruire(self, geler=False):
        """geler=True après une suppression : la ligne supprimée reste grisée à sa place (la suivante ne remonte
        pas sous le curseur) jusqu'à ce que la souris quitte la liste ou que la vue soit rouverte."""
        self.liste.definir([(e["id"], None) for e in self.coffre.entrees()], geler=geler)

    def ouvrir_edition(self, ident):
        if self.coffre.libelle(ident) is None:
            return                   # entrée supprimée entre-temps : rien à éditer
        self.edite = ident
        self.q_valeur.setText(f"Valeur pour « {self.coffre.libelle(ident)} » :")
        self.champ.clear()
        self.edition.show()
        self.champ.setFocus()

    def fermer_edition(self):
        self.edite = None
        self.champ.clear()
        self.edition.hide()

    def garder(self):
        if self.edite is None:
            return
        try:
            durable = self.coffre.definir_valeur(self.edite, self.champ.text())
        except ErreurCoffre as e:
            self.champ.clear()
            self.dire(str(e), "danger_txt")
            return
        self.fermer_edition()
        self.reconstruire()
        self.dire("Valeur gardée par Windows (Gestionnaire d'identification)." if durable else
                  "Gestionnaire d'identification indisponible : valeur gardée pour cette session seulement.",
                  "ok_txt" if durable else "att_txt")

    def ajouter(self):
        try:
            ident = self.coffre.ajouter(self.e_nouveau.text())
        except ErreurCoffre as e:
            self.dire(str(e), "danger_txt")
            return
        self.e_nouveau.clear()
        self.reconstruire()
        self.ouvrir_edition(ident)
        self.dire("Entrée ajoutée : colle sa valeur.", "doux")

    def dire(self, t, role="doux"):
        if self.message.role != role:
            self.message.definir_role(role)
        self.message.setText(t)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.fermer_edition()        # pas de valeur à moitié collée qui reste dans le champ


class VueCoffre(Vue):
    periode_s = 0                    # aucune lecture périodique : tout part d'un geste

    def __init__(self, acces, horloge, coffre=None, parent=None):
        super().__init__(acces, horloge, parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.grille = cartes.Grille()
        self.jeton = CarteJetonDevis(acces)
        self.coffre = CarteCoffre(coffre if coffre is not None else Coffre())
        self.jeton.setMinimumWidth(JETON_LARGEUR_MIN)
        self.disposition = None
        self._disposer("cote")
        lay.addWidget(self.grille, 1)
        self._etiquettes = suivre_etiquettes(self, (self.jeton, self.coffre))
        theme.coller(self, lambda *_a: QTimer.singleShot(0, self.verifier_disposition))
        self.statut = ("Jeton du devis et coffre : rien n'est lu sans ton geste.", "doux")

    def _disposer(self, d):
        """« cote » : jeton à gauche, coffre à droite ; « dessus » (fenêtre étroite) : jeton au-dessus, coffre en
        dessous sur toute la largeur. Les boutons du coffre restent ainsi toujours dans leur carte."""
        if d == self.disposition:
            return
        self.disposition = d
        gl = self.grille.grille
        for w in (self.jeton, self.coffre):
            gl.removeWidget(w)
        for i in range(3):
            gl.setColumnStretch(i, 0)
            gl.setRowStretch(i, 0)
        if d == "cote":
            self.grille.ajouter(self.jeton, 0, 0)
            self.grille.ajouter(self.coffre, 0, 1)
            gl.setColumnStretch(0, 2)
            gl.setColumnStretch(1, 3)
            gl.setRowStretch(0, 1)
        else:
            self.grille.ajouter(self.jeton, 0, 0)
            self.grille.ajouter(self.coffre, 1, 0)
            gl.setColumnStretch(0, 1)
            gl.setRowStretch(1, 1)

    def annuler_confirmation(self):
        """Échap : annule la confirmation de suppression en cours dans le coffre ; True si une l'était (C5)."""
        fait = False
        for ligne in self.coffre.findChildren(LigneCoffre):
            if ligne.confirmation:
                ligne.annuler()
                fait = True
        return fait

    def largeur_cote(self):
        """Largeur sous laquelle les deux cartes ne tiennent plus côte à côte (le coffre demande la largeur de ses
        lignes : boutons à largeur fixe + libellé ; sa liste défile, Qt ne la compte donc pas d'elle-même).
        Les cartes ont les proportions 2 / 3 : chacune doit avoir sa largeur minimale."""
        m = self.grille.grille.contentsMargins()
        utile = max(JETON_LARGEUR_MIN * 5 / 2, self.coffre.largeur_lignes() * 5 / 3)
        return int(utile + theme.m("grille_gap") + m.left() + m.right()) + 1

    def verifier_disposition(self, *_a):
        self._disposer("cote" if self.width() >= self.largeur_cote() else "dessus")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.verifier_disposition()

    def showEvent(self, e):
        super().showEvent(e)
        self.verifier_disposition()


# ================================================================== vue Maintenance (J22 lot B)
def lire_actions(d):
    """« actions_root » de /v3/systeme -> dict normalisé, ou None si le relais ne l'envoie pas (ancien relais).
    Contrat réel du relais (tension_servs/monitoring_v4_systeme.py, ActionsRoot.etat(), correction C2) :
    {"installe", "conforme", "message", "maj_en_cours", "arret_en_attente",
     "maj": {"en_cours", "debut", "fin", "code", "etape", "redemarrage_requis"} | null,
     "dernier_journal": [lignes], "actions": {"maj" | "redemarrer" | "eteindre": {"permis", "raison"}}}.
    Le relais est la SEULE source du droit d'agir (actions.*.permis / raison) ; l'appli ne le recalcule que pour un
    relais qui n'envoie pas encore « actions »."""
    a = (d or {}).get("actions_root")
    if not isinstance(a, dict):
        return None
    maj = a.get("maj") if isinstance(a.get("maj"), dict) else None
    permis = None
    if isinstance(a.get("actions"), dict):
        permis = {}
        for cle in ACTIONS:
            x = a["actions"].get(cle)
            if isinstance(x, dict):
                permis[cle] = {"permis": x.get("permis") is True, "raison": str(x.get("raison") or "")}
    code = (maj or {}).get("code")
    return {"installe": a.get("installe") is True, "conforme": a.get("conforme") is not False,
            "maj_en_cours": bool(a.get("maj_en_cours")), "arret_en_attente": bool(a.get("arret_en_attente")),
            "raison": str(a.get("message") or ""), "journal": journal_de(a.get("dernier_journal")),
            "journal_info": info_journal(maj),
            "echec": bool(maj and not a.get("maj_en_cours") and code_entier(code) and code != 0),
            "permis": permis,
            # J23 (lot S) : vérification (apt-get update seul) : en cours (None si le relais ne le dit pas) et son
            # dernier résultat {"en_cours", "debut", "fin", "code", "etape"} | None (même forme que « maj »)
            "verif_en_cours": a["verifier_en_cours"] if isinstance(a.get("verifier_en_cours"), bool) else None,
            "verif": a.get("verifier") if isinstance(a.get("verifier"), dict) else None}


def code_entier(c):
    return isinstance(c, int) and not isinstance(c, bool)


def journal_de(j):
    """Texte du journal (liste de lignes, contrat du relais ; une chaîne est aussi lue) ; dernières JOURNAL_LIGNES
    lignes, chacune coupée à JOURNAL_LARGEUR caractères (une réponse géante ne gèle pas la vue)."""
    if isinstance(j, str):
        lignes = j.splitlines()
    elif isinstance(j, list):
        lignes = [str(x) for x in j if isinstance(x, (str, int, float))]
    else:
        return ""
    lignes = lignes[-JOURNAL_LIGNES:]
    return "\n".join(l if len(l) <= JOURNAL_LARGEUR else l[:JOURNAL_LARGEUR - 1] + "…" for l in lignes)


def info_journal(maj):
    """« commencée 18:22 · finie 18:25 · échec (code 100) · apt-get update en erreur » depuis la partie « maj » du
    relais ({"en_cours", "debut", "fin", "code", "etape"}) ; "" sinon."""
    if not isinstance(maj, dict):
        return ""
    m = []
    if maj.get("debut"):
        m.append(f"commencée {heure_courte(maj.get('debut'))}")
    if maj.get("fin"):
        m.append(f"finie {heure_courte(maj.get('fin'))}")
    c = maj.get("code")
    etape = str(maj.get("etape") or "").strip()[:80]
    if maj.get("en_cours"):
        m.append("en cours" + (f" : {etape}" if etape else ""))
    elif code_entier(c):
        m.append("réussie" if c == 0 else f"échec (code {c})")
        if c != 0 and etape:
            m.append(etape)
    elif etape:
        m.append(etape)                  # « interrompue (unité arrêtée sans résultat) », « lancement impossible »
    return " · ".join(m)


def raison_action(actions, action, en_ligne=True):
    """None si l'action peut servir, sinon pourquoi (règle 7). Source : actions.<action>.permis / raison du relais."""
    if not en_ligne:
        return "Serveur injoignable pour l'instant."
    if actions is None:
        return "Le relais ne propose pas encore ces actions (relais à mettre à jour)."
    if action == "verifier" and (actions.get("permis") is None or "verifier" not in actions["permis"]):
        # J23 : relais ou programme root sans le mot « verifier » (routes absentes : 404 / 503)
        return ("Le programme root du serveur ne connaît pas encore « verifier » : à réinstaller "
                "(jalons/J23_lancer_claude/installer_root.md).")
    p = (actions.get("permis") or {}).get(action) if actions.get("permis") is not None else None
    if actions.get("permis") is not None:
        if p is not None and p["permis"]:
            return None
        r = (p or {}).get("raison") or "action refusée par le relais"
    else:                                # relais sans « actions » : même règle que lui (installé, conforme, libre)
        if actions["installe"] and actions["conforme"] and not actions["maj_en_cours"]:
            return None
        r = actions["raison"]
    if not actions["installe"]:
        return "Programme root pas installé sur le serveur : une commande sudo à taper une fois (installer_root.md)."
    if not actions["conforme"]:
        return "Programme root différent de la copie relue par Louis : à réinstaller (installer_root.md)."
    if actions["maj_en_cours"]:
        return "Mise à jour des paquets en cours : attendre qu'elle soit finie."
    return (r[:1].upper() + r[1:] + ("" if r.endswith(".") else ".")) if r else "Action refusée par le relais."


class VueMaintenance(Vue):
    """Mise à jour des paquets · Alimentation (Redémarrer, Éteindre). Confirmation dans une place réservée (règle 6)."""
    periode_s = PERIODE_MAINT_S

    def __init__(self, acces, horloge, parent=None, maintenant=time.time):
        super().__init__(acces, horloge, parent)
        self.maintenant = maintenant
        self.rep = None
        self.actions = None
        self.en_ligne = False           # dernière lecture de /v3/systeme réussie
        self.armee = None               # action dont la confirmation est ouverte (une seule à la fois)
        self.suivi = None               # {"action", "t", "injoignable": bool} après un 202 (règle 8)
        self.message = ("", "doux")
        # J23 : « Vérifier maintenant » (apt-get update seul), suivi à part de la mise à jour et de l'alimentation
        self.suivi_verif = None         # {"t": heure du clic} après un 202, jusqu'à des listes plus neuves que le clic
        self.verif_refus = None         # raison après un 404 / 503 (programme root sans « verifier ») : bouton grisé
        self.message_verif = ("", "doux")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille()
        # ---- mise à jour des paquets
        self.c_paquets = cartes.CarteChiffre("Mises à jour", "paquets du serveur")
        # C5 : textes longs (raison du grisé…) sur plusieurs lignes dans une place réservée (hauteur fixe) : jamais
        # coupés par « … » à 960 px, et rien ne bouge quand ils changent
        self.t_paq_vu = ligne_doux()
        self.t_paq_raison = TexteBorne(LIGNES_RAISON, "doux", 12.5)
        self.c_paquets.corps.addWidget(self.t_paq_vu)
        self.c_paquets.corps.addWidget(self.t_paq_raison)
        l1 = QHBoxLayout()
        l1.setSpacing(10)
        self.b_maj = BoutonFixe("Mettre à jour", ("Mettre à jour (888 paquets)", "Mise à jour en cours…"), "primaire")
        self.b_maj.clicked.connect(lambda: self.armer("maj"))
        l1.addWidget(self.b_maj)
        self.b_verifier = BoutonFixe("Vérifier maintenant", ("Vérifier maintenant", "Vérification…"))
        self.b_verifier.clicked.connect(self.verifier)
        l1.addWidget(self.b_verifier)
        l1.addStretch(1)
        self.c_paquets.corps.addLayout(l1)
        self.t_verif = TexteBorne(2, "doux", 12.5)      # J23 : état de la vérification (place réservée)
        self.c_paquets.corps.addWidget(self.t_verif)
        self.conf_maj = self._zone_confirmation("maj")
        self.c_paquets.corps.addWidget(self.conf_maj)
        self.c_paquets.corps.addWidget(cartes.Texte("Journal de la dernière mise à jour", "titre_carte", 13, 600))
        self.t_journal_info = TexteBorne(2, "doux", 12.5)
        self.c_paquets.corps.addWidget(self.t_journal_info)
        self.journal = QPlainTextEdit()
        self.journal.setReadOnly(True)
        self.journal.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.journal.setPlaceholderText("Aucun journal pour l'instant.")
        self.journal.setMaximumBlockCount(JOURNAL_LIGNES)
        self.c_paquets.corps.addWidget(self.journal, 1)
        # ---- alimentation
        self.c_alim = cartes.Carte("Alimentation", "serveur")
        t = self.t_alim_intro = TexteBorne(LIGNES_INTRO_ALIM, "doux", 12.5)
        t.setText("Redémarrer ou éteindre le PC serveur. Les sites sont d'abord marqués « relance » (coupure voulue, "
                  "pas une panne). Éteint, il se rallume à la main.")
        self.c_alim.corps.addWidget(t)
        self.t_redemarrage = TexteBorne(2, "doux", 12.5)
        self.c_alim.corps.addWidget(self.t_redemarrage)
        l2 = QHBoxLayout()
        l2.setSpacing(10)
        self.b_redemarrer = BoutonFixe("Redémarrer", ("Redémarrer",))
        self.b_eteindre = BoutonFixe("Éteindre", ("Éteindre",), "danger")
        self.b_redemarrer.clicked.connect(lambda: self.armer("redemarrer"))
        self.b_eteindre.clicked.connect(lambda: self.armer("eteindre"))
        l2.addWidget(self.b_redemarrer)
        l2.addWidget(self.b_eteindre)
        l2.addStretch(1)
        self.c_alim.corps.addLayout(l2)
        self.conf_alim = self._zone_confirmation("alim")
        self.c_alim.corps.addWidget(self.conf_alim)
        self.t_alim_etat = TexteBorne(LIGNES_RAISON, "doux", 12.5)
        self.c_alim.corps.addWidget(self.t_alim_etat)
        self.c_alim.corps.addStretch(1)
        g.ajouter(self.c_paquets, 0, 0)
        g.ajouter(self.c_alim, 0, 1)
        g.grille.setColumnStretch(0, 3)
        g.grille.setColumnStretch(1, 2)
        g.grille.setRowStretch(0, 1)
        lay.addWidget(g)
        self._t_conf = QTimer(self)
        self._t_conf.setSingleShot(True)
        self._t_conf.timeout.connect(self.annuler_confirmation)
        theme.coller(self, self._theme)
        self._theme()
        self._montrer()

    def _zone_confirmation(self, quoi):
        """Place réservée (hauteur fixe) : question + « Confirmer » + « Annuler », cachés hors confirmation."""
        z = QWidget()
        z.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        v = QVBoxLayout(z)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        z.question = TexteBorne(LIGNES_QUESTION, "att_txt", 12.5, 600)
        v.addWidget(z.question)
        h = QHBoxLayout()
        h.setSpacing(10)
        z.b_confirmer = BoutonFixe("Confirmer", ("Confirmer",), "danger")
        z.b_annuler = BoutonFixe("Annuler", ("Annuler",))
        z.b_confirmer.clicked.connect(self.confirmer)
        z.b_annuler.clicked.connect(self.annuler_confirmation)
        h.addWidget(z.b_confirmer)
        h.addWidget(z.b_annuler)
        h.addStretch(1)
        v.addLayout(h)
        for b in (z.b_confirmer, z.b_annuler):
            b.setVisible(False)
        for b in (z.b_confirmer, z.b_annuler):
            sp = b.sizePolicy()
            sp.setRetainSizeWhenHidden(True)
            b.setSizePolicy(sp)
        return z

    def _theme(self, *_a):
        fm = QFontMetrics(theme.police("mono", 12, 500))
        self.journal.setFont(theme.police("mono", 12, 500))
        self.journal.setMinimumHeight(6 * fm.lineSpacing() + 12)
        for z in (self.conf_maj, self.conf_alim):
            z.setFixedHeight(z.question.height() + 6 + theme.m("bouton_h") + 4)

    # ---- lecture
    def lire(self):
        return self.acces.lire("/v3/systeme", lambda c, d, e: self.recu(*en_dict(c, d, e)), cle="systeme_maint")

    def _rythme(self):
        """5 s tant qu'une action est suivie ou qu'une mise à jour tourne, 60 s sinon (vue affichée seulement)."""
        voulu = PERIODE_SUIVI_S if (self.suivi or self.suivi_verif or (self.actions or {}).get("maj_en_cours")
                                    or (self.actions or {}).get("verif_en_cours")) else PERIODE_MAINT_S
        if self._minuteur.isActive() and self._minuteur.interval() != int(voulu * 1000):
            self._minuteur.setInterval(int(voulu * 1000))

    def recu(self, code, d):
        if code != 200 or not isinstance(d.get("resume"), dict):
            self.en_ligne = False
            if self.suivi is not None:
                self.suivi["injoignable"] = True
            err = d.get("erreur") or f"Réponse illisible ({code})."
            self.dire(f"Lecture impossible : {err}", "danger_txt" if self.suivi is None else "att_txt")
            self._montrer()
            self._rythme()
            return
        self.en_ligne = True
        self.rep = d = borner(d)
        self.actions = lire_actions(d)
        if self.suivi is not None and self.suivi["action"] in ("redemarrer", "eteindre") and self.suivi["injoignable"]:
            revenu = datetime.fromtimestamp(self.maintenant()).strftime("%H:%M")
            self.message = (f"Serveur revenu à {revenu}.", "ok_txt")
            self.suivi = None
        elif self.suivi is not None and self.suivi["action"] == "maj" and not (self.actions or {}).get("maj_en_cours") \
                and self.maintenant() - self.suivi["t"] > 2 * PERIODE_SUIVI_S:
            self.message = ("Mise à jour finie : voir le journal.", "ok_txt")
            self.suivi = None
        self._suivre_verif(d.get("majsys"))
        self.dire(f"Entretien · relevé à {heure_courte(d.get('heure'))}", "doux")
        self._montrer()
        self._rythme()

    # ---- gestes (règle 6)
    def armer(self, action):
        if self.armee is not None or raison_action(self.actions, action, self.en_ligne) is not None \
                or self.acces.en_vol("systeme_action"):
            return
        self.armee = action
        self.message = ("", "doux")
        self._t_conf.start(CONFIRMATION_S * 1000)
        self._montrer()

    def annuler_confirmation(self):
        if self.armee is None:
            return False
        self.armee = None
        self._t_conf.stop()
        self._montrer()
        return True

    def confirmer(self):
        action = self.armee
        if action is None:
            return
        self.armee = None
        self._t_conf.stop()
        if self.acces.envoyer(f"/v3/systeme/{action}", {"confirme": True},
                              lambda c, d, e: self._action_recue(action, *en_dict(c, d, e)),
                              cle="systeme_action") is None:
            self.message = ("Une demande est déjà en cours.", "att_txt")
        else:
            self.message = ("Demande envoyée…", "doux")
        self._montrer()

    def _action_recue(self, action, code, d):
        h = datetime.fromtimestamp(self.maintenant()).strftime("%H:%M")
        if code in (200, 202):
            self.suivi = {"action": action, "t": self.maintenant(), "injoignable": False}
            fin = {"maj": " : journal ci-dessous.",
                   "redemarrer": " : en attente du retour du serveur…",
                   "eteindre": " : le serveur va s'éteindre."}[action]
            self.message = (f"{ACTIONS[action][2]} à {h}{fin}", "ok_txt")
            if action == "maj" and self.actions is not None:
                self.actions["maj_en_cours"] = True
        elif code == 409:
            self.message = (d.get("erreur") or "Déjà en cours.", "att_txt")
        elif code == 503:
            self.message = (d.get("erreur") or "Programme root absent sur le serveur.", "danger_txt")
        else:
            self.message = (d.get("erreur") or f"Demande refusée ({code}).", "danger_txt")
        self._montrer()
        self._rythme()
        if self.suivi is not None and self.isVisible() and self.lire() is not None:
            self.t_demande = self.horloge()      # état relu tout de suite (mise à jour en cours…)

    # ---- J23 : « Vérifier maintenant » (un clic = une demande ; aucune confirmation : rien n'est installé)
    def verifier(self):
        if self._raison_verif() is not None or self.suivi_verif is not None or self.armee is not None \
                or self.acces.en_vol("systeme_action"):
            return None
        n = self.acces.envoyer("/v3/systeme/verifier", {"confirme": True},
                               lambda c, d, e: self._verif_recue(*en_dict(c, d, e)), cle="systeme_action")
        if n is not None:
            self.message_verif = ("Vérification demandée…", "doux")
        self._montrer()
        return n

    def _raison_verif(self):
        return self.verif_refus or raison_action(self.actions, "verifier", self.en_ligne)

    def _verif_recue(self, code, d):
        h = datetime.fromtimestamp(self.maintenant()).strftime("%H:%M")
        if code in (200, 202):
            # « fin » de la vérification vue AVANT le clic : la suivante est reconnue à sa fin NOUVELLE (les heures du
            # serveur ne sont jamais comparées à celle du PC)
            self.suivi_verif = {"t": self.maintenant(), "fin_avant": ((self.actions or {}).get("verif") or {}).get("fin")}
            self.message_verif = (f"Vérification lancée à {h} : lecture de la liste des paquets…", "doux")
        elif code in (404, 503):
            self.verif_refus = (f"Le serveur refuse « verifier » ({code}) : programme root ou relais à mettre à jour "
                                "(jalons/J23_lancer_claude/installer_root.md).")
            self.message_verif = ("", "doux")
        elif code == 409:
            self.message_verif = (d.get("erreur") or "Une autre action tourne déjà sur le serveur.", "att_txt")
        else:
            self.message_verif = (d.get("erreur") or f"Demande refusée ({code}).", "danger_txt")
        self._montrer()
        self._rythme()
        if self.suivi_verif is not None and self.isVisible() and self.lire() is not None:
            self.t_demande = self.horloge()

    def _suivre_verif(self, m):
        """Fin du suivi (relecture de lot S) : le bloc « verifier » du relais a une « fin » NOUVELLE (différente de
        celle vue avant le clic) et la vérification n'est plus en cours ; le nombre de paquets est alors celui de la
        même réponse (le relais relit majsys après la fin, « actions_root » lu avant « majsys »). La date des listes,
        elle, change dès le DÉBUT d'apt-get update : elle ne prouve pas la fin. Rien après VERIF_MAX_S : message.
        Toujours un message (R3)."""
        sv = self.suivi_verif
        if sv is None:
            return
        ecoule = self.maintenant() - sv["t"]
        a = self.actions or {}
        v = a.get("verif") or {}
        h = datetime.fromtimestamp(self.maintenant()).strftime("%H:%M")
        finie = bool(v.get("fin")) and v.get("fin") != sv["fin_avant"] and not v.get("en_cours") \
            and a.get("verif_en_cours") is not True
        if finie:
            c = v.get("code")
            if code_entier(c) and c != 0:
                etape = str(v.get("etape") or "").strip()[:80]
                self.message_verif = (f"Vérification en échec à {h} (code {c})" + (f" : {etape}" if etape else "")
                                      + ".", "danger_txt")
            else:
                nb = (m or {}).get("nb")
                n = pluriel(nb, "paquet à mettre à jour", "paquets à mettre à jour") if isinstance(nb, int) else \
                    "nombre illisible"
                self.message_verif = (f"Vérifié à {h} : {n}.", "ok_txt")
            self.suivi_verif = None
        elif ecoule > VERIF_MAX_S:
            self.message_verif = ("Vérification toujours pas finie après 10 min : voir le journal.", "att_txt")
            self.suivi_verif = None

    def hideEvent(self, e):
        self.annuler_confirmation()      # quitter la vue oublie la confirmation
        self.verif_refus = None          # J23 : revenir sur la vue redonne sa chance au bouton (relais mis à jour)
        super().hideEvent(e)

    # ---- affichage
    def _montrer(self):
        m = (self.rep or {}).get("majsys")
        a = self.actions
        en_vol = self.acces.en_vol("systeme_action")
        nb = m.get("nb") if isinstance(m, dict) else None
        if isinstance(m, dict):
            self.c_paquets.definir(*chiffre_paquets(m))        # J23 (R5) : jamais « 0 » sans sa fraîcheur
        else:
            self.c_paquets.definir("?", "", "lecture en cours" if self.rep is None else "nombre inconnu", None)
        vu = (f"{fraicheur_txt(m)} · mise à jour le {date_txt(m.get('derniere_maj'))[:5]}"    # R5 ; tient à 904 px (C5)
              if isinstance(m, dict) else "")
        if self.t_paq_vu.text() != vu:
            self.t_paq_vu.setText(vu)
            self.t_paq_vu.setToolTip(vu)
        occupe = bool(a and a["maj_en_cours"])
        r_maj = raison_action(a, "maj", self.en_ligne) if not occupe else None
        self.t_paq_raison.setText(r_maj or ("Mise à jour en cours sur le serveur…" if occupe else
                                            "Installe toutes les mises à jour (non interactif) ; journal ci-dessous."))
        texte = "Mise à jour en cours…" if occupe else f"Mettre à jour ({pluriel(nb, 'paquet')})" \
            if isinstance(nb, int) and not (nb == 0 and a_verifier(m)) else "Mettre à jour"   # J23 (R5) : pas de « (0 paquet) » douteux
        if self.b_maj.texte != texte:
            self.b_maj.definir_texte(texte)
        actif = r_maj is None and not occupe and self.armee is None and not en_vol
        poser_bouton(self.b_maj, actif, "primaire", r_maj or ("Une confirmation est ouverte." if self.armee else
                                                              "Lancer la mise à jour (confirmation demandée)."))
        j = (a or {}).get("journal") or ""
        if self.journal.toPlainText() != j:
            bas = self.journal.verticalScrollBar().value() >= self.journal.verticalScrollBar().maximum() - 2
            self.journal.setPlainText(j)
            if bas:
                self.journal.verticalScrollBar().setValue(self.journal.verticalScrollBar().maximum())
        # J23 : « Vérifier maintenant »
        r_v = self._raison_verif()
        occupe_v = self.suivi_verif is not None or bool((a or {}).get("verif_en_cours"))
        tv = "Vérification…" if occupe_v else "Vérifier maintenant"
        if self.b_verifier.texte != tv:
            self.b_verifier.definir_texte(tv)
        poser_bouton(self.b_verifier, r_v is None and not occupe_v and not occupe and self.armee is None and not en_vol,
                     "", r_v or ("Vérification en cours sur le serveur." if occupe_v else
                                 "Une confirmation est ouverte." if self.armee else
                                 "Relire la liste des paquets disponibles (apt-get update seul, rien n'est installé)."))
        t, role = self.message_verif
        info_v = info_journal((a or {}).get("verif"))          # R3 : dernier résultat de la vérification
        if not t and occupe_v:
            t, role = "Vérification en cours : " + (info_v or "lecture de la liste des paquets…"), "doux"
        elif not t and r_v:
            t, role = r_v, "doux"
        elif not t and info_v:
            c = ((a or {}).get("verif") or {}).get("code")
            t, role = "Dernière vérification : " + info_v, "danger_txt" if code_entier(c) and c != 0 else "doux"
        elif not t:
            t, role = "Relit la liste des paquets disponibles sur le serveur (rien n'est installé).", "discret"
        if self.t_verif.text() != t:
            self.t_verif.setText(t)
        self.t_verif.definir_role(role)
        ji = (a or {}).get("journal_info") or ("" if a is not None else "Journal indisponible sur ce relais.")
        if self.t_journal_info.text() != ji:
            self.t_journal_info.setText(ji)
            self.t_journal_info.setToolTip(ji)
        self.t_journal_info.definir_role("danger_txt" if (a or {}).get("echec") else "doux")
        # alimentation
        red = ((m or {}).get("redemarrage") or {}) if isinstance(m, dict) else {}
        rt = "Redémarrage requis par une mise à jour." if red.get("requis") else \
            ("Aucun redémarrage requis." if isinstance(m, dict) else "")
        self.t_redemarrage.setText(rt)
        self.t_redemarrage.definir_role("att_txt" if red.get("requis") else "doux")
        for action, b, genre in (("redemarrer", self.b_redemarrer, ""), ("eteindre", self.b_eteindre, "danger")):
            r = raison_action(a, action, self.en_ligne)
            poser_bouton(b, r is None and self.armee is None and not en_vol and self.suivi is None, genre,
                         r or ("Une confirmation est ouverte." if self.armee else
                               ("Une demande est en cours de suivi." if self.suivi else
                                ACTIONS[action][0] + " (confirmation demandée).")))
        # confirmation (place réservée)
        for z, quoi in ((self.conf_maj, ("maj",)), (self.conf_alim, ("redemarrer", "eteindre"))):
            ouvert = self.armee in quoi
            z.question.setText(ACTIONS[self.armee][1] if ouvert else
                               "Une confirmation est demandée avant de lancer l'action.")
            z.question.definir_role("att_txt" if ouvert else "discret")
            for w in (z.b_confirmer, z.b_annuler):
                if w.isHidden() == ouvert:
                    w.setVisible(ouvert)
        # état de l'alimentation
        t, role = self.message
        if not t:
            r = raison_action(a, "redemarrer", self.en_ligne)
            t, role = (r, "doux") if r else ("Prêt : programme root installé.", "doux")
        elif self.suivi is not None and self.suivi["action"] in ("redemarrer", "eteindre") and self.suivi["injoignable"]:
            t += " Serveur injoignable pour l'instant (normal pendant le redémarrage)."
        self.t_alim_etat.setText(t)
        self.t_alim_etat.definir_role(role)


def poser_bouton(b, actif, genre, bulle):
    """Bouton à place et largeur fixes : actif / inactif (neutre), raison en infobulle (règle 7)."""
    voulu = genre if actif else ""
    if (b.property("genre") or "") != voulu:
        b.setProperty("genre", voulu)
        b.definir_texte(b.texte)
    if b.isEnabled() != actif:
        b.setEnabled(actif)
    if b.toolTip() != bulle:
        b.setToolTip(bulle)


# ================================================================== page
VUES = (("etat", "État"), ("latence", "Latence"), ("applis", "Applis"), ("coffre", "Coffre"),
        ("maintenance", "Entretien"))


class PageSysteme(QWidget):
    """Onglet Système : 4 vues, sous-menu dans l'en-tête (`droite`), une seule vue montrée."""

    def __init__(self, etat=None, conf=None, acces=None, coffre=None, horloge=time.monotonic, parent=None):
        super().__init__(parent)
        self.acces = acces if acces is not None else Acces(conf_de(conf if conf is not None else {}), self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        self.statut = TexteStatut("", droite=False)
        o.addWidget(self.statut, 1)
        lay.addWidget(self.outils)
        self.vues = {"etat": VueEtat(self.acces, horloge), "latence": VueLatence(self.acces, horloge),
                     "applis": VueApplis(self.acces, horloge), "coffre": VueCoffre(self.acces, horloge, coffre),
                     "maintenance": VueMaintenance(self.acces, horloge)}
        self.vues["etat"].aller.connect(self.montrer)
        for cle, v in self.vues.items():
            v.statut_change.connect(lambda c=cle: self._statut(c))
            if cle != "etat":
                v.hide()
            lay.addWidget(v, 1)
        self.droite = QWidget()
        self.droite.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ld = QHBoxLayout(self.droite)
        ld.setContentsMargins(0, 0, theme.m("page_cote"), 0)
        self.sous = SousOnglets(VUES)
        self.sous.change.connect(self.montrer)
        ld.addWidget(self.sous)
        theme.coller(self, self._theme)
        self._theme()
        self._statut("etat")

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))

    def vue(self):
        return self.sous.courant

    def annuler_confirmation(self):
        """Échap (protocole du socle, ui.cadre.Cadre.keyPressEvent) : la vue affichée annule sa confirmation en
        cours (aujourd'hui : Supprimer du Coffre) ; True si quelque chose a été annulé (C5, 🟡 1)."""
        v = self.vues.get(self.sous.courant)
        return bool(v is not None and hasattr(v, "annuler_confirmation") and v.annuler_confirmation())

    def montrer(self, cle):
        if self.sous.courant != cle:
            self.sous.choisir(cle)                   # le sous-menu rappelle montrer
            return
        for c, v in self.vues.items():
            if c != cle:
                v.hide()
        self.vues[cle].show()
        self._statut(cle)

    def filtrer(self, filtre):
        """{"vue": "etat" | "latence" | "applis" | "coffre" | "maintenance"} (navigation depuis un autre onglet)."""
        v = (filtre or {}).get("vue")
        if v in self.vues:
            self.montrer(v)

    def _statut(self, cle):
        if cle != self.sous.courant:
            return
        t, r = self.vues[cle].statut
        self.statut.definir_role(r)
        if self.statut.text() != t:
            self.statut.setText(t or "Lecture…")
