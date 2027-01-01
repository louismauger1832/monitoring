"""Onglet Tailscale de Monitoring 3.0 (J4 lot A2, 24/12/2026) : qui est là, appareils, adresses à copier.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoin 10 ; plan § B.5) : voir qui est en ligne, les adresses des appareils (et les copier pour un
  ssh, un partage, une config), à qui ils sont, depuis quand on ne les a pas vus, et qui utilise ses sites en ce
  moment ; de là, aller aux journaux de connexions des sites (onglet Sites, sous-onglet Logs).
  Ce qui ne doit jamais arriver : une adresse e-mail affichée ; une ligne qui bouge sous la souris (Louis vise
  « Copier » quand un appareil se connecte) ; une demande au relais quand l'onglet n'est pas affiché.
  Règles toujours vraies :
    1. Le propriétaire est un nom, jamais une adresse e-mail : coupé avant « @ » (le relais le fait déjà ; refait ici).
    2. Ordre fixe (serveurs, puis appareils, par nom) ; tant que la souris est sur une liste, aucune ligne ne bouge :
       un appareil parti reste grisé à sa place, un nouveau s'ajoute en bas ; tout se range quand la souris sort.
    3. « Vu il y a » se compte sur l'horloge du SERVEUR (âge donné par le relais + temps écoulé depuis la réponse) :
       une horloge de PC décalée ne fausse rien.
    4. Le réseau passe par le client commun (requetes.Acces) ; lecture seulement onglet affiché, toutes les 30 s
       (le relais garde `tailscale status` 60 s), au plus une demande en vol.
  Architecture : une liste de lignes-widgets gardées par clé (ListeStable, partagée avec l'onglet Système) : chaque
  ligne est mise à jour sur place, la liste n'est refaite que si l'ensemble des clés change et que la souris n'est
  pas dessus (comparé à : Tableau dessiné de ui/listes.py, rejeté car sans bouton par ligne ; liste refaite à chaque
  réponse, rejetée car les boutons sautent sous la souris).
J22 (Louis, 01/01/2027) : « l'adresse IP est cachée par le petit truc copier » ; un appareil partagé montrait le
nom du compte qui l'a partagé, pas celui de son vrai utilisateur (exemple : « pc-exemple » affiché « Prénom Nom ») ;
« pouvoir modifier les noms et les types (partagé, iPhone, Windows…) depuis l'appli ». Règles ajoutées :
    5. L'adresse est TOUJOURS entière : sa place a la largeur fixe d'une adresse IPv4 complète (jamais réduite) ;
       les icônes « copier » et « modifier » ont chacune leur place réservée, à droite de l'adresse, et ne sont
       visibles qu'au survol de la ligne (cachées, elles gardent leur place : rien ne bouge au survol).
    6. Nom et type choisis par Louis : gardés par le SERVEUR (POST /v3/tailscale/appareil, lot S4 : partagés par
       ses deux PC), relus par GET /v3/tailscale (`nom_choisi`, `type_choisi`) ; rien n'est changé dans Tailscale.
       Le nom Tailscale reste visible dans le détail quand un nom est choisi. Sans `id` (relais d'avant le J22),
       « modifier » est grisé avec la raison.
    7. La fiche « Modifier » s'ouvre dans la colonne de gauche (à la place de « Connectés maintenant »), loin de
       l'icône cliquée : le 2e clic d'un double-clic retombe sur la même icône (même action). Trois boutons à place
       fixe (Enregistrer, Annuler, Nom d'origine) ; un seul envoi en vol (clé « ts_appareil »), Enregistrer grisé
       pendant. L'envoi est idempotent (poser un nom) : un nouvel essai après une panne réseau ne fait jamais de
       doublon. Le résultat affiché est la réponse du relais, puis une relecture du GET.
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import time
from datetime import datetime

from PySide6.QtCore import QByteArray, QEvent, QObject, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QFontMetricsF, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from .page_processus import conf_de, fenetre_reduite
from .requetes import DELAI_ORDRE_S, Acces, en_dict
from .ui import cartes, theme
from .ui.cartes import TexteStatut
from .ui.theme import duree_txt, pluriel
from .vue_ensemble import borner

PERIODE_S = 30.0
MAX_INFO = 30                    # listes d'information (appareils, gardiens) : lignes montrées au plus
LOT_S = 0.015                    # ListeStable : lignes posées pendant 15 ms au plus par tour de boucle (toutes listes)
COPIE_MS = 1800                  # « Copié » reste affiché 1,8 s sur le bouton
OS_TXT = {"windows": "Windows", "linux": "Linux", "ios": "iPhone", "android": "Android", "macos": "Mac"}
SITES_TXT = {"devis": "devis", "famille": "site familial", "site": "site familial", "orbit": "Orbit",
             "cloud": "cloud"}


TYPES = (("windows", "Windows"), ("iphone", "iPhone"), ("ipad", "iPad"), ("android", "Android"), ("linux", "Linux"),
         ("mac", "Mac"), ("partage", "Partagé"), ("autre", "Autre"))
TYPE_TXT = dict(TYPES)
TYPE_DE_OS = {"windows": "windows", "ios": "iphone", "ipados": "ipad", "android": "android", "linux": "linux",
              "macos": "mac", "darwin": "mac"}
NOM_MAX = 40
RAISON_SANS_ID = "Le relais ne donne pas encore l'identifiant de l'appareil (mise à jour du relais J22 à installer)."

# Icônes 24 × 24, trait 1,5, même dessin que ui/icones.py (jeu propre à cet onglet : types d'appareils, copier, modifier)
ICONES = {
    "windows": '<path d="M4 5.5l7-1v7H4ZM13 4.2l7-1v8.3h-7ZM4 12.5h7v7l-7-1ZM13 12.5h7v8.3l-7-1Z"/>',
    "iphone": '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M10.5 18.5h3"/>',
    "ipad": '<rect x="4.5" y="3" width="15" height="18" rx="2"/><path d="M10.5 18h3"/>',
    "android": '<rect x="6" y="9" width="12" height="10" rx="2"/><path d="M6 9a6 5 0 0 1 12 0M8.5 5l1.2 2M15.5 5l-1.2 2"/>'
               '<circle cx="9.7" cy="12.5" r=".7" fill="currentColor" stroke="none"/><circle cx="14.3" cy="12.5" r=".7" '
               'fill="currentColor" stroke="none"/>',
    "linux": '<rect x="3" y="4.5" width="18" height="14" rx="2"/><path d="M6.5 9l2.5 2.5-2.5 2.5M11 14.5h5M8 21h8"/>',
    "mac": '<rect x="5" y="5" width="14" height="10" rx="1.5"/><path d="M2.5 18.5h19l-1.5-2.5h-16Z"/>',
    "partage": '<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19c.6-3.3 2.8-5 5.5-5s4.9 1.7 5.5 5"/><circle cx="17" cy="9.5" '
               'r="2.3"/><path d="M16 14.2c2.5-.2 4.2 1.3 4.6 4"/>',
    "autre": '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.6v.5"/>'
             '<circle cx="12" cy="16.8" r=".6" fill="currentColor"/>',
    "serveur": '<rect x="4" y="3.5" width="16" height="7" rx="1.5"/><rect x="4" y="13.5" width="16" height="7" rx="1.5"/>'
               '<circle cx="8" cy="7" r=".8" fill="currentColor" stroke="none"/><circle cx="8" cy="17" r=".8" '
               'fill="currentColor" stroke="none"/><path d="M12 7h4.5M12 17h4.5"/>',
    "copier": '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 '
              '1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
    "copie": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "modifier": '<path d="M4.5 19.5l1-4.2L15.8 5a2 2 0 0 1 2.9 0l.3.3a2 2 0 0 1 0 2.9L8.7 18.5Z"/><path d="M13.8 7l3.2 '
                '3.2"/>',
}
_cache_icones = {}


def icone(nom, couleur, taille=20, ratio=1.0):
    """QPixmap de l'icône `nom` (ICONES) à la couleur donnée (QColor), gardée en cache."""
    couleur = QColor(couleur)
    cle = (nom, couleur.rgba(), taille, round(ratio, 2))
    pm = _cache_icones.get(cle)
    if pm is not None:
        return pm
    c = couleur.name(QColor.NameFormat.HexRgb)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="1.5" '
           f'stroke-linecap="round" stroke-linejoin="round">' + ICONES.get(nom, ICONES["autre"]).replace(
               "currentColor", c) + "</svg>")
    cote = int(round(taille * ratio))
    img = QImage(cote, cote, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if couleur.alpha() < 255:
        p.setOpacity(couleur.alphaF())
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(p, QRectF(0, 0, cote, cote))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    if len(_cache_icones) > 300:
        _cache_icones.clear()
    _cache_icones[cle] = pm
    return pm


def type_de(a):
    """Type affiché : celui choisi par Louis, sinon déduit du système (serveur : icône serveur)."""
    t = a.get("type_choisi")
    if t in TYPE_TXT:
        return t
    if a.get("role") == "serveur":
        return "serveur"
    return TYPE_DE_OS.get(str(a.get("os") or "").lower(), "autre")


def nom_affiche(a):
    """Nom choisi par Louis s'il y en a un (règle 6), sinon le nom Tailscale."""
    n = a.get("nom_choisi")
    if isinstance(n, str) and n.strip():
        return n.strip()
    return str(a.get("nom") or "?")


def nom_propre(texte):
    """Nom tapé -> nom envoyé : espaces de bord retirés, caractères de contrôle retirés, 40 caractères au plus ;
    vide -> None (= le nom Tailscale)."""
    t = "".join(ch for ch in str(texte or "") if ch.isprintable()).strip()[:NOM_MAX]
    return t or None


# ------------------------------------------------------------------ formats (purs)
def proprietaire(p):
    """Nom du propriétaire, jamais une adresse e-mail (règle 1)."""
    p = str(p or "").strip()
    if "@" in p:
        p = p.split("@", 1)[0].strip()
    return p or "—"


def iso(t):
    """Epoch d'une heure ISO locale du relais (« 2026-12-24T22:37:21 »), ou None."""
    if not isinstance(t, str) or not t:
        return None
    try:
        return datetime.fromisoformat(t).timestamp()
    except ValueError:
        return None


def heure_courte(t):
    e = iso(t) if isinstance(t, str) else t
    if not isinstance(e, (int, float)):
        return "—"
    d = datetime.fromtimestamp(e)
    return d.strftime("%H:%M") if d.date() == datetime.now().date() else d.strftime("%d/%m %H:%M")


def il_y_a(s):
    """« à l'instant », « il y a 12 min », « il y a 3 h 05 », « il y a 2 j 4 h »."""
    if not isinstance(s, (int, float)) or isinstance(s, bool):
        return "jamais vu"
    if s < 60:
        return "à l'instant"
    return "il y a " + duree_txt(s)


def cle_ordre(a):
    """Règle 2 : serveurs d'abord, puis par nom (jamais par état : un appareil qui se connecte ne bouge pas)."""
    return (0 if a.get("role") == "serveur" else 1, str(a.get("nom") or "").lower(), str(a.get("ip") or ""))


def texte_presence(a, ecoule=0.0):
    """(texte, ton de la pastille) de la ligne d'un appareil ; ecoule = secondes depuis la réponse du relais."""
    if a.get("en_ligne"):
        return ("en ligne · échange avec le serveur" if a.get("actif") else "en ligne"), "ok"
    s = a.get("vu_il_y_a_s")
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return "hors ligne · vu " + il_y_a(s + ecoule), "eteint"
    return "hors ligne", "eteint"


def detail_appareil(a, ecoule=0.0):
    """L'état d'abord (jamais coupé par « … » dans une fenêtre étroite), puis le nom Tailscale si Louis en a choisi
    un autre (sinon le propriétaire du compte), partage, type."""
    choisi = nom_affiche(a) != str(a.get("nom") or "?")
    morceaux = [texte_presence(a, ecoule)[0],
                f"nom Tailscale {a.get('nom')}" if choisi else proprietaire(a.get("proprietaire"))]
    if a.get("partage") and a.get("type_choisi") != "partage":
        morceaux.append("partagé")
    t = a.get("type_choisi")
    if t in TYPE_TXT:
        morceaux.append(TYPE_TXT[t])
    else:
        os_ = OS_TXT.get(str(a.get("os") or "").lower(), a.get("os") or "")
        if os_:
            morceaux.append(os_)
    return " · ".join(m for m in morceaux if m)


def detail_connecte(c, heure_rep, ecoule=0.0):
    """« Louis · Tailscale, devis, Orbit · il y a 2 min »."""
    pourquoi = []
    for p in c.get("pourquoi") or []:
        p = str(p)
        if p == "tailscale":
            pourquoi.append("échange avec le serveur")
        elif p.startswith("site:"):
            pourquoi.append(SITES_TXT.get(p[5:], p[5:]))
    t, h = iso(c.get("derniere")), iso(heure_rep)
    age = (h - t + ecoule) if (t is not None and h is not None) else None
    morceaux = [proprietaire(c.get("proprietaire"))]
    if pourquoi:
        morceaux.append(", ".join(pourquoi))
    if age is not None:
        morceaux.append(il_y_a(max(0.0, age)))
    return " · ".join(morceaux)


# ------------------------------------------------------------------ liste stable (partagée avec l'onglet Système)
class ListeStable(QWidget):
    """Lignes-widgets gardées par clé, dans un ordre qui ne bouge jamais sous la souris (règle 2).

    fabrique(cle) -> widget ayant .maj(donnee) et .griser(oui) ; definir([(cle, donnee)]) dans l'ordre naturel.
    colonnes=2 : deux colonnes (ui.cartes.Lignes). Défile si la carte est trop petite."""

    def __init__(self, fabrique, colonnes=1, vide="Lecture…", defile=True, differer=False, max_lignes=None,
                 parent=None):
        super().__init__(parent)
        self.fabrique, self.colonnes = fabrique, colonnes
        self.cles = []                 # ordre affiché
        self.lignes = {}               # cle -> widget
        self.partis = set()            # affichées mais absentes de la dernière réponse (pendant le gel)
        self._dernier = []             # dernière demande (rejouée quand la souris sort)
        self._donnees = {}
        self.poses = 0                 # lignes déjà posées dans self.boite (les suivantes viennent par lots)
        self._gen = 0
        self.differer = differer       # True : même le 1er lot vient au tour suivant (vue ouverte d'abord, J6 D3)
        # Lignes montrées au plus (None : toutes). Seulement pour une liste où ce qui est caché n'a AUCUNE
        # conséquence (appareils, gardiens) ; jamais pour des notes ou le coffre, qu'on doit pouvoir ouvrir.
        self.max_lignes = max_lignes
        self.nb_refaites = 0           # combien de fois la liste a été refaite (tests)
        lay = QGridLayout(self)                # message « vide » et lignes dans la MÊME case : rien ne saute
        lay.setContentsMargins(0, 0, 0, 0)
        self.vide = cartes.Texte(vide, "doux", 13, 500)
        self.vide.setWordWrap(True)
        lay.addWidget(self.vide, 0, 0, Qt.AlignmentFlag.AlignTop)
        self.boite = cartes.Lignes(colonnes)
        if defile:
            self.zone = QScrollArea()
            self.zone.setWidgetResizable(True)
            self.zone.setFrameShape(QScrollArea.Shape.NoFrame)
            self.zone.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.zone.setWidget(self._enveloppe(self.boite))
            self.porte = self.zone
        else:
            self.zone = None
            self.porte = self._enveloppe(self.boite)
        lay.addWidget(self.porte, 0, 0)
        self.porte.hide()
        self.reste = cartes.TexteLeger("", "discret", 12, 500)
        self.reste.hide()
        lay.addWidget(self.reste, 1, 0)
        lay.setRowStretch(0, 1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    @staticmethod
    def _enveloppe(boite):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(0)
        v.addWidget(boite)
        v.addStretch(1)
        return w

    def gele(self):
        return self.underMouse() or any(w.underMouse() for w in self.lignes.values())

    def definir_vide(self, texte):
        self.vide.setText(texte)

    def definir(self, items, geler=False):
        """geler=True : comme si la souris était sur la liste (ligne supprimée par un clic : elle reste grisée à sa
        place, la ligne suivante ne remonte pas sous le curseur) ; tout se range quand la souris sort ou au
        prochain definir() non gelé."""
        items = [(k, d) for k, d in items]
        cache = max(0, len(items) - self.max_lignes) if self.max_lignes else 0
        if cache:                    # J6, D3 : liste d'information géante : les suivantes ne sont pas montrées,
            items = items[:self.max_lignes]     # et c'est dit
        t = f"… et {cache} autre{'s' if cache > 1 else ''}, non affichée{'s' if cache > 1 else ''}" if cache else ""
        if self.reste.text() != t:
            self.reste.setText(t)
        self.reste.setVisible(bool(cache))
        self._dernier = items
        cles = [k for k, _ in items]
        donnees = dict(items)
        self._donnees = donnees
        if geler or self.gele():
            nouveaux = [k for k in cles if k not in self.cles]
            self.cles += nouveaux
            self.partis = {k for k in self.cles if k not in donnees}
        elif cles != self.cles or self.partis:
            self._refaire(cles)
        for k in self.cles[:self.poses]:
            self._remplir(k)
        if self.differer and self.poses < len(self.cles):
            g = self._gen
            QTimer.singleShot(0, self, lambda: self._poser_suite(g))
        else:
            self._poser_suite()
        self.porte.setVisible(bool(self.cles))
        self.vide.setVisible(not self.cles)

    def _remplir(self, k):
        w = self.lignes[k]
        if k in self._donnees:
            w.maj(self._donnees[k])
        w.griser(k in self.partis)

    def _poser_suite(self, gen=None):
        """Les lignes pas encore posées attendent dans LE poseur commun (une seule file pour toutes les listes)."""
        if self.poses < len(self.cles):
            POSEUR.attendre(self)

    def _poser_lot(self, fin):
        """Pose des lignes jusqu'à l'heure `fin` (perf_counter). Rend True quand tout est posé."""
        while self.poses < len(self.cles):
            if time.perf_counter() >= fin:
                return False
            k = self.cles[self.poses]
            w = self.lignes.get(k)
            if w is None:
                w = self.lignes[k] = self.fabrique(k)
            self.boite.ajouter(w)
            w.show()
            self._remplir(k)
            self.poses += 1
        return True

    def _refaire(self, cles):
        self.nb_refaites += 1
        self._gen += 1
        self.boite = cartes.Lignes(self.colonnes)
        garder = set(cles)
        for k, w in list(self.lignes.items()):
            if k not in garder:
                w.hide()
                w.deleteLater()
                del self.lignes[k]
            else:
                w.hide()
                w.setParent(self)    # détachée de l'ancienne boîte (détruite avec elle), reposée dans l'ordre
        self.cles, self.partis, self.poses = list(cles), set(), 0
        if self.zone is not None:
            self.zone.setWidget(self._enveloppe(self.boite))      # l'ancienne enveloppe est détruite par Qt
        else:
            vieille, self.porte = self.porte, self._enveloppe(self.boite)
            self.layout().replaceWidget(vieille, self.porte)
            vieille.hide()
            vieille.deleteLater()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        if self.partis or [k for k, _ in self._dernier] != self.cles:
            QTimer.singleShot(0, self._ranger)

    def _ranger(self):
        if not self.gele():
            self.definir(self._dernier)


class _Poseur(QObject):
    """File commune des lignes à poser (J6, D3) : 300 appareils reçus d'un coup gelaient l'onglet 3 s. Toutes les
    listes réunies ne posent que pendant LOT_S par tour de boucle (deux listes qui reçoivent ensemble ne doublent pas
    le temps du tour) ; la suite vient aux tours suivants, en bas des listes. Une fenêtre de budget ouverte depuis
    moins de LOT_S + 10 ms est celle du même tour."""

    def __init__(self):
        super().__init__()
        self.file = []
        self.fin = 0.0
        self.prevu = False

    def attendre(self, liste):
        if liste not in self.file:
            self.file.append(liste)
        self.tourner()

    def tourner(self):
        self.prevu = False
        m = time.perf_counter()
        if m > self.fin + 0.010:
            self.fin = m + LOT_S                  # nouveau tour : nouveau budget
        while self.file:
            liste = self.file[0]
            try:
                fini = liste._poser_lot(self.fin)
            except RuntimeError:                  # liste détruite entre-temps
                fini = True
            if not fini:
                break
            self.file.pop(0)
        if self.file and not self.prevu:
            self.prevu = True
            QTimer.singleShot(0, self.tourner)


POSEUR = _Poseur()


def place_etiquette(carte):
    """(bord droit du titre, largeur laissée au texte de l'étiquette), selon le dessin de ui.cartes.Carte (pâle :
    pilule de 18 px de marge ; néo-terminal : « [ texte ] » après un filet d'au moins 8 px)."""
    W = carte.width()
    fmt, fmg = QFontMetricsF(carte.f_titre), QFontMetricsF(carte.f_tag)
    if theme.est_vif():
        droite = 20 + fmt.horizontalAdvance(carte.titre)
        return droite, W - 12 - droite - 16 - fmg.horizontalAdvance("[  ]")
    pc = theme.m("carte_pad_c")
    droite = pc + fmt.horizontalAdvance(carte.titre)
    return droite, W - pc - droite - 10 - 18


def ajuster_etiquette(carte):
    """L'étiquette ne croise jamais le titre : coupée par « … », retirée s'il ne reste pas la place d'un mot."""
    plein = getattr(carte, "etiquette_pleine", None)
    if carte.legende:
        return
    t = None
    if plein:
        _d, dispo = place_etiquette(carte)
        fm = QFontMetricsF(carte.f_tag)
        t = plein if fm.horizontalAdvance(plein) <= dispo else fm.elidedText(plein, Qt.TextElideMode.ElideRight,
                                                                               max(0, dispo))
        if len(t.replace("…", "").strip()) < 3:
            t = None
    if t != carte.etiquette:
        carte.definir_etiquette(t)


def poser_etiquette(carte, texte):
    carte.etiquette_pleine = texte
    ajuster_etiquette(carte)


class _Ajusteur(QObject):
    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Resize:
            ajuster_etiquette(obj)
        return False


def suivre_etiquettes(parent, cartes_):
    """Étiquettes des cartes ajustées à chaque redimensionnement et changement de thème."""
    filtre = _Ajusteur(parent)
    for c in cartes_:
        if not hasattr(c, "etiquette_pleine"):
            c.etiquette_pleine = c.etiquette
        c.installEventFilter(filtre)
        theme.coller(c, lambda *_a, c=c: ajuster_etiquette(c))
    return filtre


def poser_role(w, role):
    """Couleur (jeton) d'un TexteLeger : repeint seulement si elle change."""
    if w.role != role:
        w.role = role
        w.update()


def largeur_adresse(w):
    """TexteLeger d'adresse : largeur d'une adresse IPv4 complète (il ne se réduit pas à rien dans la ligne ; J22 :
    politique Fixed, sinon la mise en page ignore ce minimum)."""
    w.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    w.setMinimumWidth(int(w.fm.horizontalAdvance("100.100.100.100")) + 4)
    theme.coller(w, lambda *_a: w.setMinimumWidth(int(w.fm.horizontalAdvance("100.100.100.100")) + 4))
    return w


class BoutonFixe(cartes.Bouton):
    """Bouton du thème dont la largeur est celle du plus long de ses textes possibles, reposée à chaque changement
    de texte ou de thème (Bouton._theme remet une largeur minimale : sans cela le bouton rétrécit sous la souris)."""

    def __init__(self, texte, textes, genre="", parent=None):
        self.textes = tuple(textes)
        super().__init__(texte, genre, parent)

    def _theme(self, *_a):
        super()._theme()
        fm = QFontMetrics(self.font())
        self.setFixedWidth(max(fm.horizontalAdvance(f"[ {t} ]" if theme.est_vif() else t) for t in self.textes) + 34)


class BoutonCopier(BoutonFixe):
    """« Copier » -> « Copié » 1,8 s, même largeur (rien ne bouge). Texte ordinaire, pas un secret. Utilisé par
    l'onglet Système (empreinte sha256) ; les lignes d'appareils ont une icône (BoutonIcone)."""

    def __init__(self, parent=None):
        super().__init__("Copier", ("Copier", "Copié"), "", parent)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(lambda: self.definir_texte("Copier"))

    def montrer_copie(self):
        self.definir_texte("Copié")
        self._t.start(COPIE_MS)


class BoutonIcone(QPushButton):
    """Petit bouton-icône (copier, modifier) : 30 × 30, sans texte, l'icône prend la couleur du thème (accent au
    survol, discret grisé). Caché, il garde sa place (règle 5 : rien ne bouge au survol de la ligne)."""
    COTE = 30
    TEXTES = {"copier": "Copier", "copie": "Copié", "modifier": "Modifier"}

    def __init__(self, nom, bulle, parent=None):
        super().__init__(parent)
        self.nom = nom
        self.texte = self.TEXTES.get(nom, nom)          # ce que dit l'icône (tests, lecteurs d'écran)
        self.setAccessibleName(self.texte)
        self.setFixedSize(self.COTE, self.COTE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(bulle)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFlat(True)
        sp = self.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.setSizePolicy(sp)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")
        theme.coller(self, lambda *_a: self.update())

    def poser_icone(self, nom):
        if nom != self.nom:
            self.nom = nom
            self.texte = self.TEXTES.get(nom, nom)
            self.setAccessibleName(self.texte)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        survol = self.underMouse() and self.isEnabled()
        if survol:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.alpha(theme.c("accent"), .16))
            p.drawRoundedRect(r, 0 if theme.est_vif() else 8, 0 if theme.est_vif() else 8)
        coul = theme.c("accent_txt" if survol else ("doux" if self.isEnabled() else "eteint_txt"))
        pm = icone(self.nom, coul, 18, self.devicePixelRatioF())
        p.drawPixmap(int((self.width() - 18) / 2), int((self.height() - 18) / 2), pm)
        p.end()


class IconeType(QWidget):
    """Icône du type de l'appareil (26 px) avec la pastille de présence dans le coin (règle 6 : icône selon le type
    choisi)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.type, self.ton = "autre", "eteint"
        self.setFixedSize(30, 30)
        theme.coller(self, lambda *_a: self.update())

    def definir(self, typ, ton):
        if (typ, ton) != (self.type, self.ton):
            self.type, self.ton = typ, ton
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        coul = theme.c("texte" if self.ton == "ok" else "doux")
        p.drawPixmap(1, 2, icone(self.type, coul, 24, self.devicePixelRatioF()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c("carte_fond") if not theme.est_vif() else theme.c("surface"))
        p.drawEllipse(QRectF(19, 19, 11, 11))
        p.setBrush(theme.c(self.ton))
        p.drawEllipse(QRectF(21, 21, 7, 7))
        p.end()


class LigneAppareil(QWidget):
    """Icône du type + présence · nom + détail · adresse (largeur fixe, jamais cachée) · copier · modifier (icônes
    visibles au survol de la ligne seulement, places réservées)."""

    def __init__(self, cle, parent=None, modifier=None):
        super().__init__(parent)
        self.cle = cle
        self.ip = ""
        self.ident = None
        self.rappel_modifier = modifier
        self.survol = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.icone = IconeType()
        lay.addWidget(self.icone, 0, Qt.AlignmentFlag.AlignVCenter)
        tx = QVBoxLayout()
        tx.setSpacing(0)
        self.nom = cartes.TexteLeger("", "texte", "texte_px", 600)       # peint : 3 fois moins cher qu'un QLabel
        self.detail = cartes.TexteLeger("", "doux", 12.5, 500)
        tx.addStretch(1)
        tx.addWidget(self.nom)
        tx.addWidget(self.detail)
        tx.addStretch(1)
        lay.addLayout(tx, 1)
        self.adresse = cartes.TexteLeger("", "texte", 13, 500, "mono")
        self._largeur_adresse()
        theme.coller(self.adresse, lambda *_a: self._largeur_adresse())
        lay.addWidget(self.adresse, 0, Qt.AlignmentFlag.AlignVCenter)
        self.copier = BoutonIcone("copier", "Copier l'adresse Tailscale")
        self.copier.clicked.connect(self.copier_adresse)
        lay.addWidget(self.copier, 0, Qt.AlignmentFlag.AlignVCenter)
        self.modifier = BoutonIcone("modifier", "Modifier le nom affiché et le type")
        self.modifier.clicked.connect(self._modifier)
        lay.addWidget(self.modifier, 0, Qt.AlignmentFlag.AlignVCenter)
        self._t_copie = QTimer(self)
        self._t_copie.setSingleShot(True)
        self._t_copie.timeout.connect(lambda: self.copier.poser_icone("copier"))
        self._gris = None
        self._montrer_icones(False)

    def _largeur_adresse(self):
        """Règle 5 : largeur FIXE d'une adresse IPv4 complète (ni réduite par la mise en page, ni recouverte). La
        politique doit être Fixed : avec celle de TexteLeger (Ignored), la mise en page ne réservait que 10 px et
        le bouton « Copier » se posait sur l'adresse (cause du défaut vu par Louis)."""
        self.adresse.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.adresse.setFixedWidth(int(self.adresse.fm.horizontalAdvance("100.100.100.100")) + 6)

    def _montrer_icones(self, oui):
        self.copier.setVisible(oui)
        self.modifier.setVisible(oui)

    def event(self, e):
        t = e.type()
        if t in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
            if not self.survol:
                self.survol = True
                self._montrer_icones(True)
        elif t in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
            if self.survol:
                self.survol = False
                self._montrer_icones(False)
        return super().event(e)

    def maj(self, d):
        a, ecoule = d
        self.ip = str(a.get("ip") or "")
        self.ident = a.get("id") if isinstance(a.get("id"), str) and a.get("id") else None
        _t, ton = texte_presence(a, ecoule)
        self.icone.definir(type_de(a), ton)
        for w, t in ((self.nom, nom_affiche(a)), (self.detail, detail_appareil(a, ecoule)),
                     (self.adresse, self.ip or "—")):
            if w.text() != t:
                w.setText(t)
        self.nom.setToolTip(nom_affiche(a) if nom_affiche(a) == str(a.get("nom") or "?")
                            else f"{nom_affiche(a)} (nom Tailscale : {a.get('nom')})")
        self.copier.setEnabled(bool(self.ip))
        self.modifier.setEnabled(self.ident is not None and self.rappel_modifier is not None)
        self.modifier.setToolTip("Modifier le nom affiché et le type" if self.ident else RAISON_SANS_ID)

    def griser(self, oui):
        if oui == self._gris:
            return
        self._gris = oui
        poser_role(self.nom, "discret" if oui else "texte")
        if oui:
            self.detail.setText("n'apparaît plus dans Tailscale")
            self.modifier.setEnabled(False)

    def copier_adresse(self):
        if self.ip:
            QGuiApplication.clipboard().setText(self.ip)
            self.copier.poser_icone("copie")
            self.copier.setToolTip("Copié")
            self._t_copie.start(COPIE_MS)

    def _modifier(self):
        if self.ident is not None and self.rappel_modifier is not None and not self._gris:
            self.rappel_modifier(self.cle)


class ChoixType(QWidget):
    """Type de l'appareil : 8 boutons exclusifs (liste fermée, 2 lignes de 4), largeur de leur texte."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from .page_sites import BoutonJour
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(4)
        g.setVerticalSpacing(4)
        self.groupe = QButtonGroup(self)
        self.groupe.setExclusive(True)
        self.boutons = {}
        for i, (cle, texte) in enumerate(TYPES):
            b = BoutonJour(texte)
            self.groupe.addButton(b)
            self.boutons[cle] = b
            g.addWidget(b, i // 4, i % 4)
        g.setColumnStretch(4, 1)                        # boutons serrés à gauche, à la largeur de leur texte
        self.courant = None

    def choisir(self, cle):
        self.courant = cle if cle in self.boutons else None
        if self.courant is None:
            self.groupe.setExclusive(False)
            for b in self.boutons.values():
                b.setChecked(False)
            self.groupe.setExclusive(True)
        else:
            self.boutons[self.courant].setChecked(True)

    def valeur(self):
        for cle, b in self.boutons.items():
            if b.isChecked():
                return cle
        return None


class FicheAppareil(cartes.Carte):
    """Fiche « Modifier l'appareil » (règle 7) : nom affiché, type, Enregistrer / Annuler / Nom d'origine à places
    fixes, message à hauteur réservée (2 lignes)."""
    TEXTES = {"enregistrer": ("Enregistrer", "Envoi…"), "annuler": ("Annuler",), "origine": ("Nom d'origine",)}

    def __init__(self, parent=None):
        super().__init__("Modifier l'appareil", "", parent)
        self.cle = None
        self.appareil = None
        self.qui = cartes.TexteLeger("", "doux", 12.5, 500)
        self.corps.addWidget(self.qui)
        self.t_nom = cartes.Texte("Nom affiché", "discret", 12, 600)
        self.corps.addWidget(self.t_nom)
        self.champ = QLineEdit()
        self.champ.setMaxLength(NOM_MAX)
        self.champ.setClearButtonEnabled(True)
        self.corps.addWidget(self.champ)
        self.t_type = cartes.Texte("Type", "discret", 12, 600)
        self.corps.addWidget(self.t_type)
        self.types = ChoixType()
        self.corps.addWidget(self.types)
        zl = QWidget()
        ll = QHBoxLayout(zl)
        ll.setContentsMargins(0, 4, 0, 0)
        ll.setSpacing(8)
        self.b_enregistrer = BoutonFixe("Enregistrer", self.TEXTES["enregistrer"], "primaire")
        self.b_annuler = BoutonFixe("Annuler", self.TEXTES["annuler"])
        self.b_origine = BoutonFixe("Nom d'origine", self.TEXTES["origine"])
        self.b_origine.setToolTip("Revenir au nom et au type donnés par Tailscale")
        ll.addWidget(self.b_enregistrer)
        ll.addWidget(self.b_annuler)
        ll.addStretch(1)
        ll.addWidget(self.b_origine)
        self.corps.addWidget(zl)
        self.message = cartes.Texte("", "doux", 12.5, 500)
        self.message.setWordWrap(True)
        self.corps.addWidget(self.message)
        self.corps.addStretch(1)
        theme.coller(self, self._hauteurs)
        self._hauteurs()

    def _hauteurs(self, *_a):
        fm = QFontMetrics(self.message.font())
        self.message.setFixedHeight(2 * fm.lineSpacing() + 2)       # 2 lignes réservées : rien ne saute dessous

    def ouvrir(self, cle, a):
        self.cle, self.appareil = cle, a
        self.qui.setText(f"{a.get('nom')} · {a.get('ip') or 'sans adresse'}")
        n = a.get("nom_choisi")
        self.champ.setText(n if isinstance(n, str) else "")
        self.champ.setPlaceholderText(f"{a.get('nom')} (nom Tailscale)")
        self.types.choisir(a.get("type_choisi") if a.get("type_choisi") in TYPE_TXT else type_de(a))
        self.poser_message("")

    def poser_message(self, texte, role="doux"):
        if self.message.role != role:
            self.message.definir_role(role)
        if self.message.text() != texte:
            self.message.setText(texte)

    def en_envoi(self, oui):
        self.b_enregistrer.definir_texte("Envoi…" if oui else "Enregistrer")
        for b in (self.b_enregistrer, self.b_origine):
            b.setEnabled(not oui)


class LigneConnecte(QWidget):
    """Pastille · nom + « propriétaire · pourquoi · il y a » · adresse."""

    def __init__(self, cle, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.pastille = cartes.Pastille("ok")
        lay.addWidget(self.pastille, 0, Qt.AlignmentFlag.AlignVCenter)
        tx = QVBoxLayout()
        tx.setSpacing(0)
        self.nom = cartes.TexteLeger("", "texte", "texte_px", 600)       # peint : 3 fois moins cher qu'un QLabel
        self.detail = cartes.TexteLeger("", "doux", 12.5, 500)
        tx.addStretch(1)
        tx.addWidget(self.nom)
        tx.addWidget(self.detail)
        tx.addStretch(1)
        lay.addLayout(tx, 1)
        self.adresse = largeur_adresse(cartes.TexteLeger("", "doux", 12.5, 500, "mono"))
        lay.addWidget(self.adresse, 0, Qt.AlignmentFlag.AlignVCenter)
        self._gris = None

    def maj(self, d):
        c, heure_rep, ecoule = d
        for w, t in ((self.nom, str(c.get("nom") or "?")), (self.detail, detail_connecte(c, heure_rep, ecoule)),
                     (self.adresse, str(c.get("ip") or ""))):
            if w.text() != t:
                w.setText(t)

    def griser(self, oui):
        if oui == self._gris:
            return
        self._gris = oui
        self.pastille.definir("eteint" if oui else "ok")
        poser_role(self.nom, "discret" if oui else "texte")
        if oui:
            self.detail.setText("parti")


# ------------------------------------------------------------------ page
class PageTailscale(QWidget):
    def __init__(self, etat=None, conf=None, acces=None, horloge=time.monotonic, parent=None):
        super().__init__(parent)
        self.etat = etat
        self.acces = acces if acces is not None else Acces(conf_de(conf if conf is not None else {}), self)
        self.horloge = horloge
        self.rep = None
        self.t_rep = None              # horloge locale à la réception (âges comptés depuis, règle 3)
        self.erreur = None
        self.t_demande = -1e9

        self.droite = QWidget()
        self.droite.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ld = QHBoxLayout(self.droite)
        ld.setContentsMargins(0, 0, theme.m("page_cote"), 0)
        ld.addStretch(1)
        self.b_journaux = cartes.Bouton("Journaux des sites")
        self.b_journaux.setToolTip("Onglet Sites › Logs : qui a ouvert quelle page, quand")
        self.b_journaux.clicked.connect(self.ouvrir_journaux)
        ld.addWidget(self.b_journaux)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        self.statut = TexteStatut("Lecture de Tailscale…", droite=False)
        o.addWidget(self.statut, 1)
        lay.addWidget(self.outils)

        g = cartes.Grille()
        self.c_en_ligne = cartes.CarteChiffre("En ligne", "appareils")
        self.c_en_ligne.detail.setWordWrap(True)
        self.c_connectes = cartes.Carte("Connectés maintenant", "10 min")
        self.connectes = ListeStable(LigneConnecte, 1, "Lecture…", max_lignes=MAX_INFO)
        self.c_connectes.corps.addWidget(self.connectes, 1)
        self.c_appareils = cartes.Carte("Appareils", "adresses Tailscale")
        self.appareils = ListeStable(lambda cle: LigneAppareil(cle, modifier=self.ouvrir_edition), 1, "Lecture…",
                                     max_lignes=MAX_INFO)
        self.c_appareils.corps.addWidget(self.appareils, 1)
        self.fiche = FicheAppareil()                    # règle 7 : à la place de « Connectés », loin de l'icône
        self.fiche.b_enregistrer.clicked.connect(self.enregistrer)
        self.fiche.b_annuler.clicked.connect(self.fermer_edition)
        self.fiche.b_origine.clicked.connect(self.nom_d_origine)
        self.fiche.champ.returnPressed.connect(self.enregistrer)
        self.fiche.hide()
        self.envoi = None                               # {"cle", "corps"} : envoi en vol
        g.ajouter(self.c_en_ligne, 0, 0)
        g.ajouter(self.c_connectes, 1, 0)
        g.ajouter(self.fiche, 1, 0)
        g.ajouter(self.c_appareils, 0, 1, 2, 1)
        g.grille.setColumnStretch(0, 2)
        g.grille.setColumnStretch(1, 3)
        g.grille.setRowStretch(1, 1)
        lay.addWidget(g, 1)
        self._etiquettes = suivre_etiquettes(self, (self.c_en_ligne, self.c_connectes, self.c_appareils))

        self._minuteur = QTimer(self)
        self._minuteur.setInterval(int(PERIODE_S * 1000))
        self._minuteur.timeout.connect(self.tic)
        theme.coller(self, self._theme)
        self._theme()
        self.c_en_ligne.definir("…", "", "lecture de Tailscale")

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))

    # ---- visibilité (règle 4)
    def showEvent(self, e):
        super().showEvent(e)
        if not self._minuteur.isActive():
            self._minuteur.start()
        self.tic()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._minuteur.stop()

    def tic(self):
        if not self.isVisible() or fenetre_reduite(self):
            return
        if self.horloge() - self.t_demande < PERIODE_S - 1 and self.rep is not None:
            self.montrer()            # seuls les « il y a » avancent
            return
        if self.acces.lire("/v3/tailscale", lambda c, d, e: self._recu(*en_dict(c, d, e)), cle="tailscale") is not None:
            self.t_demande = self.horloge()

    def _recu(self, code, d):
        if code != 200 or not isinstance(d.get("appareils"), list):
            self.erreur = d.get("erreur") or f"Réponse illisible ({code})."
        else:
            self.erreur = None
            self.rep, self.t_rep = borner(d), self.horloge()
        self.montrer()

    # ---- affichage
    def ecoule(self):
        return max(0.0, self.horloge() - self.t_rep) if self.t_rep is not None else 0.0

    def montrer(self):
        r = self.rep
        if r is None:
            msg = self.erreur or "Lecture de Tailscale…"
            self.statut.setText(msg)
            self.statut.definir_role("danger_txt" if self.erreur else "doux")
            self.appareils.definir_vide(msg)
            self.connectes.definir_vide(msg)
            return
        ecoule = self.ecoule()
        apps = sorted([a for a in r.get("appareils") or [] if isinstance(a, dict)], key=cle_ordre)
        n_ligne = sum(1 for a in apps if a.get("en_ligne"))
        self.c_en_ligne.definir(str(n_ligne), f"/ {len(apps)}",
                                pluriel(len([a for a in apps if a.get("en_ligne") and a.get("role") != "serveur"]),
                                        "appareil personnel", "appareils personnels") + " en ligne",
                                "ok" if n_ligne else None)
        if not r.get("disponible", True):
            self.appareils.definir_vide(str(r.get("message") or "Tailscale indisponible sur le serveur."))
        else:
            self.appareils.definir_vide("Aucun appareil dans la tailnet.")
        self.appareils.definir([(f"{a.get('nom')}|{a.get('ip')}", (a, ecoule)) for a in apps])
        cons = [c for c in r.get("connectes") or [] if isinstance(c, dict)]
        cons.sort(key=lambda c: (str(c.get("nom") or "").lower(), str(c.get("ip") or "")))
        self.connectes.definir_vide("Personne en ce moment (ni trafic avec le serveur, ni visite d'un site).")
        self.connectes.definir([(f"{c.get('nom')}|{c.get('ip')}", (c, r.get("heure"), ecoule)) for c in cons])
        t = f"{pluriel(n_ligne, 'appareil')} en ligne sur {len(apps)} · {pluriel(len(cons), 'connecté')} · " \
            f"relevé à {heure_courte(r.get('heure'))}"
        if self.erreur:
            t += f" · dernière lecture impossible : {self.erreur}"
        self.statut.definir_role("att_txt" if self.erreur else "doux")
        if self.statut.text() != t:
            self.statut.setText(t)

    # ---- modifier un appareil (règles 6 et 7)
    def appareil_de(self, cle):
        for a in (self.rep or {}).get("appareils") or []:
            if isinstance(a, dict) and f"{a.get('nom')}|{a.get('ip')}" == cle:
                return a
        return None

    def ouvrir_edition(self, cle):
        a = self.appareil_de(cle)
        if a is None or not a.get("id"):
            return
        if self.fiche.isVisible() and self.fiche.cle == cle:
            return                                      # 2e clic d'un double-clic : même action, rien de plus
        self.fiche.ouvrir(cle, a)
        self.fiche.en_envoi(self.envoi is not None)
        self.c_connectes.hide()
        self.fiche.show()
        self.fiche.champ.setFocus()

    def fermer_edition(self):
        self.fiche.hide()
        self.c_connectes.show()

    def enregistrer(self):
        a = self.fiche.appareil
        if a is None or self.envoi is not None:
            return
        self._envoyer({"id": a.get("id"), "nom": nom_propre(self.fiche.champ.text()), "type": self.fiche.types.valeur()})

    def nom_d_origine(self):
        a = self.fiche.appareil
        if a is None or self.envoi is not None:
            return
        self._envoyer({"id": a.get("id"), "nom": None, "type": None})

    def _envoyer(self, corps):
        cle = self.fiche.cle
        n = self.acces.envoyer("/v3/tailscale/appareil", corps,
                               lambda c, d, e: self._recu_edition(*en_dict(c, d, e), cle, corps), DELAI_ORDRE_S,
                               cle="ts_appareil")
        if n is None:
            return
        self.envoi = {"cle": cle, "corps": corps}
        self.fiche.en_envoi(True)
        self.fiche.poser_message("Envoi au relais…")

    def _recu_edition(self, code, d, cle, corps):
        self.envoi = None
        ouverte = self.fiche.isVisible() and self.fiche.cle == cle
        self.fiche.en_envoi(False)
        if code == 200:
            a = self.appareil_de(cle)
            rep = d.get("appareil") if isinstance(d.get("appareil"), dict) else {}
            if a is not None and rep:                   # la réponse du relais ({"ok", "appareil": {…}}), pas l'espoir
                a["nom_choisi"] = rep.get("nom_choisi")  # de l'appli (suggestion d) ; sans « appareil » : le GET
                a["type_choisi"] = rep.get("type_choisi")   # relu juste après fait foi
            if ouverte:
                self.fermer_edition()
            self.montrer()
            self.t_demande = -1e9                       # relecture du GET : la seule source reste le relais
            self.tic()
            return
        if ouverte:
            if code == 0 or code is None:
                texte = f"Relais injoignable : rien n'est enregistré. Réessaie ({d.get('erreur') or 'réseau'})."
            elif code >= 500:
                texte = f"Erreur du relais ({code}) : {d.get('erreur') or 'raison inconnue'} ; rien n'est changé."
            else:
                texte = f"Refusé par le relais ({code}) : {d.get('erreur') or 'raison inconnue'}"
            self.fiche.poser_message(texte, "danger_txt")

    # ---- navigation
    def ouvrir_journaux(self):
        from .vue_ensemble import ouvrir
        ouvrir(self, "sites", {"vue": "logs"})
