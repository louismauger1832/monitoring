"""Onglet Sites de Monitoring 3.0 (J4 lot A1, 24/12/2026) : état des 4 sites, actions en 2 clics, programmation,
logs de connexions par site, incidents et historique des pannes.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoins 4, 13, 27 ; plan § B.4) : voir d'un coup d'œil si devis, site familial, Orbit et cloud
  répondent (pastille, temps de réponse) ; « avoir le choix de l'allumer ou l'éteindre maintenant, de faire un
  allumage / éteignage programmé, à peu près tout » (Allumer, Éteindre durable, Pause avec ou sans durée, Reprise,
  Relancer) ; programmer (horaires réguliers ou une fois à une heure précise) ; « dans l'onglet Sites un onglet Logs,
  on choisit le site pour voir l'historique des connexions » ; les incidents et pannes passés.
  Ce qui ne doit jamais arriver : un double-clic qui éteint un site ; une action envoyée au mauvais site (ligne qui
  bouge sous la souris) ; un refus du relais maquillé ; une fenêtre figée par le réseau ; des données dépensées pour
  un sous-onglet que Louis ne regarde pas.
  Règles toujours vraies :
    1. Le réseau ne passe JAMAIS dans le fil de l'interface : demandes par LE client commun (requetes.Acces), au plus
       une en vol par sorte (clé) ; l'état des sites vient du flux (etat.Etat, seule source), la page ne fait que lire.
    2. Rien ne bouge sous la souris : 4 lignes dans un ordre FIXE (devis, site familial, Orbit, cloud), jamais
       triées ; 5 boutons d'action toujours présents, à la même place, de largeur fixe (grisés quand l'action n'a pas
       de sens, avec la raison en infobulle) ; la ligne de confirmation a sa hauteur réservée.
    3. Deux clics À DEUX ENDROITS (même disposition que Processus) : le bouton cliqué devient « Annuler » au même
       endroit, les 4 autres sont grisés, et « Confirmer … » apparaît sur la ligne du dessous. Un double-clic tombe
       donc sur « Annuler » : 0 action envoyée (aucun délai ajouté : c'est la disposition qui protège). La
       confirmation s'annule si le site choisi change, si l'onglet est quitté ou au bout de CONFIRMATION_S. Même
       règle pour « Supprimer » une tâche programmée.
    4. Un refus du relais (400 / 403 / 404 / 409) est montré tel que le relais le donne ; le résultat du gardien
       (dernieres_actions du flux, par id_action) est montré quand il arrive.
    5. On ne demande rien quand l'onglet ou le sous-onglet n'est pas affiché (minuteur arrêté sur hideEvent).
  Architecture retenue : liste DESSINÉE (ui.listes.Tableau) + fiche à droite avec les boutons, comme Processus
  (comparé à : boutons dans chaque ligne, rejeté car 20 boutons à rendre immobiles et une confirmation qui pousserait
  la ligne suivante ; menu contextuel, rejeté car le 2e clic d'un double-clic tombe sur une entrée du menu).
  Sous-onglets : Sites · Programmation · Logs · Incidents (ui.cartes.SousOnglets), une seule vue montrée à la fois.
  Logs refaits au J22 (Louis, 01/01/2027 : « les logs, ils sont pas beaux ») : même langage que la Vue d'ensemble.
    En haut le choix du site et de la période (une ligne) ; puis 4 cartes-chiffres (connexions, appareils,
    réponses en erreur, temps de réponse médian) ; puis la liste, réduite à ce qui se lit (heure, appareil, page,
    code coloré avec son sens en infobulle, durée ; méthode seulement si ce n'est pas GET ; propriétaire en
    infobulle et dans la carte Appareils) et, si la période couvre plusieurs jours, un intitulé par jour
    (« Aujourd'hui · 12 connexions ») qui ne se choisit pas (filtre page_processus.SauterIntitules sur le
    Tableau commun) ; à droite, les appareils avec leur part des connexions. Rien n'est demandé de plus au
    relais (même /v3/logs).
Navigation : filtrer({"site": id} | {"service": nom}) depuis la Vue d'ensemble ; filtrer({"vue": "logs"}) depuis Tailscale.
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import re
import time
from datetime import datetime, timedelta
from urllib.parse import quote

from PySide6.QtCore import QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

from .page_processus import conf_de, fenetre_reduite, heure_txt
from .requetes import DELAI_ORDRE_S, Acces, en_dict
from .ui import cartes, theme
from .ui.cartes import SousOnglets, TexteStatut
from .ui.listes import CONFIRMATION_S, Colonne, Tableau
from .ui.theme import duree_txt, nombre, pluriel

# ================================================================================================ constantes
ORDRE_SITES = ("devis", "site", "orbit", "cloud")       # ids de /v3/site (« site » = site familial) : ordre FIXE
NOMS = {"devis": "Devis", "site": "Site familial", "orbit": "Orbit", "cloud": "Cloud"}
PASTILLE_DE = {"devis": "devis", "site": "famille", "orbit": "orbit", "cloud": "cloud"}   # clés de statut.json
SANS_PAUSE = ("cloud",)
RAISON_SANS_PAUSE = "Pas de pause pour le cloud (Nextcloud tourne en root) : utiliser Éteindre."
ACTIONS = (("allumer", "Allumer"), ("eteindre", "Éteindre"), ("pause", "Pause"), ("reprise", "Reprise"),
           ("relancer", "Relancer"))
LIGNES_ACTIONS = (("allumer", "eteindre", "relancer"), ("pause", "reprise"))
TEXTE_ACTION = dict(ACTIONS)
CONFIRMER = {"allumer": "Confirmer l'allumage", "eteindre": "Confirmer l'arrêt durable",
             "pause": "Confirmer la pause", "reprise": "Confirmer la reprise", "relancer": "Confirmer la relance"}
EXPLIQUE = {"allumer": "allumer {nom} (dégel, réactivation au démarrage, lancement)",
            "eteindre": "éteindre {nom} DURABLEMENT (il reste éteint après un redémarrage du PC)",
            "pause": "mettre {nom} en pause (gel : les gardiens ne le relancent pas)",
            "reprise": "reprendre {nom} (dégel)", "relancer": "relancer {nom} (arrêt puis démarrage)"}
SENS_TXT = {"on": "Allumer", "off": "Éteindre", "relancer": "Relancer", "pause": "Pause", "reprise": "Reprise"}
DUREES_PAUSE = (("30", "30 min"), ("60", "1 h"), ("120", "2 h"), ("480", "8 h"), ("0", "sans limite"))
DUREE_DEFAUT = "60"
GENRE_CONFIRMER = {"allumer": "primaire", "reprise": "primaire", "eteindre": "danger", "pause": "danger",
                   "relancer": "danger"}
LARGEUR_MIN_BOUTON = 84         # = largeur minimale d'un ui.cartes.Bouton qui n'est pas « danger »
TEXTES_BOUTON_EXTRA = ("Annuler", "Envoi…")
CLES_SITES = frozenset({"sites", "pastilles", "actions_en_cours", "dernieres_actions"})   # clés du flux lues
PASTILLE_TXT = {"normal": "normale", "eteint": "éteint", "modif": "travaux", "relance": "relance",
               "gardien": "un gardien agit"}
ANNONCES = {"modif": "Travaux annoncés", "relance": "Relance annoncée", "gardien": "Un gardien agit"}
VUES = (("etat", "Sites"), ("programmation", "Programmation"), ("logs", "Logs"), ("incidents", "Incidents"))
PERIODE_TIC_MS = 5000             # un seul minuteur ; chaque sous-onglet a sa période ci-dessous
PERIODE_PROG_S = 15
PERIODE_LOGS_S = 60
PERIODE_INCIDENTS_S = 60
LOGS_N = 500
PERIODES_LOGS = (("3600", "1 h"), ("86400", "24 h"), ("604800", "7 j"), ("2592000", "30 j"))
PERIODES_INCIDENTS = (("7", "7 j"), ("30", "30 j"), ("90", "90 j"))
JOURS = ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")
JOURS_COURTS = ("lu", "ma", "me", "je", "ve", "sa", "di")       # boutons du formulaire (infobulle = jour entier)
JOURS_LONGS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
ACTIONS_PROG = (("allumer", "Allumer"), ("eteindre", "Éteindre"), ("pause", "Pause"), ("relancer", "Relancer"))
R_HEURE = re.compile(r"^([01]?\d|2[0-3])[:hH]([0-5]\d)$")
R_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
BULLE_INCONNUE = ("(inconnue) : le site n'a reconnu aucune de ses pages à cette adresse (adresse tapée à la main, "
                  "robot, lien périmé) ; le devis n'écrit que le modèle de ses routes, jamais l'adresse réelle.")
BULLE_MASQUEE = ("(masquée) : la page peut contenir une donnée privée (nom de client, partage, fichier, jeton) ; "
                 "le relais la cache et n'en montre rien.")
CAUSES = {"panne": ("panne", "danger"), "arret_volontaire": ("voulu", "eteint"), "travaux": ("travaux", "attention"),
          "pc_eteint": ("PC éteint", "eteint")}
QUI = {"louis": ("Louis", "accent"), "claude": ("Claude", "accent"), "gardien": ("Gardien", "attention"),
       "programme": ("Programmé", "accent"), "relais": ("Relais", "doux")}
RESULTATS = {"ok": ("fait", "ok"), "echec": ("échec", "danger"), "en_cours": ("en cours", "attention"),
             "info": ("info", "doux"), "sautee": ("sautée", "attention"), "manquee": ("manquée", "danger")}


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def instant(iso):
    """Epoch d'une date ISO locale (« 2026-12-24T14:30:00 ») ou d'un epoch ; None si illisible."""
    if _num(iso):
        return float(iso)
    try:
        return datetime.fromisoformat(str(iso)[:19]).timestamp()
    except (TypeError, ValueError):
        return None


def heure_iso(iso, maintenant=None):
    t = instant(iso)
    return heure_txt(t, maintenant) if t else "—"


def proprietaire_txt(p):
    """Propriétaire lisible, jamais une adresse e-mail (coupé avant « @ »)."""
    p = str(p or "").strip()
    return (p.split("@", 1)[0].strip() if "@" in p else p) or "propriétaire inconnu"


# ================================================================================================ état d'un site
def pastille_de(donnees, sid, site=None):
    """Pastille du site : celle des extras du relais (statut.json relu toutes les 2 s) d'abord, sinon celle du
    relevé (sites[].pastille, 5 s)."""
    pst = (donnees.get("pastilles") or {}) if isinstance(donnees.get("pastilles"), dict) else {}
    p = pst.get(PASTILLE_DE.get(sid, sid))
    if isinstance(p, dict):
        return p
    p = (site or {}).get("pastille")
    return p if isinstance(p, dict) else None


def etat_site(site, pastille, action, maintenant=None):
    """État affiché d'un site (sans Qt, testable seul) :
    {"code": action|pause|durable|eteint|annonce|en_ligne|https|panne|inconnu, "texte", "ton" (pilule),
     "detail" (phrase de la fiche)}."""
    if isinstance(action, dict):
        sens = SENS_TXT.get(action.get("sens"), str(action.get("sens") or "action"))
        pris = action.get("etape") == "pris"
        return {"code": "action", "texte": f"{sens} en cours", "ton": "attention",
                "detail": f"{sens} : ordre {'pris par le gardien' if pris else 'en attente du gardien'}."}
    p = pastille or {}
    etat = p.get("etat")
    if etat == "eteint":
        if isinstance(p.get("pause"), dict):
            jusqua = p["pause"].get("jusqua")
            fin = heure_iso(jusqua, maintenant) if jusqua else None
            return {"code": "pause", "texte": f"Pause · {fin}" if fin else "Pause", "ton": "accent",
                    "detail": (f"En pause jusqu'à {fin} (reprise automatique)." if fin else
                               "En pause sans limite : « Reprise » pour le relancer.")}
        if p.get("durable"):
            return {"code": "durable", "texte": "Éteint durable", "ton": "doux",      # contraste >= 3:1 en pâle
                    "detail": "Éteint par Louis, reste éteint après un redémarrage du PC (pas compté comme panne)."}
        return {"code": "eteint", "texte": "Éteint", "ton": "doux",
                "detail": "Éteint par Louis (jusqu'au prochain démarrage du PC)."}
    if etat in ANNONCES:
        qui = " (gardien)" if p.get("par") == "gardien" else ""
        msg = f" : {p.get('message')}" if p.get("message") else ""
        return {"code": "annonce", "texte": ANNONCES[etat], "ton": "attention",
                "detail": f"{ANNONCES[etat]}{qui}{msg}."}
    if not isinstance(site, dict):
        return {"code": "inconnu", "texte": "Inconnu", "ton": "doux", "detail": "Pas encore mesuré par le relevé."}
    local, https = site.get("local") or {}, site.get("https") or {}
    cl, ch = local.get("code"), https.get("code")
    if cl is None or (_num(cl) and cl >= 500):
        return {"code": "panne", "texte": "Ne répond pas", "ton": "danger",
                "detail": "Le site ne répond pas en local" + (f" (code {cl})." if cl else ".")}
    if ch is None or (_num(ch) and ch >= 500):
        return {"code": "https", "texte": "HTTPS injoignable", "ton": "attention",
                "detail": "Répond en local mais pas par son adresse HTTPS (Tailscale)."}
    if site.get("page_vide"):
        return {"code": "vide", "texte": "Page vide", "ton": "attention",
                "detail": "Répond, mais la page d'accueil est vide."}
    return {"code": "en_ligne", "texte": "En ligne", "ton": "ok", "detail": "Répond en local et en HTTPS."}


QUI_PAUSE = {"programme": "programmée", "louis": "demandée par Louis", "claude": "demandée par Claude"}
QUI_ARRET = {"programme": "programmé", "louis": "demandé par Louis", "claude": "demandé par Claude"}


def pastille_txt(p, qui=None):
    """État de la pastille en mots. Une pause ou un arrêt est voulu (bouton ou programmation) et exécuté par le
    gardien : on dit QUI l'a voulu (qui_a_voulu : « programme », « louis », « claude »), pas qui a écrit la pastille ;
    inconnu : « voulue » (réserve A1)."""
    etat = p.get("etat") or "normal"
    if etat == "eteint":
        if isinstance(p.get("pause"), dict):
            return f"en pause ({QUI_PAUSE.get(qui, 'voulue')})"
        quoi = "éteint durable" if p.get("durable") else "éteint"
        return f"{quoi} ({QUI_ARRET.get(qui, 'voulu')})"
    par = f" par {p.get('par')}" if p.get("par") and etat != "gardien" else ""
    return PASTILLE_TXT.get(etat, etat) + par


def actions_permises(sid, code):
    """{action: raison du grisé ou None si permise} (rien de caché : les 5 boutons restent à leur place)."""
    if code == "action":
        tout = {a: "Une action est déjà en cours sur ce site." for a, _ in ACTIONS}
        return tout
    permis = {"pause": {"reprise", "allumer", "eteindre"}, "durable": {"allumer"}, "eteint": {"allumer"},
              "en_ligne": {"eteindre", "pause", "relancer"}}.get(code, {"allumer", "eteindre", "pause", "relancer"})
    raisons = {"allumer": "Le site est déjà allumé.", "eteindre": "Le site est déjà éteint.",
               "pause": "Seul un site allumé se met en pause.", "reprise": "Le site n'est pas en pause.",
               "relancer": "Le site est éteint ou en pause : « Allumer » ou « Reprise »."}
    res = {}
    for a, _ in ACTIONS:
        if a in ("pause", "reprise") and sid in SANS_PAUSE:
            res[a] = RAISON_SANS_PAUSE
        else:
            res[a] = None if a in permis else raisons[a]
    return res


def reponse_txt(bloc):
    """« 200 · 12 ms » / « 503 » / « — » pour local ou HTTPS."""
    bloc = bloc if isinstance(bloc, dict) else {}
    code, ms = bloc.get("code"), bloc.get("ms")
    if code is None:
        return "—"
    if _num(code) and code < 400 and _num(ms):
        return f"{nombre(ms)} ms"
    return f"code {code}"


# ================================================================================================ programmation
def quand_txt(t):
    if t.get("quand") == "une_fois":
        d = t.get("date") or ""
        try:
            return "le " + datetime.strptime(d, "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            return "une fois"
    jours = sorted(j for j in (t.get("jours") or []) if isinstance(j, int) and 0 <= j <= 6)
    if len(jours) == 7:
        return "tous les jours"
    if jours == [0, 1, 2, 3, 4]:
        return "en semaine"
    if jours == [5, 6]:
        return "le week-end"
    if len(jours) == 1:
        return f"chaque {JOURS_LONGS[jours[0]]}"
    return ", ".join(JOURS[j] for j in jours)


def duree_min_txt(n):
    """« 15 min », « 2 h », « 1 h 30 » (durée d'une pause, en minutes)."""
    n = int(n)
    if n < 60:
        return f"{n} min"
    h, m = divmod(n, 60)
    return f"{h} h" + (f" {m:02d}" if m else "")


def action_prog_txt(t):
    a = TEXTE_ACTION.get(t.get("action"), str(t.get("action") or "?"))
    if t.get("action") == "pause":
        n = t.get("duree_min")
        a += f" {duree_min_txt(n)}" if _num(n) and n else " sans limite"
    return a


def derniere_txt(der, maintenant=None):
    """(texte, ton) de la dernière exécution d'une tâche."""
    if not isinstance(der, dict):
        return "jamais exécutée", "doux"
    res = der.get("resultat")
    quand = heure_iso(der.get("quand") or der.get("prevue"), maintenant)
    mot, ton = RESULTATS.get(res, (str(res or "?"), "doux"))
    msg = der.get("message") or ""
    if res == "ok":
        return f"{mot} {quand}", "ok_txt"
    return f"{mot} {quand}" + (f" : {msg}" if msg else ""), ("danger_txt" if ton == "danger" else "att_txt"
                                                             if ton == "attention" else "doux")


def corps_tache(site, action, quand, heure, jours=None, date_txt=None, duree_min=None):
    """Corps de POST /v3/programmation à partir du formulaire, ou lève ValueError(phrase)."""
    m = R_HEURE.match((heure or "").strip())
    if not m:
        raise ValueError("Heure attendue au format HH:MM (par exemple 07:30).")
    corps = {"cible": site, "action": action, "quand": quand, "heure": f"{int(m.group(1)):02d}:{m.group(2)}"}
    if quand == "regulier":
        jours = sorted(set(jours or []))
        if not jours:
            raise ValueError("Choisis au moins un jour.")
        corps["jours"] = jours
    else:
        md = R_DATE.match((date_txt or "").strip())
        if not md:
            raise ValueError("Date attendue au format JJ/MM/AAAA (par exemple 25/12/2026).")
        try:
            d = datetime(int(md.group(3)), int(md.group(2)), int(md.group(1)))
        except ValueError:
            raise ValueError("Cette date n'existe pas.") from None
        corps["date"] = d.strftime("%Y-%m-%d")
    if action == "pause":
        corps["duree_min"] = duree_min or None
    return corps


# ================================================================================================ petits éléments
class BoutonJour(cartes.GardePolice, QPushButton):
    """Bouton à cocher compact (« lun ») : même feuille de style que ui.cartes.Bouton, sans sa largeur minimale de
    84 px (7 jours doivent tenir dans la carte à 1366 px)."""

    def __init__(self, texte, parent=None, bulle=""):
        super().__init__(texte, parent)
        if bulle:
            self.setToolTip(bulle)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        self.setFont(cartes.police_bouton())     # gardée par cartes.GardePolice (C5 v4)
        # 30 = marges de la feuille de style (0 14 px) + bord : le texte tient juste, avec la police DU thème
        self.setFixedWidth(QFontMetrics(self.font()).horizontalAdvance(self.text()) + 30)


class ChoixCompact(QWidget):
    """Choix exclusif compact (même interface que ui.cartes.SousOnglets : change(cle), courant, choisir, boutons),
    fait de BoutonJour : chaque bouton a la largeur de son texte (6 durées tiennent dans la fiche à 1366 px)."""
    change = Signal(str)

    def __init__(self, choix, courant=None, parent=None, bulles=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.groupe = QButtonGroup(self)
        self.boutons = {}
        for cle, texte in choix:
            b = BoutonJour(texte, bulle=(bulles or {}).get(cle, ""))
            b.clicked.connect(lambda _=False, c=cle: self.choisir(c))
            self.groupe.addButton(b)
            self.boutons[cle] = b
            lay.addWidget(b)
        self.courant = courant if courant is not None else choix[0][0]
        self.boutons[self.courant].setChecked(True)

    def choisir(self, cle):
        self.boutons[cle].setChecked(True)
        if cle != self.courant:
            self.courant = cle
            self.change.emit(cle)


def ligne_boutons(espace=8):
    w = QWidget()
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(espace)
    return w, lay


# ================================================================================================ fiche d'un site
class FicheSite(cartes.Carte):
    """Fiche du site choisi. De haut en bas : nom + état (une ligne de hauteur fixe) ; 5 boutons d'action à place
    fixe ; zone de confirmation à hauteur réservée (durée de la pause, b_confirmer) ; message (refus tel quel,
    résultat) ; PUIS les textes de longueur variable (détail, réponses, adresse, pastille, services). Rien au-dessus
    des boutons ne change de hauteur : un texte qui passe de 1 à 3 lignes ne déplace jamais un bouton (verdict v1)."""

    def __init__(self, parent=None):
        super().__init__("Site", None, parent)
        self.setMinimumWidth(360)
        c = self.corps
        ligne = QHBoxLayout()
        ligne.setSpacing(10)
        self.nom = cartes.Texte("", "texte", 18, 700)
        self.etiquette_etat = cartes.Etiquette("—")
        ligne.addWidget(self.nom, 1)
        ligne.addWidget(self.etiquette_etat, 0, Qt.AlignmentFlag.AlignVCenter)
        c.addLayout(ligne)
        c.addSpacing(6)
        self.boutons = {}
        for rangee in LIGNES_ACTIONS:        # 2 lignes fixes : les 5 boutons tiennent à 1366 px, même en vif (mono)
            zone, lay = ligne_boutons()
            for a in rangee:
                b = cartes.Bouton(TEXTE_ACTION[a], "danger" if a == "eteindre" else "")
                b.genre_repos = "danger" if a == "eteindre" else ""
                self.boutons[a] = b
                lay.addWidget(b)
            lay.addStretch(1)
            c.addWidget(zone)
        # zone de confirmation : hauteur réservée (rien ne bouge quand elle apparaît) ; durée de la pause puis
        # « Confirmer … », toutes deux SOUS la ligne des boutons (jamais sous le 1er clic)
        self.zone_confirmer = QWidget()
        self.zone_confirmer.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        zc = QVBoxLayout(self.zone_confirmer)
        zc.setContentsMargins(0, 0, 0, 0)
        zc.setSpacing(8)
        self.ligne_durees, ld = ligne_boutons(8)
        self.t_duree = cartes.Texte("Durée", "doux", 12.5, 500)
        self.durees = ChoixCompact(DUREES_PAUSE, courant=DUREE_DEFAUT)
        ld.addWidget(self.t_duree)
        ld.addWidget(self.durees)
        ld.addStretch(1)
        self.ligne_conf, lc = ligne_boutons(10)
        self.b_confirmer = cartes.Bouton("Confirmer", "danger")
        lc.addWidget(self.b_confirmer)
        lc.addStretch(1)
        zc.addWidget(self.ligne_durees)
        zc.addWidget(self.ligne_conf)
        zc.addStretch(1)
        self.b_confirmer.hide()
        self.durees.hide()
        self.t_duree.hide()
        c.addWidget(self.zone_confirmer)
        self.message = cartes.Texte("", "doux", 12.5, 500)
        self.message.setWordWrap(True)
        c.addWidget(self.message)
        c.addSpacing(4)
        self.detail = cartes.Texte("", "doux", 13, 500)
        self.detail.setWordWrap(True)
        c.addWidget(self.detail)
        self.reponses = cartes.TexteLeger("", "texte", 13, 600, "mono")
        c.addWidget(self.reponses)
        self.lignes = {}
        for cle in ("adresse", "pastille", "services"):
            t = cartes.Texte("", "doux", 12.5, 500)
            t.setWordWrap(True)
            self.lignes[cle] = t
            c.addWidget(t)
        c.addStretch(1)
        theme.coller(self, self._largeurs)
        self._largeurs()

    def _largeurs(self, *_a):
        """Chaque bouton garde la même largeur quel que soit son texte (« Pause » / « Annuler » / « Envoi… »)."""
        # une seule largeur pour les 5 (colonnes alignées sur les 2 lignes), au moins LARGEUR_MIN_BOUTON :
        # ui.cartes.Bouton impose 84 px hors genre « danger » (sinon « Éteindre » s'élargirait en devenant « Annuler »)
        fm = QFontMetrics(self.boutons["allumer"].font())
        textes = tuple(TEXTE_ACTION.values()) + TEXTES_BOUTON_EXTRA
        largeur = max(LARGEUR_MIN_BOUTON,
                      max(fm.horizontalAdvance(f"[ {t} ]" if theme.est_vif() else t) for t in textes) + 30)
        for b in self.boutons.values():
            b.largeur_fixe = largeur
            b.setFixedWidth(largeur)
        # largeur minimale : 3 boutons par ligne et la ligne des durées tiennent toujours (vif = police mono large)
        pc = theme.m("carte_pad_c")
        utile = max(3 * largeur + 2 * 8, self.t_duree.sizeHint().width() + 8 + self.durees.sizeHint().width())
        self.setMinimumWidth(max(360, utile + 2 * pc + 4))
        h = theme.m("bouton_h") + 2
        self.ligne_durees.setFixedHeight(h)
        self.ligne_conf.setFixedHeight(h)
        self.zone_confirmer.setFixedHeight(2 * h + 8)

    def poser_bouton(self, action, texte, genre, actif, bulle=""):
        b = self.boutons[action]
        poser_bouton(b, texte, genre)
        if b.isEnabled() != actif:
            b.setEnabled(actif)
        if b.toolTip() != bulle:
            b.setToolTip(bulle)

    def poser_message(self, texte, role="doux"):
        if self.message.role != role:
            self.message.definir_role(role)
        if self.message.text() != texte:
            self.message.setText(texte)


def poser_bouton(b, texte, genre):
    """Texte et genre (couleur) d'un ui.cartes.Bouton ; la feuille de style n'est repolie que si le genre change."""
    if (b.property("genre") or "") != genre:
        b.setProperty("genre", genre)
        b.definir_texte(texte)
    elif b.texte != texte:
        b.definir_texte(texte)
    if getattr(b, "largeur_fixe", None):
        b.setFixedWidth(b.largeur_fixe)


def etiquette_tient(carte, texte):
    """L'étiquette tient-elle à droite du titre, avec 8 px d'écart ? (géométrie de ui.cartes.Carte._dessiner_cadre)"""
    from PySide6.QtGui import QFontMetricsF
    ft, fg, W = QFontMetricsF(carte.f_titre), QFontMetricsF(carte.f_tag), carte.width()
    if theme.est_vif():
        return 20 + ft.horizontalAdvance(carte.titre) + 8 <= W - 12 - fg.horizontalAdvance(f"[ {texte} ]")
    pc = theme.m("carte_pad_c")
    return pc + ft.horizontalAdvance(carte.titre) + 8 <= W - pc - fg.horizontalAdvance(texte) - 18


def texte_sur_lignes(texte, police, largeur, lignes):
    """Le texte s'il tient sur `lignes` lignes à cette largeur (retour à la ligne aux mots), sinon le plus long
    début qui tient suivi de « … »."""
    if not texte:
        return texte
    fm = QFontMetrics(police)
    haut = lignes * fm.lineSpacing() + 1

    def tient(t):
        return fm.boundingRect(QRect(0, 0, int(largeur), 100000), int(Qt.TextFlag.TextWordWrap), t).height() <= haut
    if tient(texte):
        return texte
    bas, haut_i = 0, len(texte)
    while bas < haut_i:
        m = (bas + haut_i + 1) // 2
        if tient(texte[:m].rstrip() + "…"):
            bas = m
        else:
            haut_i = m - 1
    return texte[:bas].rstrip() + "…"


def poser_texte(w, texte):
    if w.text() != texte:
        w.setText(texte)


# ================================================================================================ page
COLONNES_SITES = [Colonne("nom", "Site", 0, "g", False), Colonne("etat", "État", 150, "g", False),
                  Colonne("local", "Local", 84, "d", False), Colonne("https", "HTTPS", 84, "d", False),
                  Colonne("note", "Pastille", 170, "g", False, 640)]
COLONNES_ACTIONS = [Colonne("heure", "Heure", 92, "g", False), Colonne("site", "Site", 100, "g", False),
                    Colonne("action", "Action", 84, "g", False), Colonne("res", "Résultat", 76, "g", False),
                    Colonne("message", "Message", 0, "g", False)]
# « Tâche » = site · action (colonne élastique) ; les autres disparaissent d'abord quand la carte rétrécit (960 px)
COLONNES_PROG = [Colonne("tache", "Tâche", 0, "g", False), Colonne("quand", "Quand", 128, "g", False, 470),
                 Colonne("heure", "Heure", 54, "d", False), Colonne("prochaine", "Prochaine", 96, "d", False, 640),
                 Colonne("derniere", "Dernière", 150, "g", False, 790), Colonne("etat", "État", 96, "g", False)]
COLONNES_LOGS = [Colonne("heure", "Heure", 96, "g", False), Colonne("appareil", "Appareil", 150, "g", False),
                 Colonne("methode", "", 70, "g", False, 760), Colonne("page", "Page", 0, "g", False),
                 Colonne("code", "Réponse", 66, "g", False), Colonne("ms", "Durée", 64, "d", False, 600)]
COLONNES_APPAREILS = [Colonne("appareil", "Appareil", 0, "g", False),
                      Colonne("nb", "Connexions", 80, "d", False), Colonne("part", "Part", 48, "d", False, 330),
                      Colonne("derniere", "Dernière", 76, "d", False, 390)]
SENS_CODE = {2: "réussi", 3: "redirigé", 4: "refusé ou introuvable", 5: "erreur du site"}


def code_txt(code):
    """(texte de la pilule, jeton de couleur, infobulle) d'un code HTTP de journal."""
    if not _num(code):
        return "—", "eteint", "réponse inconnue"
    c = int(code)
    ton = "ok" if c < 400 else ("attention" if c < 500 else "danger")
    return str(c), ton, f"{c} : {SENS_CODE.get(c // 100, 'réponse inhabituelle')}"


def duree_ms_txt(ms):
    if not _num(ms):
        return "—"
    return f"{nombre(ms)} ms" if ms < 1000 else f"{nombre(ms / 1000, 1)} s"


def jour_txt(t, maintenant):
    """« Aujourd'hui », « Hier », « mercredi 30/12 » (jour local de t)."""
    d, m = datetime.fromtimestamp(t).date(), datetime.fromtimestamp(maintenant).date()
    if d == m:
        return "Aujourd'hui"
    if (m - d).days == 1:
        return "Hier"
    return f"{JOURS_LONGS[d.weekday()]} {d.strftime('%d/%m')}" + (f"/{d.year}" if d.year != m.year else "")


def resume_logs(connexions, maintenant):
    """Chiffres des 4 cartes (sans Qt) : nombre, dernière heure, appareils, le plus actif, erreurs, médiane, max."""
    cs = [c for c in connexions if isinstance(c, dict)]
    apps = {}
    for c in cs:
        k = c.get("appareil") or c.get("ip") or "(inconnu)"
        apps[k] = apps.get(k, 0) + 1
    ms = sorted(c["ms"] for c in cs if _num(c.get("ms")))
    erreurs = sum(1 for c in cs if _num(c.get("code")) and c["code"] >= 400)
    haut = max(apps.items(), key=lambda kv: kv[1]) if apps else None
    return {"nb": len(cs), "heure": sum(1 for c in cs if _num(c.get("t")) and c["t"] >= maintenant - 3600),
            "appareils": len(apps), "plus_actif": haut, "erreurs": erreurs,
            "mediane": ms[len(ms) // 2] if ms else None, "max": ms[-1] if ms else None}


COLONNES_DISPO = [Colonne("site", "Site", 0, "g", False), Colonne("dispo", "Disponibilité", 100, "d", False),
                  Colonne("nb", "Arrêts", 60, "d", False), Colonne("hors", "Hors ligne", 84, "d", False),
                  Colonne("depuis", "Surveillé depuis", 120, "d", False, 560)]
COLONNES_PANNES = [Colonne("debut", "Début", 108, "g", False), Colonne("site", "Site", 96, "g", False),
                   Colonne("duree", "Durée", 70, "d", False), Colonne("action", "Ce qui a été fait", 0, "g", False),
                   Colonne("cause", "Cause", 96, "g", False)]
COLONNES_HISTO = [Colonne("quand", "Quand", 108, "g", False), Colonne("qui", "Qui", 100, "g", False),
                  Colonne("quoi", "Quoi", 0, "g", False), Colonne("res", "Résultat", 88, "g", False)]


class PageSites(QWidget):
    """Onglet Sites. `conf` = Fenetre.conf (adresse, jeton lus à chaque demande, jamais affichés) ; `acces` = le
    client commun de la fenêtre ; à défaut, la page s'en crée un."""

    def __init__(self, etat, conf, parent=None, acces=None, horloge=time.time):
        super().__init__(parent)
        self.etat = etat
        self.horloge = horloge
        self.acces = acces if acces is not None else Acces(conf_de(conf), self)
        self.vue = "etat"
        self.selection = "devis"
        self.confirmation = None             # None | {"site", "action", "etape": confirmer | envoi}
        self.suivi = {}                      # site -> {"id_action", "action"} : ordre déposé, résultat attendu
        self.mes_ordres = set()              # id_action déposés depuis cette page (qui = Louis)
        self._t_histo_sites = -1e9           # dernière lecture de l'historique demandée par la vue Sites
        self.messages = {}                   # site -> (texte, rôle) : dernier message de la fiche
        self.prog = {"liste": None, "erreur": None, "t": 0, "selection": None, "suppression": None,
                     "derniere_ajoutee": None}
        self.logs = {"site": "devis", "periode": 86400, "donnees": None, "erreur": None, "t": 0, "appareil": None,
                     "demande": None}
        self.inc = {"jours": 7, "incidents": None, "historique": None, "erreur": None, "t": 0, "site": None}
        self.nb_majs_etat = 0
        self._minuteur = QTimer(self)
        self._minuteur.setInterval(PERIODE_TIC_MS)
        self._minuteur.timeout.connect(self.tic)
        self._minuteur_confirm = QTimer(self)
        self._minuteur_confirm.setSingleShot(True)
        self._minuteur_confirm.timeout.connect(self.annuler_confirmation)
        self._minuteur_suppr = QTimer(self)
        self._minuteur_suppr.setSingleShot(True)
        self._minuteur_suppr.timeout.connect(self.annuler_suppression)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        self.sous = SousOnglets(VUES)
        self.sous.change.connect(self.choisir_vue)
        self.statut = TexteStatut("")
        o.addWidget(self.sous)
        o.addWidget(self.statut, 1)
        lay.addWidget(self.outils)
        self.vues = {}
        self._construire_etat(lay)
        self._construire_programmation(lay)
        self._construire_logs(lay)
        self._construire_incidents(lay)
        theme.coller(self, self._theme)
        self._theme()
        self.etat.change.connect(self._sur_change)
        self.etat.connexion_change.connect(self._sur_connexion)
        self._montrer_vue("etat")
        self.maj_etat()

    # ------------------------------------------------------------------ construction
    def _construire_etat(self, lay):
        g = cartes.Grille()
        self.carte_sites = cartes.Carte("Sites", "ordre fixe")
        self.tableau = Tableau(COLONNES_SITES)
        self.tableau.minimum_lignes(4)
        self.tableau.choisi.connect(self.choisir)
        self.carte_sites.corps.addWidget(self.tableau, 1)
        self.carte_actions = cartes.Carte("Dernières actions", "gardiens")
        self.tableau_actions = Tableau(COLONNES_ACTIONS)
        self.tableau_actions.minimum_lignes(3)
        self.tableau_actions.vide = "Aucune action récente."
        self.carte_actions.corps.addWidget(self.tableau_actions, 1)
        self.fiche = FicheSite()
        for a, b in self.fiche.boutons.items():
            b.clicked.connect(lambda _=False, x=a: self.clic_action(x))
        self.fiche.b_confirmer.clicked.connect(self.clic_confirmer)
        self.fiche.durees.change.connect(lambda _c: self._relancer_delai())
        g.ajouter(self.carte_sites, 0, 0)
        g.ajouter(self.carte_actions, 1, 0)
        g.ajouter(self.fiche, 0, 1, 2, 1)
        g.grille.setColumnStretch(0, 3)
        g.grille.setColumnStretch(1, 2)
        g.grille.setRowStretch(0, 1)
        g.grille.setRowStretch(1, 1)
        lay.addWidget(g, 1)
        self.vues["etat"] = g

    def _construire_programmation(self, lay):
        g = cartes.Grille()
        self.carte_prog = cartes.Carte("Tâches programmées", "")
        self.tableau_prog = Tableau(COLONNES_PROG)
        self.tableau_prog.minimum_lignes(4)
        self.tableau_prog.choisi.connect(self.choisir_tache)
        self.carte_prog.corps.addWidget(self.tableau_prog, 1)
        self.b_suspendre = cartes.Bouton("Suspendre")
        self.b_reprendre = cartes.Bouton("Réactiver")
        self.b_supprimer = cartes.Bouton("Supprimer", "danger")
        self.b_confirmer_suppr = cartes.Bouton("Confirmer la suppression", "danger")
        self.b_confirmer_suppr.hide()
        self.b_suspendre.clicked.connect(lambda: self.activer_tache(False))
        self.b_reprendre.clicked.connect(lambda: self.activer_tache(True))
        self.b_supprimer.clicked.connect(self.clic_supprimer)
        self.b_confirmer_suppr.clicked.connect(self.clic_confirmer_suppression)
        # même disposition que la fiche (verdict v1) : boutons de largeur fixe sur 2 lignes (Suspendre · Réactiver,
        # puis Supprimer : tient dans la carte à 960 px, même en vif), PUIS une ligne à hauteur réservée pour
        # « Confirmer la suppression » (jamais à la place de « Supprimer »), PUIS le message à hauteur réservée : rien
        # sous les boutons ne change de hauteur, donc ils (posés au bas de la carte, sous la liste élastique) ne
        # bougent jamais.
        for rangee in ((self.b_suspendre, self.b_reprendre), (self.b_supprimer,)):
            zone, lb = ligne_boutons(10)
            for b in rangee:
                lb.addWidget(b)
            lb.addStretch(1)
            self.carte_prog.corps.addWidget(zone)
        self.ligne_conf_suppr, lcs = ligne_boutons(10)
        lcs.addWidget(self.b_confirmer_suppr)
        lcs.addStretch(1)
        self.carte_prog.corps.addWidget(self.ligne_conf_suppr)
        self.message_prog = cartes.Texte("", "doux", 12.5, 500)
        self.message_prog.setWordWrap(True)
        self.message_prog.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.message_prog.installEventFilter(self)        # coupé par « … » selon la largeur : recalculé au redimensionnement
        self.carte_prog.corps.addWidget(self.message_prog)

        self.carte_ajout = cartes.Carte("Nouvelle tâche", "")
        f = QGridLayout()
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(8)
        # boutons compacts (largeur = texte avec la police du thème, sans crochets) : tout tient à 960 px en vif (G3)
        self.f_site = ChoixCompact([(s, NOMS[s]) for s in ORDRE_SITES])
        self.f_action = ChoixCompact(ACTIONS_PROG)
        self.f_quand = ChoixCompact((("regulier", "Régulier"), ("une_fois", "Une fois")))
        jz, jl = ligne_boutons(4)
        self.f_jours = []
        for i, j in enumerate(JOURS_COURTS):
            b = BoutonJour(j, bulle=JOURS_LONGS[i])
            b.setChecked(i < 5)
            b.toggled.connect(lambda _v: self._maj_formulaire())
            self.f_jours.append(b)
            jl.addWidget(b)
        jl.addStretch(1)
        self.zone_jours = jz
        self.f_date = QLineEdit((datetime.now() + timedelta(days=1)).strftime("%d/%m/%Y"))
        self.f_date.setPlaceholderText("JJ/MM/AAAA")
        self.f_date.setFixedWidth(130)
        self.f_heure = QLineEdit("08:00")
        self.f_heure.setPlaceholderText("HH:MM")
        self.f_heure.setFixedWidth(90)
        self.f_duree = ChoixCompact(DUREES_PAUSE, courant=DUREE_DEFAUT)
        # jours (régulier) et date (une fois) dans la MÊME place, de largeur ET de hauteur fixes (_theme) : changer
        # « Quand » ne change ni la hauteur ni la largeur demandée par la carte, donc la grille ne redistribue rien (G1)
        self.t_jours = cartes.Texte("Jours", "doux")
        self.quand_detail, qd = ligne_boutons(0)
        qd.addWidget(self.zone_jours)
        qd.addWidget(self.f_date)
        qd.addStretch(1)
        quand_detail = self.quand_detail
        lignes = [("Site", self.f_site), ("Action", self.f_action), ("Quand", self.f_quand),
                  (self.t_jours, quand_detail), ("Heure", self.f_heure), ("Durée", self.f_duree)]
        for i, (t, w) in enumerate(lignes):
            f.addWidget(t if isinstance(t, QWidget) else cartes.Texte(t, "doux"), i, 0)
            f.addWidget(w, i, 1, Qt.AlignmentFlag.AlignLeft)
        self.t_duree = f.itemAtPosition(5, 0).widget()
        self.libelles_form = [f.itemAtPosition(i, 0).widget() for i in range(len(lignes))]
        self.grille_form = f
        f.setColumnStretch(1, 1)
        self.carte_ajout.corps.addLayout(f)
        self.b_ajouter = cartes.Bouton("Ajouter la tâche", "primaire")
        self.b_ajouter.clicked.connect(self.ajouter_tache)
        self.carte_ajout.corps.addWidget(self.b_ajouter, 0, Qt.AlignmentFlag.AlignLeft)
        self.message_ajout = cartes.Texte("", "doux", 12.5, 500)
        self.message_ajout.setWordWrap(True)
        self.carte_ajout.corps.addWidget(self.message_ajout)
        self.carte_ajout.corps.addStretch(1)
        for w in (self.f_site, self.f_action, self.f_quand, self.f_duree):
            w.change.connect(lambda _c: self._maj_formulaire())
        for w in (self.f_date, self.f_heure):
            w.textChanged.connect(lambda _t: self._maj_formulaire())
        g.ajouter(self.carte_prog, 0, 0)
        g.ajouter(self.carte_ajout, 0, 1)
        g.grille.setColumnStretch(0, 3)
        g.grille.setColumnStretch(1, 2)
        lay.addWidget(g, 1)
        g.hide()
        self.vues["programmation"] = g
        self._maj_formulaire()

    def _construire_logs(self, lay):
        g = cartes.Grille()
        # ligne 0 : site et période (une ligne, hors carte), aide des pages cachées à droite
        zl, ll = ligne_boutons(14)
        self.logs_site = ChoixCompact([(s, NOMS[s]) for s in ORDRE_SITES])
        self.logs_site.change.connect(self.choisir_site_logs)
        self.logs_periode = ChoixCompact(PERIODES_LOGS, courant="86400")
        self.logs_periode.change.connect(lambda s: self.choisir_periode_logs(int(s)))
        ll.addWidget(self.logs_site)
        ll.addStretch(1)
        ll.addWidget(self.logs_periode)
        self.ligne_logs = zl
        g.ajouter(zl, 0, 0, 1, 4)
        # ligne 1 : 4 cartes-chiffres (même composant que la Vue d'ensemble)
        from .vue_ensemble import CarteVue
        self.cartes_logs = {"nb": CarteVue("Connexions", g, 1), "appareils": CarteVue("Appareils", g, 1),
                            "erreurs": CarteVue("Réponses en erreur", g, 1), "duree": CarteVue("Temps de réponse", g, 1)}
        for i, c in enumerate(self.cartes_logs.values()):
            g.ajouter(c.widget, 1, i)
            c.montrer("—", "", "lecture…", [""])
        # ligne 2 : la liste (3 colonnes) et les appareils
        self.carte_logs = cartes.Carte("Connexions", "")
        from .page_processus import SauterIntitules
        self.tableau_logs = Tableau(COLONNES_LOGS)
        self.intitules_logs = SauterIntitules(self.tableau_logs)
        self.tableau_logs.minimum_lignes(4)
        self.carte_logs.corps.addWidget(self.tableau_logs, 1)
        self.message_logs = cartes.Texte("", "doux", 12.5, 500)
        self.message_logs.setWordWrap(True)
        self.carte_logs.corps.addWidget(self.message_logs)
        self.aide_logs = cartes.TexteLeger("Pages « (masquée) » : donnée privée cachée par le relais · « (inconnue) » : "
                                           "page que le site n'a pas reconnue", "discret", 12, 500)
        self.aide_logs.setToolTip(BULLE_INCONNUE + "\n\n" + BULLE_MASQUEE)
        self.aide_logs.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.carte_logs.corps.addWidget(self.aide_logs)
        self.carte_appareils = cartes.Carte("Appareils", "")
        self.tableau_appareils = Tableau(COLONNES_APPAREILS)
        self.tableau_appareils.minimum_lignes(3)
        self.tableau_appareils.choisi.connect(self.choisir_appareil)
        self.carte_appareils.corps.addWidget(self.tableau_appareils, 1)
        self.b_tous_appareils = cartes.Bouton("Tous les appareils")
        self.b_tous_appareils.clicked.connect(lambda: self.choisir_appareil(None))
        self.carte_appareils.corps.addWidget(self.b_tous_appareils, 0, Qt.AlignmentFlag.AlignLeft)
        aide = cartes.Texte("Choisir un appareil filtre les connexions.", "discret", 12, 500)
        aide.setWordWrap(True)
        self.carte_appareils.corps.addWidget(aide)
        g.ajouter(self.carte_logs, 2, 0, 1, 3)
        g.ajouter(self.carte_appareils, 2, 3)
        for k in range(4):
            g.grille.setColumnStretch(k, 1)
        g.grille.setRowStretch(2, 1)
        lay.addWidget(g, 1)
        g.hide()
        self.vues["logs"] = g

    def _construire_incidents(self, lay):
        g = cartes.Grille()
        self.carte_dispo = cartes.Carte("Disponibilité", "")
        zp, lp = ligne_boutons(10)
        self.inc_periode = ChoixCompact(PERIODES_INCIDENTS, courant="7")
        self.inc_periode.change.connect(lambda s: self.choisir_jours_incidents(int(s)))
        self.b_tous_sites = cartes.Bouton("Tous les sites")
        self.b_tous_sites.clicked.connect(lambda: self.choisir_site_incidents(None))
        lp.addWidget(self.inc_periode)
        lp.addStretch(1)
        lp.addWidget(self.b_tous_sites)
        self.carte_dispo.corps.addWidget(zp)
        self.tableau_dispo = Tableau(COLONNES_DISPO)
        self.tableau_dispo.minimum_lignes(4)
        self.tableau_dispo.choisi.connect(self.choisir_site_incidents)
        self.carte_dispo.corps.addWidget(self.tableau_dispo, 1)
        self.carte_pannes = cartes.Carte("Arrêts et pannes", "")
        self.tableau_pannes = Tableau(COLONNES_PANNES)
        self.tableau_pannes.minimum_lignes(3)
        self.carte_pannes.corps.addWidget(self.tableau_pannes, 1)
        self.carte_histo = cartes.Carte("Historique des actions", "")
        self.tableau_histo = Tableau(COLONNES_HISTO)
        self.tableau_histo.minimum_lignes(5)
        self.carte_histo.corps.addWidget(self.tableau_histo, 1)
        g.ajouter(self.carte_dispo, 0, 0)
        g.ajouter(self.carte_pannes, 1, 0)
        g.ajouter(self.carte_histo, 0, 1, 2, 1)
        g.grille.setColumnStretch(0, 1)
        g.grille.setColumnStretch(1, 1)
        g.grille.setRowStretch(0, 2)
        g.grille.setRowStretch(1, 3)
        lay.addWidget(g, 1)
        g.hide()
        self.vues["incidents"] = g

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))
        for b, textes in ((self.b_supprimer, ("Supprimer", "Annuler")), (self.b_suspendre, ("Suspendre",)),
                          (self.b_reprendre, ("Réactiver",)), (self.b_confirmer_suppr, ("Confirmer la suppression",))):
            fm = QFontMetrics(b.font())
            b.largeur_fixe = max(LARGEUR_MIN_BOUTON, max(fm.horizontalAdvance(f"[ {t} ]" if theme.est_vif() else t)
                                                         for t in textes) + 30)
            b.setFixedWidth(b.largeur_fixe)
        for b in (self.b_tous_appareils, self.b_tous_sites):          # largeur du texte AVEC la police du thème (G2)
            b.setFixedWidth(QFontMetrics(b.font()).horizontalAdvance(b.text()) + 30)
        pc, bord = theme.m("carte_pad_c"), 2 * theme.m("carte_pad_c") + 4
        h = theme.m("bouton_h") + 2
        # G1 : la place Jours / Date a une taille fixe (la plus large des deux) ; la colonne des libellés aussi
        self.quand_detail.setFixedSize(max(self.zone_jours.sizeHint().width(), self.f_date.width()), h)
        fm = QFontMetrics(self.t_jours.font())
        lib = max(fm.horizontalAdvance(t) for t in ("Site", "Action", "Quand", "Jours", "Date", "Heure", "Durée")) + 4
        for t in self.libelles_form:
            t.setFixedWidth(lib)
        form = lib + self.grille_form.horizontalSpacing() + max(
            w.sizeHint().width() for w in (self.f_site, self.f_action, self.f_quand, self.f_duree)) 
        form = max(form, lib + self.grille_form.horizontalSpacing() + self.quand_detail.width())
        # largeurs minimales calculées : à 960 px (fenêtre minimale) la somme tient dans la page, même en vif (G3)
        self.carte_ajout.setMinimumWidth(form + bord)
        self.carte_prog.setMinimumWidth(max(self.b_suspendre.largeur_fixe + 10 + self.b_reprendre.largeur_fixe,
                                            self.b_confirmer_suppr.largeur_fixe) + bord)
        self.carte_logs.setMinimumWidth(360)
        self.carte_appareils.setMinimumWidth(self.b_tous_appareils.width() + bord)
        self.carte_dispo.setMinimumWidth(self.inc_periode.sizeHint().width() + 10 + self.b_tous_sites.width() + bord)
        self.ligne_conf_suppr.setFixedHeight(h)
        fm = QFontMetrics(self.message_prog.font())
        self.message_prog.setFixedHeight(3 * fm.lineSpacing() + 2)    # 3 lignes réservées (coupé par « … » au-delà)
        self._reposer_etiquettes()
        self._message_prog_complet()

    # ------------------------------------------------------------------ textes qui doivent tenir (G2, réserve A1)
    def poser_etiquette(self, carte, texte):
        """Étiquette d'une carte, montrée seulement si elle tient à côté du titre (même géométrie que le dessin de
        ui.cartes.Carte) ; sinon rien (G2 : « 4 appareils » dessiné sur « Appareils » à 960 px). Revue à chaque
        redimensionnement de la carte."""
        if not hasattr(self, "_etiquettes"):
            self._etiquettes = {}
        if carte not in self._etiquettes:
            carte.installEventFilter(self)
        self._etiquettes[carte] = texte
        voulu = texte if texte and etiquette_tient(carte, texte) else ""
        if carte.etiquette != voulu:
            carte.definir_etiquette(voulu)

    def _reposer_etiquettes(self):
        for carte, texte in list(getattr(self, "_etiquettes", {}).items()):
            self.poser_etiquette(carte, texte)

    def _message_prog(self, texte, role="doux"):
        """Message de Programmation (3 lignes réservées) : coupé par « … » s'il est trop long, texte complet en
        infobulle (réserve A1) ; un message qui tient n'a pas d'infobulle."""
        self._prog_message_complet = (texte, role)
        self._message_prog_complet()

    def _message_prog_complet(self):
        texte, role = getattr(self, "_prog_message_complet", ("", "doux"))
        w = self.message_prog
        visible = texte_sur_lignes(texte, w.font(), max(40, w.contentsRect().width()), 3)
        poser_message(w, visible, role)
        bulle = texte if visible != texte else ""
        if w.toolTip() != bulle:
            w.setToolTip(bulle)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Resize:
            if obj is self.message_prog:
                self._message_prog_complet()
            elif obj in getattr(self, "_etiquettes", {}):
                self.poser_etiquette(obj, self._etiquettes[obj])
        return False

    # ------------------------------------------------------------------ réseau (règle 1)
    def _lire(self, chemin, recu, *ctx, cle=None):
        return self.acces.lire(chemin, lambda c, d, e: recu(*en_dict(c, d, e), *ctx), cle=cle) is not None

    def _envoyer(self, chemin, corps, recu, *ctx, cle=None):
        return self.acces.envoyer(chemin, corps, lambda c, d, e: recu(*en_dict(c, d, e), *ctx), DELAI_ORDRE_S,
                                  cle=cle) is not None

    def _supprimer(self, chemin, recu, *ctx, cle=None):
        return self.acces.supprimer(chemin, lambda c, d, e: recu(*en_dict(c, d, e), *ctx), DELAI_ORDRE_S,
                                    cle=cle) is not None

    # ------------------------------------------------------------------ visibilité (règle 5)
    def showEvent(self, e):
        super().showEvent(e)
        if not self._minuteur.isActive():
            self._minuteur.start()
        self.maj_etat()
        self.tic(force=True)

    def hideEvent(self, e):
        super().hideEvent(e)
        self._minuteur.stop()
        if not e.spontaneous():
            self.annuler_confirmation()
            self.annuler_suppression()

    def tic(self, force=False):
        if not self.isVisible() or fenetre_reduite(self):
            return
        t = self.horloge()
        if self.vue == "programmation" and (force or t - self.prog["t"] >= PERIODE_PROG_S):
            self.charger_programmation()
        elif self.vue == "logs" and (force or t - self.logs["t"] >= PERIODE_LOGS_S):
            self.charger_logs()
        elif self.vue == "incidents" and (force or t - self.inc["t"] >= PERIODE_INCIDENTS_S):
            self.charger_incidents()

    def choisir_vue(self, vue):
        if vue != self.vue:
            self.annuler_confirmation()
            self.annuler_suppression()
        self.vue = vue
        if self.sous.courant != vue:
            self.sous.choisir(vue)
        self._montrer_vue(vue)
        if vue == "etat":
            self.maj_etat()
        self.tic(force=True)
        self._statut()

    def _montrer_vue(self, vue):
        for k, v in self.vues.items():
            if k != vue:
                v.hide()
        self.vues[vue].show()

    # ------------------------------------------------------------------ état des sites (flux)
    def _sur_change(self, cles):
        if "*" in cles or cles & CLES_SITES:
            if self.isVisible():
                self.maj_etat()

    def _sur_connexion(self):
        if self.isVisible():
            self.maj_etat()

    def en_ligne(self):
        return self.etat.connexion == "en_ligne" and bool(self.etat.donnees)

    def etats(self):
        """{site: (site du relevé ou None, état affiché)} pour les 4 sites, dans l'ordre fixe."""
        d = self.etat.donnees if isinstance(self.etat.donnees, dict) else {}
        par_id = {s.get("id"): s for s in (d.get("sites") or []) if isinstance(s, dict)}
        actions = d.get("actions_en_cours") if isinstance(d.get("actions_en_cours"), dict) else {}
        res = {}
        for sid in ORDRE_SITES:
            s = par_id.get(sid)
            res[sid] = (s, etat_site(s, pastille_de(d, sid, s), actions.get(sid), self.horloge()))
        return res

    def maj_etat(self):
        """Liste, dernières actions et fiche à partir de l'état central (lecture seule)."""
        self.nb_majs_etat += 1
        etats = self.etats()
        # une pause / un arrêt à attribuer et la programmation jamais lue (ou lue il y a plus de 60 s) : une seule
        # lecture (pour dire « programmée »), seulement vue Sites affichée ; rien sinon (règle 5)
        a_attribuer = self.vue == "etat" and self.isVisible() and any(
            e["code"] in ("pause", "durable", "eteint") for _s, e in etats.values())
        if a_attribuer and (self.prog["liste"] is None or self.horloge() - self.prog["t"] >= 60):
            self.charger_programmation()
        # historique jamais lu (ou plus de 60 s) : une lecture, pour attribuer une pause demandée d'un autre PC
        if a_attribuer and self.inc["historique"] is None and self.horloge() - self._t_histo_sites >= 60:
            self._t_histo_sites = self.horloge()
            self._lire(f"/v2/historique?jours={self.inc['jours']}", self._recu_historique, self.inc["jours"],
                       cle="historique")
        self._suivre_resultats()
        lignes = []
        for sid in ORDRE_SITES:
            s, e = etats[sid]
            p = pastille_de(self.etat.donnees or {}, sid, s) or {}
            note = ""
            if p.get("etat") and p.get("etat") != "normal":
                note = (p.get("message") or "") + (f" · depuis {heure_iso(p.get('depuis'), self.horloge())}"
                                                   if p.get("depuis") else "")
            lignes.append({"cle": sid, "fort": True,
                           "cellules": {"nom": NOMS[sid], "local": reponse_txt((s or {}).get("local")),
                                        "https": reponse_txt((s or {}).get("https")), "note": note.strip(" ·")},
                           "pilules": {"etat": (e["texte"], e["ton"])},
                           "bulles": {"etat": e["detail"], "note": note}})
        self.tableau.vide = "Chargement…"
        self.tableau.definir(lignes if self.etat.donnees else [])
        self.tableau.selection = self.selection
        self._maj_dernieres_actions()
        self._maj_fiche(etats)
        self._statut()

    def _maj_dernieres_actions(self):
        d = self.etat.donnees or {}
        lignes = []
        for a in d.get("dernieres_actions") or []:
            if not isinstance(a, dict) or a.get("cible") not in NOMS:
                continue
            ok = a.get("ok")
            lignes.append({"cle": a.get("id_action") or id(a),
                           "cellules": {"heure": heure_iso(a.get("fin") or a.get("debut"), self.horloge()),
                                        "site": NOMS[a["cible"]], "action": SENS_TXT.get(a.get("sens"), "?"),
                                        "message": str(a.get("message") or "")},
                           "pilules": {"res": ("ok", "ok") if ok else ("échec", "danger")}})
        self.tableau_actions.definir(lignes)

    def _suivre_resultats(self):
        """Résultat du gardien pour les ordres déposés depuis cette page (par id_action, règle 4)."""
        if not self.suivi:
            return
        fins = {a.get("id_action"): a for a in (self.etat.donnees or {}).get("dernieres_actions") or []
                if isinstance(a, dict)}
        for sid, s in list(self.suivi.items()):
            a = fins.get(s["id_action"])
            if a is None:
                continue
            del self.suivi[sid]
            duree = a.get("duree_s")
            fin = f" (en {nombre(duree)} s)" if _num(duree) else ""
            if a.get("ok"):
                self.messages[sid] = (f"{TEXTE_ACTION[s['action']]} : {a.get('message') or 'fait'}{fin}.", "ok_txt")
            else:
                self.messages[sid] = (f"{TEXTE_ACTION[s['action']]} : échec · {a.get('message') or '?'}{fin}.",
                                      "danger_txt")

    def _maj_fiche(self, etats=None):
        etats = etats or self.etats()
        sid = self.selection
        s, e = etats[sid]
        f = self.fiche
        poser_texte(f.nom, NOMS[sid])
        if f.etiquette_etat.texte != e["texte"] or f.etiquette_etat.ton != e["ton"]:
            f.etiquette_etat.definir(e["texte"], {"accent": "neutre", "doux": "neutre"}.get(e["ton"], e["ton"]))
        poser_texte(f.detail, e["detail"])
        s = s or {}
        f.reponses.setText(f"Local {reponse_txt(s.get('local'))} · HTTPS {reponse_txt(s.get('https'))}")
        poser_texte(f.lignes["adresse"], f"Adresse : {s.get('adresse') or '—'}")
        p = pastille_de(self.etat.donnees or {}, sid, s) or {}
        if p:
            depuis = f" depuis {heure_iso(p.get('depuis'), self.horloge())}" if p.get("depuis") else ""
            poser_texte(f.lignes["pastille"], f"Pastille : {pastille_txt(p, self.qui_a_voulu(sid, p))}{depuis}"
                        + (f" · {p['message']}" if p.get("message") else ""))
        else:
            poser_texte(f.lignes["pastille"], "Pastille : —")
        services = s.get("services") or []
        poser_texte(f.lignes["services"], "Services : " + (", ".join(services) if services else "—"))
        self._maj_boutons(e)

    def _maj_boutons(self, e=None):
        f = self.fiche
        sid = self.selection
        if e is None:
            e = self.etats()[sid][1]
        c = self.confirmation if self.confirmation is not None and self.confirmation["site"] == sid else None
        if c is not None:
            for a, _ in ACTIONS:
                if a != c["action"]:
                    f.poser_bouton(a, TEXTE_ACTION[a], f.boutons[a].genre_repos, False)
            if c["etape"] == "confirmer":
                f.poser_bouton(c["action"], "Annuler", "", True)          # sous le curseur : un double-clic annule
                poser_bouton(f.b_confirmer, CONFIRMER[c["action"]], GENRE_CONFIRMER[c["action"]])
                f.b_confirmer.setEnabled(True)
                f.b_confirmer.show()
                f.durees.setVisible(c["action"] == "pause")
                f.t_duree.setVisible(c["action"] == "pause")
                quoi = EXPLIQUE[c["action"]].format(nom=NOMS[sid])
                f.poser_message(f"« {CONFIRMER[c['action']]} » pour {quoi} ; annulé au bout de "
                                f"{CONFIRMATION_S}\u00a0s.", "att_txt")
            else:
                f.poser_bouton(c["action"], "Envoi…", f.boutons[c["action"]].genre_repos, False)
                f.b_confirmer.hide()
                f.durees.hide()
                f.t_duree.hide()
            return
        f.b_confirmer.hide()
        f.durees.hide()
        f.t_duree.hide()
        if not self.en_ligne():
            for a, _ in ACTIONS:
                f.poser_bouton(a, TEXTE_ACTION[a], f.boutons[a].genre_repos, False,
                               "Hors ligne : aucune action possible.")
            f.poser_message(*self.messages.get(sid, ("Hors ligne : aucune action possible.", "doux")))
            return
        permis = actions_permises(sid, e["code"])
        for a, _ in ACTIONS:
            f.poser_bouton(a, TEXTE_ACTION[a], f.boutons[a].genre_repos, permis[a] is None, permis[a] or "")
        if sid in self.suivi:
            f.poser_message(f"{TEXTE_ACTION[self.suivi[sid]['action']]} : ordre déposé "
                            f"({self.suivi[sid]['id_action']}), le gardien l'exécute…", "doux")
        else:
            f.poser_message(*self.messages.get(sid, ("", "doux")))

    def choisir(self, sid):
        if sid not in NOMS:
            return
        if sid != self.selection:
            self.annuler_confirmation()
        self.selection = sid
        self.tableau.choisir(sid, emettre=False)
        self._maj_fiche()

    def filtrer(self, filtre):
        """Navigation : {"site": id} ou {"service": nom} (Vue d'ensemble) ; {"vue": "logs" | "programmation" |
        "incidents"[, "site": id]} (bouton « Journaux des sites » de l'onglet Tailscale : {"vue": "logs"})."""
        filtre = filtre or {}
        vue = filtre.get("vue")
        if vue in dict(VUES) and vue != "etat":
            self.choisir_vue(vue)
            if vue == "logs" and filtre.get("site") in NOMS:
                self.logs_site.choisir(filtre["site"])
            return
        sid = filtre.get("site")
        if sid not in NOMS and filtre.get("service"):
            for i, (s, _e) in self.etats().items():
                if filtre["service"] in ((s or {}).get("services") or []):
                    sid = i
                    break
        self.choisir_vue("etat")
        if sid in NOMS:
            self.choisir(sid)

    # ------------------------------------------------------------------ actions en 2 clics (règle 3)
    def clic_action(self, action):
        """1er temps (bouton de l'action), ou « Annuler » si sa confirmation est en cours."""
        sid = self.selection
        c = self.confirmation
        if c is not None:
            if c["site"] == sid and c["action"] == action and c["etape"] == "confirmer":
                self.annuler_confirmation()
            return
        if not self.en_ligne() or actions_permises(sid, self.etats()[sid][1]["code"]).get(action) is not None:
            return
        self.confirmation = {"site": sid, "action": action, "etape": "confirmer"}
        self.messages.pop(sid, None)
        if action == "pause":
            self.fiche.durees.choisir(DUREE_DEFAUT)
        self._minuteur_confirm.start(CONFIRMATION_S * 1000)
        self._maj_boutons()

    def _relancer_delai(self):
        if self.confirmation is not None and self.confirmation["etape"] == "confirmer":
            self._minuteur_confirm.start(CONFIRMATION_S * 1000)

    def clic_confirmer(self):
        """2e temps (« Confirmer … », sur la ligne du dessous : jamais sous le 1er clic)."""
        c = self.confirmation
        if c is None or c["etape"] != "confirmer" or c["site"] != self.selection:
            return
        self._minuteur_confirm.stop()
        sid, action = c["site"], c["action"]
        corps = {}
        if action == "pause":
            n = int(self.fiche.durees.courant)
            if n:
                corps["duree_min"] = n
        c["etape"] = "envoi"
        self._maj_boutons()
        ok = self._envoyer(f"/v3/site/{quote(sid)}/{action}", corps, self._recu_action, sid, action,
                           cle="site_action")
        if not ok:
            self.confirmation = None
            self.messages[sid] = ("Une action est déjà en cours d'envoi : réessaie dans quelques secondes.",
                                  "danger_txt")
            self._maj_boutons()

    def annuler_confirmation(self):
        """Annule TOUTE confirmation en cours (action sur un site, suppression d'une tâche) ; True si quelque chose
        a été annulé. Protocole du socle (ui.cadre.Cadre.keyPressEvent) : Échap appelle cette méthode."""
        action = self._annuler_action()
        suppression = self.annuler_suppression()
        return action or suppression

    def _annuler_action(self):
        self._minuteur_confirm.stop()
        if self.confirmation is not None and self.confirmation["etape"] == "confirmer":
            self.confirmation = None
            self._maj_boutons()
            return True
        return False

    def _recu_action(self, code, d, sid, action):
        self.confirmation = None
        if code == 202 and d.get("id_action"):
            self.suivi[sid] = {"id_action": d["id_action"], "action": action}
            self.mes_ordres.add(d["id_action"])
            self.messages.pop(sid, None)
        elif code == 0:
            self.messages[sid] = (d.get("erreur") or "Relais injoignable.", "danger_txt")
        else:
            self.messages[sid] = (d.get("erreur") or d.get("message") or f"Le relais a répondu {code}.",
                                  "danger_txt")
        self.maj_etat()

    # ------------------------------------------------------------------ programmation
    def charger_programmation(self):
        self.prog["t"] = self.horloge()
        self._lire("/v3/programmation", self._recu_programmation, cle="prog_liste")

    def _recu_programmation(self, code, d):
        if code == 200 and isinstance(d.get("taches"), list):
            self.prog["liste"], self.prog["erreur"] = d, None
        else:
            self.prog["erreur"] = d.get("erreur") or f"Programmation illisible ({code})."
        self._montrer_programmation()
        if self.vue == "etat":
            self._maj_fiche()                # attribution de la pastille (« programmée ») : voir qui_a_voulu

    # ------------------------------------------------------------------ qui a voulu une pause / un arrêt
    SENS_PASTILLE = {"pause": ("pause",), "durable": ("off",), "eteint": ("off",)}

    def qui_a_voulu(self, sid, p):
        """« programme » | « louis » | « claude » | None (inconnu), pour la pause ou l'arrêt en cours de `sid`.
        D'après la dernière action réussie de ce sens sur le site (dernieres_actions du flux), par son id_action :
        celui de la dernière exécution d'une tâche programmée -> programme ; déposé par cette page -> louis ; sinon
        l'historique (/v2/historique, déjà lu dans Incidents) à ± 2 min de la fin de l'action -> son « qui »."""
        if (p or {}).get("etat") != "eteint":
            return None
        sens = ("pause",) if isinstance(p.get("pause"), dict) else ("off",)
        fins = [a for a in (self.etat.donnees or {}).get("dernieres_actions") or []
                if isinstance(a, dict) and a.get("cible") == sid and a.get("sens") in sens and a.get("ok")]
        if not fins:
            return None
        a = max(fins, key=lambda x: str(x.get("fin") or x.get("debut") or ""))
        ident = a.get("id_action")
        programmes = {((t.get("derniere") or {}).get("id_action")) for t in self._taches()}
        if ident and ident in programmes:
            return "programme"
        if ident and ident in self.mes_ordres:
            return "louis"
        # historique : seulement les événements RÉUSSIS du MÊME sens (une pause pour une pause, « Éteindre » pour un
        # arrêt), et le plus proche de l'heure de l'action (à 2 min au plus) ; sinon une tâche « Relancer » ratée
        # une minute après la pause de Louis lui volait l'attribution (relecteur C1, scénario 4)
        t_fin = instant(a.get("fin") or a.get("debut"))
        mots = ("pause",) if sens == ("pause",) else ("éteindre", "eteindre")
        proches = []
        for e in (self.inc.get("historique") or {}).get("evenements") or []:
            if not (isinstance(e, dict) and e.get("site") == sid and e.get("qui") in QUI_PAUSE and t_fin
                    and e.get("resultat") == "ok" and str(e.get("quoi") or "").strip().lower().startswith(mots)):
                continue
            ecart = abs((instant(e.get("quand")) or 0) - t_fin)
            if ecart <= 120:
                proches.append((ecart, e["qui"]))
        return min(proches)[1] if proches else None

    def _taches(self):
        return [t for t in ((self.prog["liste"] or {}).get("taches") or []) if isinstance(t, dict) and t.get("id")]

    def _montrer_programmation(self):
        taches = self._taches()
        ids = {t["id"] for t in taches}
        if self.prog["selection"] not in ids:
            self.prog["selection"] = None
            self.annuler_suppression()
        lignes = []
        maintenant = self.horloge()
        for t in taches:   # ordre du relais (ordre d'ajout) : stable, rien ne bouge
            der, ton = derniere_txt(t.get("derniere"), maintenant)
            actif = bool(t.get("actif"))
            lignes.append({"cle": t["id"], "gris": not actif,
                           "cellules": {"tache": f"{NOMS.get(t.get('cible'), str(t.get('cible')))} · "
                                                 f"{action_prog_txt(t)}",
                                        "site": NOMS.get(t.get("cible"), str(t.get("cible"))),
                                        "action": action_prog_txt(t), "quand": quand_txt(t),
                                        "heure": str(t.get("heure") or "—"),
                                        "prochaine": heure_iso(t.get("prochaine"), maintenant) if t.get("prochaine")
                                        else "—", "derniere": der},
                           "tons": {"derniere": ton},
                           "pilules": {"etat": ("Active", "ok") if actif else ("Suspendue", "doux")},
                           "bulles": {"derniere": der}})
        self.tableau_prog.vide = self.prog["erreur"] or ("Chargement…" if self.prog["liste"] is None else
                                                         "Aucune tâche programmée.")
        self.tableau_prog.definir(lignes)
        self.tableau_prog.selection = self.prog["selection"]
        liste = self.prog["liste"] or {}
        self.poser_etiquette(self.carte_prog, f"{len(taches)} / {liste.get('max', 20)}" if self.prog["liste"] else "")
        self._maj_boutons_prog()
        self._statut()

    def choisir_tache(self, ident):
        if ident != self.prog["selection"]:
            self.annuler_suppression()
        self.prog["selection"] = ident
        self._message_prog("")
        self._maj_boutons_prog()

    def _tache(self, ident):
        return next((t for t in self._taches() if t["id"] == ident), None)

    def _maj_boutons_prog(self):
        t = self._tache(self.prog["selection"])
        occupe = self.acces.en_vol("prog_ordre")
        s = self.prog["suppression"]
        if s is not None and t is not None and s["id"] == t["id"]:
            poser_bouton(self.b_supprimer, "Annuler", "")                 # sous le curseur : un double-clic annule
            self.b_supprimer.setEnabled(s["etape"] == "confirmer")
            self.b_confirmer_suppr.setVisible(s["etape"] == "confirmer")
            self.b_suspendre.setEnabled(False)
            self.b_reprendre.setEnabled(False)
            if s["etape"] == "confirmer":
                self._message_prog(f"Supprimer « {action_prog_txt(t)} · {NOMS.get(t.get('cible'), '')} · "
                              f"{quand_txt(t)} à {t.get('heure')} » ? Annulé au bout de {CONFIRMATION_S}\u00a0s.",
                              "att_txt")
            return
        poser_bouton(self.b_supprimer, "Supprimer", "danger")
        self.b_confirmer_suppr.hide()
        actif = t is not None and bool(t.get("actif"))
        self.b_suspendre.setEnabled(t is not None and actif and not occupe)
        self.b_reprendre.setEnabled(t is not None and not actif and not occupe)
        self.b_supprimer.setEnabled(t is not None and not occupe)

    def activer_tache(self, actif):
        t = self._tache(self.prog["selection"])
        if t is None or bool(t.get("actif")) == actif or self.prog["suppression"] is not None:
            return
        if self._envoyer(f"/v3/programmation/{quote(t['id'])}", {"actif": actif}, self._recu_ordre_prog,
                         "Tâche réactivée." if actif else "Tâche suspendue.", cle="prog_ordre"):
            self._maj_boutons_prog()

    def clic_supprimer(self):
        t = self._tache(self.prog["selection"])
        if t is None:
            return
        s = self.prog["suppression"]
        if s is not None:
            if s["id"] == t["id"] and s["etape"] == "confirmer":
                self.annuler_suppression()
            return
        self.prog["suppression"] = {"id": t["id"], "etape": "confirmer"}
        self._minuteur_suppr.start(CONFIRMATION_S * 1000)
        self._maj_boutons_prog()

    def clic_confirmer_suppression(self):
        s = self.prog["suppression"]
        if s is None or s["etape"] != "confirmer" or s["id"] != self.prog["selection"]:
            return
        self._minuteur_suppr.stop()
        s["etape"] = "envoi"
        self._maj_boutons_prog()
        if not self._supprimer(f"/v3/programmation/{quote(s['id'])}", self._recu_ordre_prog,
                             "Tâche supprimée.", cle="prog_ordre"):
            self.prog["suppression"] = None
            self._message_prog("Une demande est déjà en cours : réessaie.", "danger_txt")
            self._maj_boutons_prog()

    def annuler_suppression(self):
        self._minuteur_suppr.stop()
        if self.prog["suppression"] is not None and self.prog["suppression"]["etape"] == "confirmer":
            self.prog["suppression"] = None
            self._message_prog("")
            self._maj_boutons_prog()
            return True
        return False

    def _recu_ordre_prog(self, code, d, texte_ok):
        self.prog["suppression"] = None
        if code == 200 and isinstance(d.get("taches"), list):
            self.prog["liste"], self.prog["erreur"] = d, None
            self._message_prog(texte_ok, "ok_txt")
        else:
            self._message_prog(d.get("erreur") or f"Le relais a répondu {code}.", "danger_txt")
        self._montrer_programmation()

    # -- formulaire
    def corps_formulaire(self):
        """(corps, None) ou (None, phrase) : la tâche décrite par le formulaire."""
        site, action = self.f_site.courant, self.f_action.courant
        if action == "pause" and site in SANS_PAUSE:
            return None, RAISON_SANS_PAUSE
        try:
            corps = corps_tache(site, action, self.f_quand.courant, self.f_heure.text(),
                                [i for i, b in enumerate(self.f_jours) if b.isChecked()], self.f_date.text(),
                                int(self.f_duree.courant) or None)
        except ValueError as ex:
            return None, str(ex)
        return corps, None

    def _maj_formulaire(self):
        regulier = self.f_quand.courant == "regulier"
        self.zone_jours.setVisible(regulier)
        self.f_date.setVisible(not regulier)
        poser_texte(self.t_jours, "Jours" if regulier else "Date")
        pause = self.f_action.courant == "pause"
        self.f_duree.setEnabled(pause)
        self.t_duree.setEnabled(pause)
        self.f_action.boutons["pause"].setEnabled(self.f_site.courant not in SANS_PAUSE)
        self.f_action.boutons["pause"].setToolTip(RAISON_SANS_PAUSE if self.f_site.courant in SANS_PAUSE else "")
        corps, raison = self.corps_formulaire()
        deja = corps is not None and corps == self.prog["derniere_ajoutee"]
        self.b_ajouter.setEnabled(corps is not None and not deja and not self.acces.en_vol("prog_ajout"))
        if raison:
            poser_message(self.message_ajout, raison, "att_txt")
        elif deja:
            poser_message(self.message_ajout, "Tâche ajoutée : change un champ pour en ajouter une autre.", "ok_txt")
        elif self.message_ajout.role != "danger_txt":
            poser_message(self.message_ajout, "")

    def ajouter_tache(self):
        corps, raison = self.corps_formulaire()
        if corps is None or corps == self.prog["derniere_ajoutee"]:
            return
        if self._envoyer("/v3/programmation", corps, self._recu_ajout, corps, cle="prog_ajout"):
            self.b_ajouter.setEnabled(False)

    def _recu_ajout(self, code, d, corps):
        if code == 201 and isinstance(d.get("taches"), list):
            self.prog["liste"], self.prog["erreur"] = d, None
            self.prog["derniere_ajoutee"] = corps
            self.prog["selection"] = d.get("id") or self.prog["selection"]
            poser_message(self.message_ajout, "", "doux")
            self._montrer_programmation()
        else:
            poser_message(self.message_ajout, d.get("erreur") or f"Le relais a répondu {code}.", "danger_txt")
        self._maj_formulaire()

    # ------------------------------------------------------------------ logs
    def choisir_site_logs(self, sid):
        if self.logs_site.courant != sid:                  # appel direct (navigation) : le choix affiché suit
            self.logs_site.courant = sid
            self.logs_site.boutons[sid].setChecked(True)
        self.logs["site"] = sid
        self.logs["appareil"] = None
        self.logs["donnees"] = None
        self.charger_logs()

    def choisir_periode_logs(self, s):
        self.logs["periode"] = s
        self.charger_logs()

    def charger_logs(self):
        a = int(self.horloge())
        de = a - self.logs["periode"]
        self.logs["t"] = self.horloge()
        demande = (self.logs["site"], self.logs["periode"])
        self.logs["demande"] = demande
        self._montrer_logs()
        # une demande d'un ancien choix encore en vol : rien n'est envoyé, sa réponse relancera le choix courant
        self._lire(f"/v3/logs/{quote(self.logs['site'])}?de={de}&a={a}&n={LOGS_N}", self._recu_logs, demande,
                   cle="logs")

    def _recu_logs(self, code, d, demande):
        if demande != (self.logs["site"], self.logs["periode"]):
            if self.vue == "logs" and self.isVisible():        # réponse d'un ancien choix : ignorée, choix courant lu
                self.charger_logs()
            return
        if code == 200 and isinstance(d.get("connexions"), list):
            self.logs["donnees"], self.logs["erreur"] = d, None
        else:
            self.logs["erreur"] = d.get("erreur") or f"Journal illisible ({code})."
        self._montrer_logs()

    def choisir_appareil(self, cle):
        self.logs["appareil"] = cle
        self.tableau_appareils.selection = cle
        self.tableau_appareils.update()
        self._montrer_logs()

    def _montrer_logs(self):
        d = self.logs["donnees"] or {}
        maintenant = self.horloge()
        filtre = self.logs["appareil"]
        connexions = [c for c in d.get("connexions") or [] if isinstance(c, dict)]
        jours = {datetime.fromtimestamp(c["t"]).date() for c in connexions if _num(c.get("t"))}
        par_jour = len(jours) > 1                  # intitulés de jour seulement si la période en couvre plusieurs
        montrees = []
        for i, c in enumerate(connexions):
            app = c.get("appareil") or c.get("ip") or "(inconnu)"
            if filtre is None or app == filtre:
                montrees.append((i, c, app))
        nb_jour = {}
        if par_jour:
            for _i, c, _a in montrees:
                if _num(c.get("t")):
                    k = datetime.fromtimestamp(c["t"]).date()
                    nb_jour[k] = nb_jour.get(k, 0) + 1
        lignes, jour_courant = [], None
        for i, c, app in montrees:
            t = c.get("t")
            if par_jour and _num(t):
                j = datetime.fromtimestamp(t).date()
                if j != jour_courant:
                    jour_courant = j
                    titre = f"{jour_txt(t, maintenant)} · {pluriel(nb_jour.get(j, 0), 'connexion')}"
                    lignes.append({"cle": ("jour", j.isoformat()), "intitule": True, "cellules": {"heure": titre},
                                   "pilules": {"heure": (titre, "eteint")}})
            page = str(c.get("page") or "—")
            bulle_page = BULLE_INCONNUE if page == "(inconnue)" else (BULLE_MASQUEE if page == "(masquée)" else page)
            texte, ton, sens = code_txt(c.get("code"))
            methode = str(c.get("methode") or "")
            proprio = proprietaire_txt(c.get("proprietaire"))
            heure = (datetime.fromtimestamp(t).strftime("%H:%M:%S") if par_jour and _num(t)
                     else heure_txt(t, maintenant, secondes=True))
            lignes.append({"cle": i, "cellules": {"heure": heure, "appareil": app, "page": page,
                                                  "methode": "" if methode == "GET" else methode,
                                                  "ms": duree_ms_txt(c.get("ms"))},
                           "pilules": {"code": (texte, ton)},
                           "tons": {"page": "discret" if page in ("(inconnue)", "(masquée)") else "texte",
                                    "appareil": "doux" if not c.get("appareil") else "texte",
                                    "methode": "discret", "heure": "doux"},
                           "bulles": {"page": bulle_page, "code": sens, "methode": methode,
                                      "appareil": f"{app} · {proprio} · {c.get('ip') or 'adresse inconnue'}"}})
        if self.logs["erreur"]:
            vide = self.logs["erreur"]
        elif self.logs["donnees"] is None:
            vide = "Lecture du journal…"
        else:
            vide = d.get("message") or "Aucune connexion sur cette période."
        self.tableau_logs.vide = vide
        self.tableau_logs.definir(lignes)
        apps = []
        total = sum(a.get("nb") or 0 for a in d.get("appareils") or [] if isinstance(a, dict) and _num(a.get("nb")))
        for a in d.get("appareils") or []:
            if not isinstance(a, dict):
                continue
            cle = a.get("appareil") or a.get("ip") or "(inconnu)"
            part = (a.get("nb") / total) if total and _num(a.get("nb")) else 0
            apps.append({"cle": cle, "cellules": {"appareil": cle, "nb": nombre(a.get("nb")),
                                                  "part": f"{nombre(100 * part, 0)} %",
                                                  "derniere": heure_iso(a.get("derniere"), maintenant)},
                         "tons": {"appareil": "doux" if not a.get("appareil") else "texte"},
                         "part": part,
                         "bulles": {"appareil": f"{cle} · {proprietaire_txt(a.get('proprietaire'))} · "
                                                f"{a.get('ip') or 'adresse inconnue'}"}})
        self.tableau_appareils.vide = "Aucun appareil." if self.logs["donnees"] is not None else "…"
        self.tableau_appareils.definir(apps)
        self.tableau_appareils.selection = filtre
        nom = NOMS.get(self.logs["site"], "")
        self.carte_logs.definir_titre(f"Connexions · {nom}" + (f" · {filtre}" if filtre else ""))
        nb = d.get("nb")
        etiquette = ""
        if self.logs["donnees"] is not None:
            etiquette = pluriel(len(montrees), "connexion") + (" (les plus récentes)" if d.get("tronque") else "")
        self.poser_etiquette(self.carte_logs, etiquette)
        self.poser_etiquette(self.carte_appareils, pluriel(len(apps), "appareil") if self.logs["donnees"] else "")
        self._montrer_cartes_logs(connexions, maintenant)
        msg = ""
        if self.logs["donnees"] is not None:
            if d.get("installe") is False:
                msg = d.get("message") or "Journal pas encore installé sur ce site."
            elif d.get("tronque"):
                msg = f"Seules les {nombre(nb)} connexions les plus récentes de la période sont montrées."
        poser_message(self.message_logs, msg, "att_txt" if d.get("installe") is False else "doux")
        self.message_logs.setVisible(bool(msg))
        self._statut()

    def _montrer_cartes_logs(self, connexions, maintenant):
        c = self.cartes_logs
        if self.logs["donnees"] is None:
            for k in c.values():
                k.montrer("—", "", "lecture…" if not self.logs["erreur"] else "illisible", [""])
            return
        r = resume_logs(connexions, maintenant)
        periode = dict(PERIODES_LOGS).get(str(self.logs["periode"]), "")
        c["nb"].montrer(nombre(r["nb"]), "", f"sur {periode}",
                        [f"dont {nombre(r['heure'])} dans la dernière heure" if r["nb"] else "aucune"])
        c["appareils"].montrer(nombre(r["appareils"]), "", "différents",
                               [f"le plus actif : {r['plus_actif'][0]} ({nombre(r['plus_actif'][1])})"
                                if r["plus_actif"] else ""])
        part = f"{nombre(100 * r['erreurs'] / r['nb'], 0)} % des connexions" if r["nb"] else ""
        c["erreurs"].montrer(nombre(r["erreurs"]), "", "codes 400 et plus", [part])
        if r["mediane"] is None:
            c["duree"].montrer("—", "", "médiane", [""])
        else:
            v = duree_ms_txt(r["mediane"]).split(" ")
            c["duree"].montrer(v[0], v[1], "médiane", [f"le plus lent : {duree_ms_txt(r['max'])}"])

    # ------------------------------------------------------------------ incidents + historique
    def choisir_jours_incidents(self, j):
        self.inc["jours"] = j
        self.charger_incidents()

    def charger_incidents(self):
        self.inc["t"] = self.horloge()
        j = self.inc["jours"]
        self._montrer_incidents()
        self._lire(f"/v2/incidents?jours={j}", self._recu_incidents, j, cle="incidents")
        self._lire(f"/v2/historique?jours={j}", self._recu_historique, j, cle="historique")

    def _recu_incidents(self, code, d, j):
        if j != self.inc["jours"]:
            if self.vue == "incidents" and self.isVisible():
                self.charger_incidents()
            return
        if code == 200 and isinstance(d.get("sites"), list):
            self.inc["incidents"], self.inc["erreur"] = d, None
        else:
            self.inc["erreur"] = d.get("erreur") or f"Incidents illisibles ({code})."
        self._montrer_incidents()

    def _recu_historique(self, code, d, j):
        if j != self.inc["jours"]:
            if self.vue == "incidents" and self.isVisible() and not self.acces.en_vol("historique"):
                self._lire(f"/v2/historique?jours={self.inc['jours']}", self._recu_historique, self.inc["jours"],
                           cle="historique")
            return
        if code == 200 and isinstance(d.get("evenements"), list):
            self.inc["historique"] = d
        else:
            self.inc["erreur"] = d.get("erreur") or f"Historique illisible ({code})."
        self._montrer_incidents()
        if self.vue == "etat":
            self._maj_fiche()                # attribution de la pastille (qui_a_voulu lit l'historique)

    def choisir_site_incidents(self, sid):
        self.inc["site"] = sid if sid in NOMS else None
        if self.inc["site"] is None:
            self.tableau_dispo.selection = None
            self.tableau_dispo.update()
        self._montrer_incidents()

    def _montrer_incidents(self):
        maintenant = self.horloge()
        d = self.inc["incidents"] or {}
        filtre = self.inc["site"]
        par_id = {s.get("id"): s for s in d.get("sites") or [] if isinstance(s, dict)}
        dispo, pannes = [], []
        for sid in ORDRE_SITES:
            s = par_id.get(sid)
            if s is None:
                continue
            dp = s.get("disponibilite")
            ton = "texte" if not _num(dp) else ("ok_txt" if dp >= 99.5 else ("att_txt" if dp >= 95 else
                                                                               "danger_txt"))
            hors = s.get("minutes_hors_ligne")
            dispo.append({"cle": sid, "fort": True,
                          "cellules": {"site": NOMS[sid], "dispo": f"{nombre(dp, 2)} %" if _num(dp) else "—",
                                       "nb": nombre(s.get("nb")),
                                       "hors": duree_txt(hors * 60) if _num(hors) else "—",
                                       "depuis": heure_iso(s.get("surveille_depuis"), maintenant)},
                          "tons": {"dispo": ton}})
            if filtre is not None and sid != filtre:
                continue
            for i in s.get("incidents") or []:
                if not isinstance(i, dict):
                    continue
                cause = i.get("cause")
                mot, ton_c = CAUSES.get(cause, (str(cause or "—"), "doux"))
                dm = i.get("duree_min")
                pannes.append((instant(i.get("debut")) or 0, {
                    "cle": f"{sid}:{i.get('debut')}:{len(pannes)}",
                    "cellules": {"debut": heure_iso(i.get("debut"), maintenant), "site": NOMS[sid],
                                 "duree": duree_txt(dm * 60) if _num(dm) else "en cours",
                                 "action": str(i.get("action") or "—")},
                    "pilules": {"cause": (mot, ton_c)}}))
        pannes.sort(key=lambda x: x[0], reverse=True)
        vide = self.inc["erreur"] or ("Lecture des incidents…" if self.inc["incidents"] is None else "")
        self.tableau_dispo.vide = vide or "Aucun site surveillé."
        self.tableau_dispo.definir(dispo)
        self.tableau_dispo.selection = filtre
        self.tableau_pannes.vide = vide or "Aucun arrêt sur cette période."
        self.tableau_pannes.definir([p for _t, p in pannes])
        self.carte_pannes.definir_titre("Arrêts et pannes" + (f" · {NOMS[filtre]}" if filtre else ""))
        self.poser_etiquette(self.carte_pannes, pluriel(len(pannes), "arrêt") if self.inc["incidents"] else "")
        h = self.inc["historique"] or {}
        histo = []
        for k, e in enumerate(h.get("evenements") or []):
            if not isinstance(e, dict) or (filtre is not None and e.get("site") != filtre):
                continue
            qui, ton_q = QUI.get(e.get("qui"), (str(e.get("qui") or "?"), "doux"))
            res, ton_r = RESULTATS.get(e.get("resultat"), (str(e.get("resultat") or "—"), "doux"))
            quoi = str(e.get("quoi") or "—")
            histo.append({"cle": k, "cellules": {"quand": heure_iso(e.get("quand"), maintenant), "quoi": quoi},
                          "pilules": {"qui": (qui, ton_q), "res": (res, ton_r)},
                          "bulles": {"quoi": quoi + (f" · {e['detail']}" if e.get("detail") else "")}})
        self.tableau_histo.vide = self.inc["erreur"] or ("Lecture de l'historique…" if not self.inc["historique"]
                                                         else "Aucune action sur cette période.")
        self.tableau_histo.definir(histo)
        self.carte_histo.definir_titre("Historique des actions" + (f" · {NOMS[filtre]}" if filtre else ""))
        self.poser_etiquette(self.carte_histo, pluriel(len(histo), "événement") if self.inc["historique"] else "")
        self.poser_etiquette(self.carte_dispo, f"{self.inc['jours']} derniers jours")
        self._statut()

    # ------------------------------------------------------------------ ligne d'état
    def _statut(self):
        t, r = "", "doux"
        if self.vue == "etat":
            if not self.etat.donnees:
                t = "Lecture de l'état des sites…"
            else:
                etats = self.etats()
                n = sum(1 for _s, e in etats.values() if e["code"] == "en_ligne")
                rel = (self.etat.donnees or {}).get("t")
                t = f"{n} / 4 en ligne" + (f" · relevé à {heure_txt(rel, secondes=True)}" if _num(rel) else "")
        elif self.vue == "programmation":
            if self.prog["erreur"]:
                t, r = self.prog["erreur"], "danger_txt"
            elif self.prog["liste"] is not None:
                t = f"heure du relais {heure_iso(self.prog['liste'].get('heure'))}"
        elif self.vue == "logs":
            if self.logs["erreur"]:
                t, r = self.logs["erreur"], "danger_txt"
            elif self.logs["donnees"] is not None:
                t = f"lu à {heure_txt(self.logs['t'], secondes=True)}"
        elif self.inc["erreur"]:
            t, r = self.inc["erreur"], "danger_txt"
        if self.statut.role != r:
            self.statut.definir_role(r)
        if self.statut.text() != t:
            self.statut.setText(t)


def poser_message(w, texte, role="doux"):
    if w.role != role:
        w.definir_role(role)
    if w.text() != texte:
        w.setText(texte)
