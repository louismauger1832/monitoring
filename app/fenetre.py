"""Fenêtre principale de Monitoring : barre latérale en verre, barre du haut, pages, sondage du relais.

Sondage : GET /v2/etat toutes les 5 s (délai 8 s) dans un fil d'exécution à part ; jamais deux requêtes à la fois.
Hors ligne : si on a déjà des données, elles restent affichées sous un bandeau rouge ; sinon écran « Relais
injoignable ». Premier lancement (pas d'adresse ou pas de jeton) : écran qui demande adresse + jeton, testés avant
d'être enregistrés.
"""
import os
import sys
import threading
import time
from pathlib import Path
from datetime import datetime

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal, QObject
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainterPath, QRadialGradient, QBrush, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import VERSION, client, config, formats as F, icones, theme
from .cloud import PageCloud
from .incidents import PageIncidents
from .historique import PageHistorique           # v0.7 lot 1
from .admin import PageAdmin                     # v0.7 lot 2
from .parametres import PageParametres           # v0.7 lot 3
from .systeme import PageSysteme                 # v0.8 (J9 lot A)
from .agents import PageAgents                   # v0.9.2 (J10 lot K) : onglet Monitoring (agents en toile)
from .bloc_notes import PageBlocNotes            # bloc-notes (18/12/2026) : note envoyée à Claude
from .pages import (PageEnsemble, PageServeur, PageServices, PageSites, PageTailscale, etat_du_site,
                    serveur_principal)
from .batterie import PageBatterie
from .journaux import PageJournaux
from .actions import Confirmation, Connexion, GestionActions
from .client import etat_service
from .widgets import (DOUX, REBOND, stopper, Bouton, BoutonRond, Fond, Orbe, Pastille, Verre, alpha, anim_valeur, apparaitre,
                      definir_role, definir_ton, etiquette, melange, texte)

INTERVALLE_MS = 5000
INTERVALLE_ACTION_MS = 1000       # pendant un ordre : on suit son avancement de près
B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold

PAGES = [
    ("ensemble", "Vue d'ensemble", "ensemble"),
    ("sites", "Sites", "sites"),
    ("services", "Services", "services"),
    ("tailscale", "Tailscale", "tailscale"),
    ("serveur", "Machine", "serveur"),
    ("systeme", "Sécurité", "bouclier"),           # v0.8 (J9 lot A)
    ("journaux", "Journaux", "journal"),
    ("incidents", "Incidents", "alerte"),
    ("historique", "Historique", "horloge"),      # v0.7 lot 1
    ("batterie", "Batterie", "batterie"),
    ("cloud", "Cloud", "cloud"),
    ("monitoring", "Agents Claude", "toile"),        # v0.9.2 (J10 lot K) : agents Claude en toile
    ("notes", "Bloc-notes", "crayon"),            # 18/12/2026 : note pour Claude (POST /v2/note)
    ("admin", "Admin", "terminal"),               # v0.7 lot 2
    ("parametres", "Paramètres", "reglages"),     # v0.7 lot 3
]
# 1.6 (Louis, 22/12/2026 : « trop d'onglets à gauche ») : 5 entrées, dont 4 menus qui se déroulent au survol ou au clic.
# (clé, libellé, icône, pages) ; sans pages : l'entrée EST la page. Paramètres : bouton rond en bas.
GROUPES = [
    ("ensemble", "Vue d'ensemble", "ensemble", ()),
    ("g_sites", "Sites et services", "sites", ("sites", "services")),
    ("g_serveur", "Serveur", "serveur", ("serveur", "systeme", "tailscale", "batterie")),
    ("g_activite", "Activité", "journal", ("journaux", "incidents", "historique")),
    ("g_outils", "Outils", "terminal", ("cloud", "monitoring", "notes", "admin")),
]
GRAVITE_TON = {"panne": 0, "attention": 1, "gardien": 2, "travaux": 3}


# ---------------------------------------------------------------------------------------------- sondage
class Sondeur(QObject):
    recu = Signal(dict, float)
    echec = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.en_cours = False
        self.relais = ""
        self.jeton = ""

    def sonder(self):
        if self.en_cours or not self.relais:
            return
        self.en_cours = True
        relais, jeton = self.relais, self.jeton

        def travail():
            try:
                etat, ms = client.lire_etat(relais, jeton, client.DELAI_S)
                self.en_cours = False
                self.recu.emit(etat, ms)
            except client.ErreurRelais as e:
                self.en_cours = False
                self.echec.emit(e.genre, e.message)
            except Exception as e:  # jamais de plantage de l'appli pour une réponse bizarre
                self.en_cours = False
                self.echec.emit("format", f"Erreur inattendue : {type(e).__name__}")

        threading.Thread(target=travail, daemon=True).start()


# ---------------------------------------------------------------------------------------------- navigation
class ElementNav(QAbstractButton):
    def __init__(self, cle, libelle, icone, parent=None, genre="page"):
        """genre (1.6) : « page » (entrée seule), « groupe » (menu avec chevron) ou « enfant » (page d'un menu)."""
        super().__init__(parent)
        self.cle, self.icone, self.genre = cle, icone, genre
        self.apparition = 1.0             # enfant : opacité pendant que le panneau s'ouvre
        self.tenu = 0.0                   # groupe : reste allumé tant que son panneau est ouvert
        self.setText(libelle)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFont(theme.police(13.5 if genre == "enfant" else 14, DB))
        self.setMouseTracking(True)       # la lueur suit le curseur
        self._survol = 0.0
        self._lueur, self._lueur_t = None, -1.0   # position du curseur, heure du dernier dessin
        from .anim import Ondes
        self._ondes = Ondes(self)
        self.ton = None

    def set_ton(self, ton):
        if ton != self.ton:
            self.ton = ton
            self.update()

    # 03/12/2026 : UN seul ressort pour le survol (deux animations entrée / sortie lancées sans s'arrêter
    # pouvaient finir dans le désordre : élément resté allumé, retour de Louis).
    def _ressort_survol(self):
        if getattr(self, '_r_survol', None) is None:
            from .anim import Ressort
            self._r_survol = Ressort(self, self._survol, 300, 26, quand=self._m)
        return self._r_survol

    def _filet(self):
        if getattr(self, '_filet_survol', None) is None:
            from .anim import FiletSurvol
            self._filet_survol = FiletSurvol(self, lambda: self._ressort_survol().vers(0.0))
        return self._filet_survol

    def enterEvent(self, e):
        self._ressort_survol().vers(1.0)
        self._filet().armer()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._ressort_survol().vers(0.0)
        self._filet().desarmer()
        super().leaveEvent(e)

    def hideEvent(self, e):
        self._ressort_survol().poser(0.0)
        super().hideEvent(e)

    def _m(self, v):
        self._survol = float(v)
        self.update()

    def mouseMoveEvent(self, e):
        from .anim import phase
        self._lueur = QPointF(e.position())
        if not 0 <= phase() - self._lueur_t < .012:              # dégradé flou : 60 à 80 dessins par seconde suffisent
            self._lueur_t = phase()
            self.update()
        super().mouseMoveEvent(e)
        e.accept()                        # la barre n'a rien à refaire quand la souris bouge dans une entrée

    def mousePressEvent(self, e):
        self._ondes.lancer(e.position())
        super().mousePressEvent(e)

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        enfant = self.genre == "enfant"
        s = max(0.0, min(1.0, max(self._survol, self.tenu)))
        if enfant and self.apparition < 1:
            p.setOpacity(max(0.0, min(1.0, self.apparition)))
            p.translate(-14 * (1 - self.apparition), 0)          # les pages arrivent en cascade, de la gauche
        forme = QPainterPath()
        forme.addRoundedRect(r, r.height() / 2, r.height() / 2)
        if not self.isChecked() and s > 0:
            p.fillPath(forme, alpha(t["survol"], t["survol"].alphaF() * 1.3 * s))
            if self._lueur is not None:                          # lueur sous le curseur
                g = QRadialGradient(self._lueur, 90)
                g.setColorAt(0, alpha(t["bleu_vif"], .30 * s))
                g.setColorAt(1, alpha(t["bleu_vif"], 0))
                p.fillPath(forme, g)
        self._ondes.dessiner(p, forme, QColor("#ffffff") if self.isChecked() else t["bleu_vif"])
        if self.isChecked():
            coul = QColor("#ffffff")
        else:
            coul = melange(t["discret"], t["texte"], s)
        c_ic = 17 if enfant else 19
        x_txt = 44 if enfant else 46
        g_ic, dx = c_ic * (1 + .16 * s), 0 if self.genre == "groupe" else 3 * s                   # survol : l'icône grossit, le texte avance un peu
        icones.dessiner(p, self.icone, QRectF((15 if enfant else 16) + (c_ic - g_ic) / 2, r.center().y() - g_ic / 2,
                                              g_ic, g_ic), coul)
        if self.genre == "groupe":
            from .depliant import dessiner_chevron
            dessiner_chevron(p, QPointF(r.right() - 18, r.center().y()), 0, coul)
        p.setPen(coul)
        p.setFont(self.font())
        from PySide6.QtGui import QFontMetrics
        groupe = self.genre == "groupe"       # son point d'état est sur l'icône : le libellé reste entier
        largeur = int(r.width() - x_txt - (28 if groupe else 28 if self.ton and self.ton != "ok" else 12))
        if groupe and QFontMetrics(self.font()).horizontalAdvance(self.text()) > largeur:
            p.setFont(theme.police(12.5, DB))           # barre étroite : un peu plus petit plutôt que coupé
        txt = p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, largeur)
        p.drawText(QRectF(x_txt + dx, 0, largeur, r.height()), Qt.AlignmentFlag.AlignVCenter, txt)
        if self.ton and self.ton != "ok":
            c = theme.ton(self.ton)
            centre = QPointF(34, r.center().y() - 8) if groupe else QPointF(r.right() - 18, r.center().y())
            if self.isChecked():
                # B7 : sur le fond bleu-violet de l'élément actif, le point (violet surtout, en clair) se perdait :
                # pastille blanche pleine dessous, le point de couleur dedans
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 240))
                p.drawEllipse(centre, 7, 7)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(centre, 4.5, 4.5)
        p.end()


def dessiner_pilule(p, r):
    """Pilule de la page affichée : halo, dégradé, filet clair (barre et panneau)."""
    t = theme.courant()
    for i in range(5):
        k = (i + 1) / 5
        rr = r.adjusted(-3 * k, 3 + 2 * k, 3 * k, 4 + 6 * k)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(t["bleu_vif"], .13 * (1 - k)))
        p.drawRoundedRect(rr, rr.height() / 2, rr.height() / 2)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, t["degrade"])                   # lot 3 : début du dégradé selon la palette
    g.setColorAt(.5, t["bleu_vif"])
    g.setColorAt(1, t["violet"])
    p.setBrush(QBrush(g))
    p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    p.setPen(QPen(QColor(255, 255, 255, 120), 1))
    p.drawLine(QPointF(r.left() + r.height() / 2, r.top() + .8), QPointF(r.right() - r.height() / 2, r.top() + .8))


class PanneauMenu(QWidget):
    """1.8 : pages d'un menu, posées à DROITE de la barre, par-dessus la page. Il n'y en a qu'un : un seul menu peut donc
    être ouvert. Il commence au bord de l'entrée (pas de vide à traverser avec la souris)."""
    LARGEUR, H_PAGE, ECART = 200, 40, 2
    GAUCHE, BORD, MARGE = 16, 16, 8            # passage transparent, place de l'ombre, intérieur

    def __init__(self, parent):
        super().__init__(parent)
        self.k = 0.0
        self.pages = []
        self.setMouseTracking(True)
        self.hide()

    def mousePressEvent(self, e):
        e.accept()                               # marge ou ombre : ce n'est pas un clic « ailleurs »

    def carte(self):
        return QRectF(self.rect()).adjusted(self.GAUCHE, self.BORD, -self.BORD, -self.BORD)

    def touche(self, p):
        """`p` est sur la carte ou dans le passage entre l'entrée et elle (l'ombre autour ne compte pas)."""
        return self.carte().adjusted(-self.GAUCHE, 0, 0, 0).contains(p)

    def remplir(self, pages):
        for el in self.pages:
            if el not in pages:
                el.hide()
        self.pages = pages
        h = len(pages) * (self.H_PAGE + self.ECART) - self.ECART
        self.resize(self.GAUCHE + self.LARGEUR + self.BORD, h + 2 * (self.MARGE + self.BORD))
        for i, el in enumerate(pages):
            el.setFixedHeight(self.H_PAGE)
            el.setGeometry(self.GAUCHE + self.MARGE, self.BORD + self.MARGE + i * (self.H_PAGE + self.ECART),
                           self.LARGEUR - 2 * self.MARGE, self.H_PAGE)
            el.show()

    def poser_k(self, k):
        self.k = max(0.0, min(1.0, k))
        n = len(self.pages)
        for i, el in enumerate(self.pages):
            el.apparition = max(0.0, min(1.0, 1.4 * (self.k * (1 + .2 * (n - 1)) - .2 * i) - .4))   # l'une après l'autre
        self.setVisible(self.k > .02)
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.k)
        p.translate(-12 * (1 - self.k), 0)                       # il sort de la barre
        r = self.carte()
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(7):                                       # ombre douce
            m = 2.0 * (i + 1)
            p.setBrush(alpha(t["ombre"], t["ombre"].alphaF() * .20 * (1 - i / 7)))
            p.drawRoundedRect(r.adjusted(-m * .7, -m * .4, m * .7, m), 24 + m * .5, 24 + m * .5)
        p.setBrush(alpha(t["fond"], .97))                        # presque opaque : la page dessous ne gêne pas la lecture
        p.drawRoundedRect(r, 24, 24)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, t["verre_haut"])
        g.setColorAt(1, t["verre_bas"])
        p.setBrush(QBrush(g))
        b = QLinearGradient(r.topLeft(), r.bottomLeft())
        b.setColorAt(0, t["lisere_haut"])
        b.setColorAt(.5, t["lisere_milieu"])
        b.setColorAt(1, t["lisere_bas"])
        p.setPen(QPen(QBrush(b), 1))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 24, 24)
        for el in self.pages:
            if el.isChecked():
                p.setOpacity(self.k * el.apparition)
                dessiner_pilule(p, QRectF(el.geometry()))
        p.end()


class Nav(Verre):
    """5 entrées à place FIXE et un panneau à droite (1.8, Louis). Règles de construction :
    1. la place d'une entrée ne dépend que de la barre, jamais d'un menu ouvert : rien ne peut bouger sous la souris ;
    2. un seul état, `ouvert` (un menu ou None) : deux menus ouverts sont impossibles ;
    3. barre et panneau forment une seule zone : la quitter ferme le menu, sauf s'il a été cliqué (`epingle`), qui se
       ferme au 2e clic, au clic ailleurs, avec Échap ou quand une page est choisie."""
    choisi = Signal(str)
    DELAI_SURVOL_MS = 110
    DELAI_SORTIE_MS = DELAI_SURVOL_MS      # 1.9 (Louis) : fermer va aussi vite que passer d'un menu à l'autre
    DELAI_BIAIS_MS = 140      # tant que la souris avance vers le panneau, l'entrée frôlée attend ; elle s'arrête : ouvert
    H_ENTREE, ECART = 44, 4

    def __init__(self, parent=None):
        super().__init__(parent, padding=(12, 18, 12, 14), survol=False)
        from .anim import FiletSurvol, Ressort
        self.setFixedWidth(250)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        marque = QHBoxLayout()
        marque.setContentsMargins(4, 0, 0, 0)
        marque.setSpacing(0)
        self.orbe = Orbe(28)
        marque.addWidget(self.orbe)
        nom = QVBoxLayout()
        nom.setSpacing(0)
        nom.addWidget(texte("Monitoring", 18, B))
        self.serveur = texte("serveur", 12, role="discret")  # remplacé par systeme.nom (C12)
        nom.addWidget(self.serveur)
        marque.addLayout(nom)
        marque.addStretch(1)
        v.addLayout(marque)
        v.addSpacing(14)
        self.zone = QWidget()                 # place des entrées, posées à la main (_placer)
        self.zone.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        v.addWidget(self.zone, 1)
        bas = QHBoxLayout()
        bas.setContentsMargins(6, 0, 6, 0)
        bas.setSpacing(8)
        self.b_theme = BoutonRond("soleil", 38, "Thème clair / sombre")
        self.b_reglages = BoutonRond("reglages", 38, "Paramètres")
        self.b_reglages.setCheckable(True)
        self.b_reglages.setAccessibleName("Paramètres")
        self.b_reglages.clicked.connect(lambda: self.choisir("parametres"))
        bas.addWidget(self.b_theme)
        bas.addWidget(self.b_reglages)
        bas.addStretch(1)
        self.version = texte(f"v{VERSION}", 11.5, role="tres_discret")
        bas.addWidget(self.version)
        v.addLayout(bas)
        infos = {c: (l, i) for c, l, i in PAGES}
        self.elements = {}                    # page -> élément (Paramètres : le bouton rond)
        self.groupes = {}                     # menu -> élément d'en-tête
        self.pages_de, self.groupe_de = {}, {}
        self.panneau = PanneauMenu(self)      # passé à la fenêtre au premier affichage (showEvent)
        for cle, lib, ic, pages in GROUPES:
            if not pages:
                el = self.elements[cle] = ElementNav(cle, lib, ic, self)
                el.clicked.connect(lambda _=False, c=cle: self.choisir(c))
                continue
            g = self.groupes[cle] = ElementNav(cle, lib, ic, self, "groupe")
            g.clicked.connect(lambda _=False, c=cle: self._clic_groupe(c))
            self.pages_de[cle] = pages
            for c in pages:
                el = self.elements[c] = ElementNav(c, *infos[c], self.panneau, "enfant")
                el.clicked.connect(lambda _=False, c=c: self.choisir(c))
                el.hide()
                self.groupe_de[c] = cle
        for el in (*self.elements.values(), *self.groupes.values()):
            el.installEventFilter(self)
        self.panneau.installEventFilter(self)
        self._r_ouv = Ressort(self, 0.0, 300, 34.6, quand=self._derouler)
        self.elements["parametres"] = self.b_reglages
        self.setMouseTracking(True)
        self.ouvert = None                    # menu dont le panneau est affiché
        self.epingle = False                  # ouvert par un clic
        self._montre = None                   # menu encore dessiné pendant la fermeture
        self._au_clavier = self._focus_page = self._biais = False
        self._trace = []                      # derniers points de la souris : va-t-elle vers le panneau ?
        self.courant = None
        self._ancre = None        # élément qui porte la pilule
        self._pilule = None       # QRectF animé
        self._depart = None
        self._k = 1.0
        self._anim = None
        self._vise = None
        self._t_survol = QTimer(self)
        self._t_survol.setSingleShot(True)
        self._t_survol.timeout.connect(self._survoler)
        self._t_sortie = QTimer(self)
        self._t_sortie.setSingleShot(True)
        self._t_sortie.timeout.connect(self._sorti)
        self._filet = FiletSurvol(self, self._sortie_ratee)
        self._biais_sortie = False

    # -------------------------------------------------------------- menus
    def _placer(self):
        z = self.zone.geometry()
        for i, (cle, _l, _i, _p) in enumerate(GROUPES):
            el = self.groupes.get(cle) or self.elements[cle]
            el.setGeometry(z.left(), z.top() + i * (self.H_ENTREE + self.ECART), z.width(), self.H_ENTREE)
        self._placer_panneau()
        self._poser_pilule()

    def _placer_panneau(self):
        """1re page en face de l'entrée ; remonté seulement si la fenêtre est trop basse."""
        pan, hote = self.panneau, self.panneau.parentWidget()
        if self._montre is None or hote is None:
            return
        el = self.groupes[self._montre]
        coin = el.mapTo(hote, QPoint(el.width(), el.height() // 2)) if hote is not self else el.geometry().topRight()
        y = coin.y() - pan.BORD - pan.MARGE - pan.H_PAGE // 2
        pan.move(coin.x(), max(0, min(y, hote.height() - pan.height())))

    def _derouler(self, v):
        self.panneau.poser_k(v)
        for g, el in self.groupes.items():
            el.tenu = self.panneau.k if g == self._montre else 0.0
            el.update()
        if v <= .02 and self.ouvert is None:
            self._montre = None
        if self._focus_page and self.ouvert and self.panneau.k > .3:
            self._focus_page = False
            self.elements[self.pages_de[self.ouvert][0]].setFocus(Qt.FocusReason.TabFocusReason)

    def ouvrir(self, g, animer=True, epingle=False):
        """SEUL endroit qui change le menu ouvert ; `g` = None : tout est fermé."""
        self._t_survol.stop()
        self._t_sortie.stop()
        self.epingle, self._focus_page = bool(g and epingle), False
        app = QApplication.instance()
        app.removeEventFilter(self)
        if self.epingle:
            app.installEventFilter(self)                         # clic ailleurs, Échap
        if g != self.ouvert:
            self.ouvert = g
            for x, el in self.groupes.items():
                el.setAccessibleDescription("Déroulé" if x == g else "Replié")
            if g is not None:
                change = self._montre not in (None, g)
                self._montre = g
                self.panneau.remplir([self.elements[c] for c in self.pages_de[g]])
                self._placer_panneau()
                self.panneau.raise_()
                if change:
                    self._r_ouv.valeur = min(self._r_ouv.valeur, .45)      # d'un menu à l'autre : fondu plus court
        v = 1.0 if g else 0.0
        if animer and self.isVisible():
            if self._r_ouv.cible != v or self._r_ouv.valeur != v:
                self._r_ouv.vers(v)
        else:
            self._r_ouv.poser(v)
        if g:
            self._filet.armer()

    def _sortir(self, biais=False):
        """La souris n'est plus sur une entrée ni dans le panneau : fermeture, sauf si elle y revient."""
        self._biais_sortie = biais
        self._t_sortie.start(self.DELAI_BIAIS_MS if biais else self.DELAI_SORTIE_MS)

    def _sorti(self):
        if self._biais_sortie:                         # l'appli a pu se figer : les mouvements en attente passent d'abord
            self._biais_sortie = False
            self._t_sortie.start(40)
        else:
            self.refermer()

    def refermer(self):
        """Souris sortie de la barre et du panneau."""
        self._vise = None                              # sortie ratée par Qt : au retour, le menu se rouvre
        self._trace.clear()
        if not self.epingle:
            self.ouvrir(None)

    def _sortie_ratee(self):
        """Filet : la souris n'est plus dans la barre ; si elle n'est pas dans le panneau non plus, on referme."""
        from .anim import curseur_dans
        if self.panneau.isVisible() and curseur_dans(self.panneau)[0]:
            self._filet.armer()
        else:
            self._sortir()

    def _clic_groupe(self, g):
        self._viser_pilule()                           # Qt vient d'inverser l'état coché du bouton
        if self.ouvert == g and self.epingle:
            self.ouvrir(None)                          # deuxième clic
            return
        self.ouvrir(g, epingle=True)
        self._focus_page = self._au_clavier            # donné quand le panneau est visible (_derouler)
        self._derouler(self._r_ouv.valeur)             # tout de suite si le survol l'avait déjà ouvert

    def _survoler(self):
        """L'entrée visée ouvre son menu, à la place de l'autre ; « Vue d'ensemble » n'en a pas : tout se ferme."""
        if self._biais:                                # l'appli a pu se figer : les mouvements en attente passent d'abord
            self._biais = False
            self._t_survol.start(40)
            return
        if self._vise in self.groupes and self._vise != self.ouvert:
            self.ouvrir(self._vise)
        elif self._vise in self.elements and self.ouvert:
            self.ouvrir(None)

    def _vers_panneau(self, pos):
        """La souris va-t-elle vers le panneau ouvert ? Triangle entre un point récent et le bord gauche du panneau."""
        if not self._trace or self._trace[-1] != pos:
            self._trace.append(pos)
        while len(self._trace) > 2 and (pos - self._trace[1]).manhattanLength() >= 16:
            self._trace.pop(0)                         # direction jugée sur 16 px, quelle que soit la vitesse
        a, pan = self._trace[0], self.panneau
        if self.ouvert is None or not pan.isVisible() or pos.x() <= a.x():
            return False
        c = pan.mapToGlobal(QPoint(pan.GAUCHE, pan.BORD))
        long = c.x() - a.x()
        if long <= 0:
            return True
        y = a.y() + (pos.y() - a.y()) * long / (pos.x() - a.x())           # où elle arrivera au bord du panneau
        return c.y() - 12 <= y <= c.y() + pan.height() - 2 * pan.BORD + 12

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress) and isinstance(obj, ElementNav):
            self._au_clavier = t == QEvent.Type.KeyPress
        if self.epingle and t in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress, QEvent.Type.FocusIn):
            if t == QEvent.Type.KeyPress:
                if ev.key() == Qt.Key.Key_Escape:
                    g = self.ouvert
                    self.ouvrir(None)
                    self.groupes[g].setFocus(Qt.FocusReason.OtherFocusReason)
                    return True
            elif isinstance(obj, QWidget) and obj is not self.panneau and obj is not self \
                    and not self.panneau.isAncestorOf(obj) and not self.isAncestorOf(obj):
                self.ouvrir(None)                      # clic ailleurs (il garde son effet) ou Tab sorti du menu
            return False
        dans_panneau = obj is self.panneau or isinstance(obj, ElementNav) and obj.genre == "enfant"
        if dans_panneau:
            if t in (QEvent.Type.Enter, QEvent.Type.MouseMove) and obj is self.panneau \
                    and not self.panneau.touche(ev.position()):
                if not self._t_sortie.isActive():
                    self._sortir()                     # dans l'ombre autour de la carte : la souris est dehors
            elif t in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                self._t_sortie.stop()
                self._t_survol.stop()
                self._vise = None
                self._trace.clear()
            elif t == QEvent.Type.Leave and obj is self.panneau:
                self._sortir()
        elif isinstance(obj, ElementNav):
            if t in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                biais = self._vers_panneau(ev.globalPosition().toPoint())
                self._t_sortie.stop()
                if self._vise != obj.cle:
                    self._vise, self._biais = obj.cle, biais
                    self._filet.armer()                # retour après une sortie ratée par Qt : pas de nouvel Enter
                    self._t_survol.start(self.DELAI_BIAIS_MS if biais else self.DELAI_SURVOL_MS)
                elif biais and self._t_survol.isActive():
                    self._biais = True
                    self._t_survol.start(self.DELAI_BIAIS_MS)               # elle avance toujours vers le panneau
            elif t == QEvent.Type.Leave:
                self._vise = None
                self._t_survol.stop()
                self._sortir()
        return False

    def mouseMoveEvent(self, e):
        """Souris dans l'interstice entre deux entrées : rien ne se ferme."""
        z, y = self.zone.geometry(), e.position().y()
        if z.top() <= y <= z.top() + len(GROUPES) * (self.H_ENTREE + self.ECART) and e.position().x() >= z.left():
            self._t_sortie.stop()
        elif self.ouvert:                                        # vide de la barre : comme dehors…
            if self._vers_panneau(e.globalPosition().toPoint()):
                self._sortir(biais=True)                         # … sauf en allant au panneau
            elif not self._t_sortie.isActive():
                self._sortir()
        super().mouseMoveEvent(e)

    def enterEvent(self, e):
        self._filet.armer()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._t_survol.stop()
        self._sortir()
        super().leaveEvent(e)

    def maj_tons(self):
        """Une entrée montre le point de sa page la plus grave ; dans le panneau, chaque page montre le sien."""
        for g, el in self.groupes.items():
            tons = [self.elements[c].ton for c in self.pages_de[g] if self.elements[c].ton in GRAVITE_TON]
            el.set_ton(min(tons, key=GRAVITE_TON.get) if tons else None)

    # -------------------------------------------------------------- page choisie et pilule
    def choisir(self, cle, animer=True):
        change = cle != self.courant
        self.courant = cle
        if self._au_clavier and cle in self.groupe_de and self.elements[cle].hasFocus():
            self.groupes[self.groupe_de[cle]].setFocus(Qt.FocusReason.TabFocusReason)      # sa page va se cacher
        self.ouvrir(None, animer)
        self._viser_pilule(animer)
        if change:
            self.choisi.emit(cle)

    def _porteur(self):
        """L'entrée de la page affichée : celle de son menu, ou elle-même."""
        return self.groupes.get(self.groupe_de.get(self.courant)) or self.elements[self.courant]

    def _viser_pilule(self, animer=True):
        if self.courant is None:
            return
        el = self._porteur()
        meme = el is self._ancre
        self._ancre = el
        for x in (*self.elements.values(), *self.groupes.values()):
            x.setChecked(x is el or x is self.elements[self.courant])
        if self._pilule is None or not animer or not self.isVisible():
            stopper(self._anim)   # J9 C3 : une glissade en cours ne doit pas ramener la pilule ailleurs
            self._anim = None
            self._k = 1.0
            self._poser_pilule()
        elif not meme:
            self._depart = QRectF(self._pilule)
            stopper(self._anim)
            self._k = 0.0
            self._anim = anim_valeur(self, 0.0, 1.0, 520, REBOND, self._glisse)

    def _glisse(self, k):
        self._k = float(k)
        self._poser_pilule()

    def _poser_pilule(self):
        if self._ancre is None:
            return
        b, a, k = QRectF(self._ancre.geometry()), self._depart, self._k
        self._pilule = b if a is None or k == 1.0 else QRectF(
            a.x() + (b.x() - a.x()) * k, a.y() + (b.y() - a.y()) * k,
            max(1.0, a.width() + (b.width() - a.width()) * k), max(1.0, a.height() + (b.height() - a.height()) * k))
        self.update()

    def _tout_replacer(self):
        self.layout().activate()
        self._placer()
        self._viser_pilule(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._tout_replacer()

    def showEvent(self, e):
        super().showEvent(e)
        if self.panneau.parentWidget() is not self.window():
            self.panneau.setParent(self.window())                # par-dessus la page, pas enfermé dans la barre
            self.panneau.hide()
        self._tout_replacer()

    def hideEvent(self, e):
        if getattr(self, "_r_ouv", None) is not None:
            self.ouvrir(None, animer=False)
        super().hideEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._pilule is None:
            return
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._pilule
        if not r.adjusted(-20, -20, 20, 20).intersects(QRectF(e.rect())):
            return
        dessiner_pilule(p, r)
        p.end()


# ---------------------------------------------------------------------------------------------- barre du haut
class Direct(QWidget):
    """Pilule « En direct · il y a 2 s » (vert) / « Hors ligne » (rouge) / « Connexion… » (bleu)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 0, 16, 0)
        h.setSpacing(2)
        self.pastille = Pastille("transition", 9, vivant=True)
        self.texte = texte("Connexion…", 13.5, DB)
        self.sous = texte("", 13, role="discret", chiffres=True)
        h.addWidget(self.pastille)
        h.addWidget(self.texte)
        h.addSpacing(6)
        h.addWidget(self.sous)
        self.setFixedHeight(38)
        self.ton = "transition"

    def set(self, ton, txt, sous=""):
        self.ton = ton
        self.pastille.set_ton(ton)
        self.texte.setText(txt)
        self.sous.setText(sous)
        self.sous.setVisible(bool(sous))
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        c = theme.ton(self.ton)
        p.setBrush(alpha(c, .12 if t["nom"] == "sombre" else .09))
        p.setPen(QPen(alpha(c, .32), 1))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.end()


class BandeauHorsLigne(Verre):
    reessayer = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, padding=(20, 12, 14, 12), survol=False, teinte=theme.ton("panne"))
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        from .pages import Icone
        self.ic = Icone("tailscale_off", 36, ton="panne")
        h.addWidget(self.ic)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.titre = texte("Relais injoignable", 15, B)
        self.detail = texte("", 13, role="discret")
        v.addWidget(self.titre)
        v.addWidget(self.detail)
        h.addLayout(v, 1)
        b = Bouton("Réessayer", "normal", "rafraichir")
        b.clicked.connect(self.reessayer.emit)
        h.addWidget(b)

    def set(self, message, derniere):
        self.titre.setText(message)
        self.detail.setText(f"Données affichées : mesure de {F.heure(derniere)} · nouvel essai toutes les 5 s")


# ---------------------------------------------------------------------------------------------- écrans centrés
class EcranCentre(QWidget):
    def __init__(self, parent=None, largeur=500):
        super().__init__(parent)
        ext = QVBoxLayout(self)
        ext.setContentsMargins(20, 20, 20, 20)
        ext.addStretch(1)
        self.carte = Verre(padding=(40, 34, 40, 30), survol=False)
        self.carte.setFixedWidth(largeur)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.carte)
        h.addStretch(1)
        ext.addLayout(h)
        ext.addStretch(1)
        self.v = QVBoxLayout(self.carte)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)


class EcranAttente(EcranCentre):
    reessayer = Signal()
    reglages = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, 480)
        self.orbe = Orbe(84)
        self.v.addWidget(self.orbe, 0, Qt.AlignmentFlag.AlignHCenter)
        self.titre = texte("Connexion au relais…", 24, B)
        self.titre.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.message = texte("", 14, role="discret", retour=True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.adresse = texte("", 12.5, role="tres_discret")
        self.adresse.setFont(theme.police_mono(12.5))
        self.adresse.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.v.addWidget(self.titre)
        self.v.addWidget(self.message)
        self.v.addWidget(self.adresse)
        self.v.addSpacing(12)
        self.b_essai = Bouton("Réessayer", "principal", "rafraichir")
        self.b_reglages = Bouton("Relais et jeton", "fantome", "reglages")
        self.b_essai.clicked.connect(self.reessayer.emit)
        self.b_reglages.clicked.connect(self.reglages.emit)
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addStretch(1)
        h.addWidget(self.b_essai)
        h.addWidget(self.b_reglages)
        h.addStretch(1)
        self.v.addLayout(h)

    def attente(self, relais):
        self.orbe.set_ton("ok")
        self.titre.setText("Connexion au relais…")
        self.message.setText("Première mesure de l'état du serveur.")
        self.adresse.setText(relais)
        self.b_essai.hide()

    def hors_ligne(self, genre, message, relais):
        self.orbe.set_ton("hors_ligne" if genre != "jeton" else "panne")
        self.titre.setText("Jeton refusé" if genre == "jeton" else "Relais injoignable")
        conseil = "\nNouvel essai automatique toutes les 5 s."
        if genre != "jeton" and relais.rstrip("/") != config.DEFAUTS["relais"] and \
                config.EXEMPLE not in config.DEFAUTS["relais"]:          # version de GitHub : pas de vraie adresse à conseiller
            # 03/12/2026 : adresse ancienne (serveur Windows 100.64.0.24) reprise d'un vieux relais.json
            conseil += f"\nL'adresse du relais est {config.DEFAUTS['relais']} : corrige-la dans « Relais et jeton »."
        elif genre != "jeton":
            conseil += "\nTailscale est-il connecté sur ce PC ?"
        self.message.setText(message + ("\nVérifie le jeton dans les réglages." if genre == "jeton" else conseil))
        self.adresse.setText(relais)
        self.b_essai.show()


class EcranPremier(EcranCentre):
    """Premier lancement (ou réglages) : adresse du relais + jeton, testés avant d'être enregistrés."""
    valide = Signal(str, str)
    annule = Signal()
    _resultat = Signal(str, str, str, str)

    def __init__(self, parent=None):
        super().__init__(parent, 520)
        self.orbe = Orbe(84)
        self.v.addWidget(self.orbe, 0, Qt.AlignmentFlag.AlignHCenter)
        self.titre = texte("Bienvenue dans Monitoring", 25, B)
        self.titre.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.v.addWidget(self.titre)
        intro = texte("L'appli lit l'état du serveur auprès du relais (tension_servs), par Tailscale. "
                      "Indique son adresse et son jeton une seule fois.", 14, role="discret", retour=True)
        intro.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.v.addWidget(intro)
        self.v.addSpacing(14)
        self.v.addWidget(texte("Adresse du relais", 13, DB))
        self.relais = QLineEdit()
        self.relais.setFont(theme.police(14))
        self.relais.setPlaceholderText("http://100.64.0.10:8095")
        self.v.addWidget(self.relais)
        self.v.addSpacing(6)
        self.v.addWidget(texte("Jeton du relais", 13, DB))
        self.jeton = QLineEdit()
        self.jeton.setFont(theme.police(14))
        self.jeton.setEchoMode(QLineEdit.EchoMode.Password)
        self.jeton.setPlaceholderText("le même que pour tension_servs")
        self.v.addWidget(self.jeton)
        aide = texte("Gardé dans %APPDATA%\\Monitoring\\config.json, sur ce PC seulement.", 12, role="tres_discret",
                     retour=True)
        self.v.addWidget(aide)
        # J5 : reprendre adresse et jeton du relais.json de tension_servs (lu par l'appli, jamais par Claude)
        self.b_reprendre = Bouton("Reprendre le jeton de tension_servs", "fantome", "cle", petit=True)
        self.b_reprendre.setToolTip("Cherche relais.json à côté de tension_servs.exe (Bureau, Téléchargements, Documents,\n"
                                    "partage du serveur) ; sinon te laisse le choisir.")
        self.b_reprendre.clicked.connect(self.reprendre_jeton)
        self.v.addWidget(self.b_reprendre, 0, Qt.AlignmentFlag.AlignLeft)
        self.info_reprise = texte("", 12.5, role="discret", retour=True)
        self.info_reprise.hide()
        self.v.addWidget(self.info_reprise)
        self.erreur = texte("", 13.5, DB, retour=True)
        definir_ton(self.erreur, "panne")
        self.erreur.hide()
        self.v.addWidget(self.erreur)
        self.v.addSpacing(10)
        self.b_ok = Bouton("Se connecter", "principal", "fleche")
        self.b_annuler = Bouton("Annuler", "fantome")
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addStretch(1)
        h.addWidget(self.b_annuler)
        h.addWidget(self.b_ok)
        self.v.addLayout(h)
        self.b_ok.clicked.connect(self.tester)
        self.b_annuler.clicked.connect(self.annule.emit)
        self.jeton.returnPressed.connect(self.tester)
        self.relais.returnPressed.connect(self.jeton.setFocus)
        self._resultat.connect(self._fin_test)

    def reprendre_jeton(self, chemin=None):
        chemin_trouve, d = (chemin, config.lire_relais_json(chemin)) if chemin else config.chercher_relais_json()
        if d is None and chemin is None:
            from PySide6.QtWidgets import QFileDialog
            choisi, _ = QFileDialog.getOpenFileName(self, "relais.json de tension_servs", str(Path.home()),
                                                    "relais.json (relais.json);;JSON (*.json)")
            if not choisi:
                return
            chemin_trouve, d = choisi, config.lire_relais_json(choisi)
        if d is None:
            self.info_reprise.setText("Ce fichier ne contient pas de jeton lisible.")
            definir_ton(self.info_reprise, "panne")
            self.info_reprise.show()
            return
        # 03/12/2026 : les relais.json copiés sur les PC peuvent garder l'ancienne adresse du serveur Windows
        # (100.64.0.24) : on ne reprend que le JETON ; l'adresse seulement si le champ est vide.
        ancienne = d["adresse"] and d["adresse"].rstrip("/") != self.relais.text().strip().rstrip("/")
        if not self.relais.text().strip():
            self.relais.setText(d["adresse"] or config.DEFAUTS["relais"])
            ancienne = False
        self.jeton.setText(d["jeton"])
        note = f" (adresse du fichier ignorée : {d['adresse']})" if ancienne else ""
        self.info_reprise.setText(f"Jeton repris de {chemin_trouve}{note} : clique « Se connecter » pour l'essayer.")
        definir_ton(self.info_reprise, "ok")
        self.info_reprise.show()

    def preparer(self, conf, premier):
        self.info_reprise.hide()
        self.relais.setText(conf.get("relais", ""))
        self.jeton.setText(conf.get("jeton", ""))
        self.titre.setText("Bienvenue dans Monitoring" if premier else "Relais et jeton")
        self.b_annuler.setVisible(not premier)
        self.erreur.hide()
        self.b_ok.setEnabled(True)
        self.b_ok.setText("Se connecter")
        self.orbe.set_ton("ok")

    def tester(self):
        relais, jeton = self.relais.text().strip(), self.jeton.text().strip()
        if not relais or not jeton:
            self._montrer_erreur("Il faut l'adresse du relais et son jeton.")
            return
        self.b_ok.setEnabled(False)
        self.b_ok.setText("Test…")
        self.erreur.hide()

        def travail():
            try:
                client.lire_etat(relais, jeton)
                self._resultat.emit("", "", relais, jeton)
            except client.ErreurRelais as e:
                self._resultat.emit(e.genre, e.message, relais, jeton)
            except Exception as e:  # noqa: BLE001  C11 : le bouton ne doit jamais rester sur « Test… »
                self._resultat.emit("autre", f"Test impossible ({type(e).__name__}) : vérifie l'adresse du relais.",
                                    relais, jeton)

        threading.Thread(target=travail, daemon=True).start()

    def _fin_test(self, genre, message, relais, jeton):
        self.b_ok.setEnabled(True)
        self.b_ok.setText("Se connecter")
        if genre:
            self._montrer_erreur(message)
            self.orbe.set_ton("panne")
        else:
            self.valide.emit(relais, jeton)

    def _montrer_erreur(self, m):
        self.erreur.setText(m)
        self.erreur.show()
        definir_ton(self.erreur, "panne")


# ---------------------------------------------------------------------------------------------- fenêtre
class Fenetre(Fond):
    def __init__(self, conf=None):
        super().__init__()
        self.conf = conf or config.lire()
        theme.choisir(self.conf.get("theme", "sombre"), self.conf.get("palette", theme.PALETTE_DEFAUT))  # lot 3
        self.setWindowTitle("Monitoring")  # « Monitoring · <systeme.nom> » dès la première mesure (C12)
        self.setMinimumSize(960, 640)
        self.etat = None
        self.derniere_reussite = None
        self.erreur = None           # (genre, message) tant que le relais ne répond pas
        self.sondeur = Sondeur(self)
        from .anim import AnneauFocus
        self.anneau_focus = AnneauFocus(self)
        from .zone_notif import ZoneNotif
        self.zone_notif = ZoneNotif(self)      # icône près de l'horloge + alertes Windows (J7)
        from .mise_a_jour import MiseAJour
        config.ancrer(self.conf)
        self.maj_auto = MiseAJour(self, conf=self.conf)
        self.maj_auto.progres.connect(self._maj_progres)                 # 1.6 : téléchargement depuis GitHub
        self.maj_auto.disponible.connect(self._version_disponible)
        self.maj_auto.quitter_demande.connect(self._quitter_pour_maj)     # lot O : MiseAJour.exe va installer
        self.maj_auto.termine.connect(self._maj_terminee)                 # lot O : MiseAJour.exe fini sans installer
        self.sondeur.recu.connect(self._recu)
        self.sondeur.echec.connect(self._echec)
        self.cnx = Connexion()
        self.gestion = GestionActions(self.cnx, self)
        self.gestion.change.connect(self._suivi_change)

        racine = QVBoxLayout(self)
        racine.setContentsMargins(0, 0, 0, 0)
        self.ecrans = QStackedWidget()
        racine.addWidget(self.ecrans)

        # écran principal
        self.principal = QWidget()
        hp = QHBoxLayout(self.principal)
        hp.setContentsMargins(8, 8, 6, 0)
        hp.setSpacing(0)
        self.nav = Nav()
        hp.addWidget(self.nav)
        droite = QVBoxLayout()
        droite.setContentsMargins(0, 0, 0, 0)
        droite.setSpacing(0)
        haut = QHBoxLayout()
        haut.setContentsMargins(28, 22, 26, 10)
        haut.setSpacing(12)
        titres = QVBoxLayout()
        titres.setSpacing(2)
        self.titre = texte("", 28, B)
        from .widgets import LabelElide
        self.sous_titre = LabelElide("")
        self.sous_titre.setFont(theme.police(13.5))
        definir_role(self.sous_titre, "discret")
        titres.addWidget(self.titre)
        titres.addWidget(self.sous_titre)
        haut.addLayout(titres, 1)
        self.b_maj = Bouton("Mettre à jour", "principal", petit=True)   # J7 : nouvelle version sur le partage
        self.b_maj.hide()
        self.b_maj.clicked.connect(self._mettre_a_jour)
        haut.addWidget(self.b_maj, 0, Qt.AlignmentFlag.AlignVCenter)
        self.direct = Direct()
        haut.addWidget(self.direct, 0, Qt.AlignmentFlag.AlignVCenter)
        self.b_rafraichir = BoutonRond("rafraichir", 38, "Mesurer maintenant")
        self.b_rafraichir.clicked.connect(self.sonder)
        haut.addWidget(self.b_rafraichir, 0, Qt.AlignmentFlag.AlignVCenter)
        droite.addLayout(haut)
        self.bandeau = BandeauHorsLigne()
        self.bandeau.reessayer.connect(self.sonder)
        self.bandeau.hide()
        bloc_bandeau = QHBoxLayout()
        bloc_bandeau.setContentsMargins(18, 0, 18, 0)
        bloc_bandeau.addWidget(self.bandeau)
        droite.addLayout(bloc_bandeau)
        self.pile = QStackedWidget()
        droite.addWidget(self.pile, 1)
        hp.addLayout(droite, 1)

        self.pages = {
            "ensemble": PageEnsemble(), "sites": PageSites(), "services": PageServices(),
            "tailscale": PageTailscale(), "serveur": PageServeur(), "journaux": PageJournaux(self.cnx), "incidents": PageIncidents(self.cnx),
            "batterie": PageBatterie(self.cnx, self.conf), "cloud": PageCloud(self.conf),
            "historique": PageHistorique(self.cnx),                                # v0.7 lot 1
            "admin": PageAdmin(self.conf),                                         # v0.7 lot 2
            "parametres": PageParametres(self),                                    # v0.7 lot 3
            "systeme": PageSysteme(self.cnx),                                      # v0.8 (J9 lot A)
            "monitoring": PageAgents(self.cnx, self.conf),                         # v0.9.2 (J10 lot K)
            "notes": PageBlocNotes(self.cnx, self.conf),                           # bloc-notes (18/12/2026)
        }
        for p in self.pages.values():
            self.pile.addWidget(p)
            p.gestion = self.gestion
            p.aller.connect(lambda cle, p=p: self._aller_depuis_page(p, cle))
            p.action.connect(self.demander_action)
        # v0.7 lot 1 : sauvegardes relues toutes les 10 min (carte de la page Serveur + alerte « trop vieille »)
        from .sauvegardes import SuiviSauvegardes
        self.suivi_sauvegardes = SuiviSauvegardes(self.cnx, self)
        self.suivi_sauvegardes.recu.connect(self.pages["serveur"].poser_sauvegardes)
        self.suivi_sauvegardes.recu.connect(self.zone_notif.sauvegardes_recues)
        self.pages["systeme"].suivi.recu.connect(self.zone_notif.systeme_recu)   # v0.8 (J9 lot A) : alertes
        self.confirmation = Confirmation(self)
        self.confirmation.confirme.connect(self._action_confirmee)
        self.attente = EcranAttente()
        self.attente.reessayer.connect(self.sonder)
        self.attente.reglages.connect(lambda: self.ouvrir_reglages(False))
        self.pile.addWidget(self.attente)

        self.premier = EcranPremier()
        self.premier.valide.connect(self._reglages_valides)
        self.premier.annule.connect(lambda: self.ecrans.setCurrentWidget(self.principal))
        self.ecrans.addWidget(self.principal)
        self.ecrans.addWidget(self.premier)

        self.nav.choisi.connect(self._page_choisie)
        self.nav.b_theme.clicked.connect(self.basculer_theme)
        self.page_courante = "ensemble"

        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self.sonder)
        self.horloge = QTimer(self)
        self.horloge.timeout.connect(self._tic)
        self.horloge.start(1000)

        self._appliquer_theme(animer=False)
        if config.est_configure(self.conf):
            self.demarrer()
        else:
            self.ouvrir_reglages(True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.confirmation.isVisible():
            self.confirmation.setGeometry(self.rect())
        ap = getattr(self, "_apercu", None)              # testeur 04/12 n° 3 : l'aperçu du cloud suit la fenêtre
        if ap is not None and ap.isVisible():
            ap.setGeometry(self.rect())
        # barre latérale plus étroite sur les petites fenêtres (PC du lycée, fenêtre à moitié d'écran)
        self.nav.setFixedWidth(250 if self.width() >= 1150 else 236)

    # ------------------------------------------------------------------ cycle
    def demarrer(self):
        self.ecrans.setCurrentWidget(self.principal)
        self.sondeur.relais = self.cnx.relais = self.conf["relais"]
        self.sondeur.jeton = self.cnx.jeton = self.conf["jeton"]
        self.etat = None
        self.erreur = None
        self.attente.attente(self.conf["relais"])
        self.pile.setCurrentWidget(self.attente)
        self.titre.setText("Monitoring")
        self.sous_titre.setText("Connexion au relais…")
        self.direct.set("transition", "Connexion…")
        self.nav.choisir(self.page_courante, animer=False)
        self.sonder()
        self.minuteur.start(INTERVALLE_MS)

    def sonder(self):
        self.sondeur.sonder()

    def _recu(self, etat, ms):
        premier = self.etat is None
        self.etat = etat
        self.erreur = None
        self.derniere_reussite = time.monotonic()
        self.aller_retour_ms = ms
        self.bandeau.hide()
        self.gestion.maj_etat(etat)
        # 03/12/2026 (testeur) : seules la page visible et la Vue d'ensemble (historique des courbes) sont mises à jour
        # à chaque mesure ; une page cachée l'est quand on l'ouvre (_montrer_page). Avant : 9-18 ms toutes les 5 s.
        # Testeur 04/12 n° 9 : fenêtre rangée près de l'horloge → aucune page mise à jour, sauf la Vue d'ensemble
        # (ses mini-courbes des 5 dernières minutes seraient sinon figées puis trouées à la réouverture) ; alertes,
        # icône et pilule compacte continuent ; le reste est fait à la réouverture (showEvent / _montrer_page).
        cachee = not self.isVisible()
        visible = self.pages.get(self.page_courante)
        for cle, p in self.pages.items():
            p.hors_ligne = False
            if cle == "ensemble" or (p is visible and not cachee):
                p.maj(etat)
                p._etat_vu = etat
        if not cachee:
            self._planifier_cachees()
        self.zone_notif.recu(etat)
        self._cadence()
        self._marques_nav(etat)
        self._tic()
        if premier or self.pile.currentWidget() is self.attente:
            self._montrer_page(self.page_courante, animer=True)

    def _regler_cadence(self, *_):
        """1.6 : animations à la fréquence de l'écran où se trouve la fenêtre."""
        from .anim import regler_ecran
        ecran = self.screen()
        if ecran is not None:
            regler_ecran(ecran.refreshRate())
            if ecran is not getattr(self, "_ecran_suivi", None):
                self._ecran_suivi = ecran
                ecran.refreshRateChanged.connect(self._regler_cadence)

    def showEvent(self, e):
        super().showEvent(e)
        self._regler_cadence()
        wh = self.windowHandle()
        if wh is not None and wh is not getattr(self, "_wh_suivi", None):
            self._wh_suivi = wh
            wh.screenChanged.connect(self._regler_cadence)
        if self.etat is not None:                    # testeur 04/12 n° 9 : rattrapage après la zone de notification
            visible = self.pages.get(self.page_courante)
            if visible is not None and getattr(visible, "_etat_vu", None) is not self.etat:
                visible.maj(self.etat)
                visible._etat_vu = self.etat
            self._planifier_cachees()

    def a_jour(self):
        """Première mesure reçue ET toutes les pages (même cachées) à jour (utile aux tests)."""
        return self.etat is not None and all(getattr(p, "_etat_vu", None) is self.etat for p in self.pages.values())

    def _version_disponible(self, v):
        if self.maj_auto.processus is not None:          # lot O : construction déjà lancée : le bouton reste tel quel
            return
        a_construire = getattr(self.maj_auto, "a_construire", False)
        self._b_maj_occupe(False)
        self.b_maj.setText(f"Mettre à jour ({v.split()[0]}" + (" · à construire)" if a_construire else ")"))
        if a_construire:                                 # lot O : un clic = construction ici puis installation
            self.b_maj.setToolTip(f"Version {v} prête dans le code du serveur, pas encore construite (tu as la "
                                  f"{VERSION}). Un clic : construction sur ce PC (5 à 10 min, Monitoring reste "
                                  "ouvert), puis installation et relance automatiques.")
        elif getattr(self.maj_auto, "depuis_github", False):
            self.b_maj.setToolTip(f"Version {v} publiée sur GitHub (tu as la {VERSION}). Un clic : téléchargement, "
                                  "vérification, installation et relance automatiques.")
        else:
            self.b_maj.setToolTip(f"Version {v} prête sur le serveur (tu as la {VERSION}). L'appli se ferme, "
                                  "s'installe et se relance toute seule.")
        self.b_maj.show()
        if self.zone_notif.tray is not None:
            self.zone_notif.tray.showMessage("Nouvelle version de Monitoring", f"Version {v} prête : bouton "
                                             "« Mettre à jour » en haut de la fenêtre.")

    def _mettre_a_jour(self, _coche=False, github=False):
        # J10 lot I : MiseAJour.exe (ou 2_installer.cmd /attendre) lancé dans un fil, puis sortie garantie de l'appli
        if getattr(self, "_maj_en_cours", False):       # lot O : clic pendant la préparation / la construction
            return
        if not getattr(self, "_maj_branchee", False):
            self._maj_branchee = True
            self.maj_auto.lance.connect(self._maj_lancee)
        self._b_maj_occupe(True)
        self.b_maj.setText("Préparation de la mise à jour…")
        self.maj_auto.installer_en_fond(github)

    def _maj_progres(self, x):
        self.b_maj.setText(f"Téléchargement {round(100 * x)} %" if x < 1 else "Vérification…")

    def _maj_lancee(self, ok):
        if ok and getattr(self.maj_auto, "a_construire", False):
            # lot O : construction dans la fenêtre « Mise à jour de Monitoring » ; l'appli reste ouverte jusqu'à
            # l'installation (MiseAJour.exe demande alors la sortie : _quitter_pour_maj)
            self.b_maj.setText("Construction en cours…")
            self.b_maj.setToolTip("Suivi dans la fenêtre « Mise à jour de Monitoring ». Monitoring se fermera et se "
                                  "relancera tout seul à l'installation.")
        elif ok:
            self.zone_notif.quitter()
        else:
            self._b_maj_occupe(False)
            self.b_maj.setText("Mise à jour impossible" if getattr(self.maj_auto, "raison", "") else
                               "Partage injoignable")
            if getattr(self.maj_auto, "raison", ""):
                self.b_maj.setToolTip(self.maj_auto.raison)

    def _b_maj_occupe(self, occupe):
        """Correction 10 (lot O) : pendant la préparation / la construction, le bouton n'est PAS désactivé (désactivé,
        son texte tombait à 2:1 de contraste en clair) : il passe en bouton neutre lisible et ignore les clics."""
        self._maj_en_cours = occupe
        self.b_maj.setEnabled(True)
        self.b_maj.genre = "normal" if occupe else "principal"
        self.b_maj.setCursor(Qt.CursorShape.ArrowCursor if occupe else Qt.CursorShape.PointingHandCursor)
        self.b_maj.update()

    def _quitter_pour_maj(self):
        """Lot O : MiseAJour.exe (ou 2_installer.cmd) installe : sortie propre et garantie (sortie.quitter)."""
        self.zone_notif.quitter()

    def _maj_terminee(self):
        """Lot O : MiseAJour.exe s'est terminé sans fermer l'appli (échec de construction, déjà à jour…)."""
        self._b_maj_occupe(False)
        v = self.maj_auto.version
        if getattr(self.maj_auto, "raison", ""):
            self.b_maj.setText("Mise à jour impossible")
            self.b_maj.setToolTip(self.maj_auto.raison)
            return
        self.b_maj.setText(f"Mettre à jour ({v.split()[0]})" if v else "Mettre à jour")
        self.maj_auto.verifier()

    def closeEvent(self, e):
        # croix : rangée près de l'horloge (suivi et alertes continuent), sauf si Louis a décoché l'option
        if self.zone_notif.garder_a_la_fermeture():
            e.ignore()
            self.hide()
            return
        super().closeEvent(e)
        # J10 lot I : option « Rester près de l'horloge » décochée : avec l'icône (setQuitOnLastWindowClosed(False)),
        # fermer la fenêtre ne quittait pas, le processus restait caché ; on quitte vraiment (sortie garantie)
        if self.zone_notif.tray is not None and not self.zone_notif.quitter_vraiment:
            QTimer.singleShot(0, self.zone_notif.quitter)

    def _planifier_cachees(self):
        """Pages cachées mises à jour une par une (120 ms d'écart) : données toujours prêtes, sans pic de calcul."""
        if getattr(self, "_t_cachees", None) is None:
            self._t_cachees = QTimer(self)
            self._t_cachees.setInterval(120)
            self._t_cachees.timeout.connect(self._maj_une_cachee)
        if not self._t_cachees.isActive():
            self._t_cachees.start()

    def _maj_une_cachee(self):
        if self.etat is None:
            self._t_cachees.stop()
            return
        for p in self.pages.values():
            if getattr(p, "_etat_vu", None) is not self.etat:
                p._etat_vu = self.etat          # d'abord : une page qui plante ne bloque pas les suivantes
                try:
                    p.maj(self.etat)
                except Exception:  # noqa: BLE001
                    import traceback
                    traceback.print_exc()
                return
        self._t_cachees.stop()

    def _echec(self, genre, message):
        self.erreur = (genre, message)
        self.zone_notif.echec(message)
        if self.etat is None:
            self.attente.hors_ligne(genre, message, self.conf["relais"])
            self.pile.setCurrentWidget(self.attente)
            self.titre.setText("Monitoring")
            self.sous_titre.setText("Pas encore de mesure")
        else:
            if not self.bandeau.isVisible():
                self.bandeau.show()
                apparaitre([self.bandeau], 0, 0, 450)
            self.bandeau.set(message, self.etat["heure"])
            self.nav.orbe.set_ton("hors_ligne")
            for el in self.nav.elements.values():       # testeur : les points des onglets gardaient leur vert
                if hasattr(el, "set_ton"):
                    el.set_ton("inconnu")
            self.nav.maj_tons()
            # l'appli n'atteint plus le relais : pastilles des sites en icône Tailscale (appareil sans réseau)
            for p in self.pages.values():
                if not p.hors_ligne:
                    p.hors_ligne = True
                    p._etat_vu = None                    # à refaire à l'ouverture
            visible = self.pages.get(self.page_courante)
            if visible is not None:
                visible.maj(self.etat)
                visible._etat_vu = self.etat
            self._planifier_cachees()
        self.direct.set("panne", "Jeton refusé" if genre == "jeton" else "Hors ligne")

    def _tic(self):
        if self.erreur is None and self.derniere_reussite is not None:
            s = int(time.monotonic() - self.derniere_reussite)
            self.direct.set("ok", "En direct", "à l'instant" if s < 2 else f"il y a {s} s")

    # ------------------------------------------------------------------ actions
    def demander_action(self, cible, sens):
        if self.etat is None or self.erreur is not None:
            return
        self.confirmation.ouvrir(cible, sens, self.etat)

    def _action_confirmee(self, cible, sens, nom):
        self.gestion.envoyer(cible, sens, nom)
        self._cadence()

    def _suivi_change(self, cible):
        for p in self.pages.values():
            if hasattr(p, "suivi_change"):
                p.suivi_change(cible)
        self._cadence()

    def _cadence(self):
        """Sondage toutes les 1 s pendant un ordre (ou une action vue dans actions_en_cours), sinon 5 s."""
        if not self.minuteur.isActive():
            return
        voulu = INTERVALLE_ACTION_MS if self.gestion.en_cours() or (self.etat and self.etat["actions_en_cours"]) \
            else INTERVALLE_MS
        if self.minuteur.interval() != voulu:
            self.minuteur.setInterval(voulu)

    def _marques_nav(self, etat):
        n = self.nav.elements
        self.nav.orbe.set_ton({"ok": "ok", "attention": "attention", "panne": "panne"}.get(etat["resume"]["niveau"], "inconnu"))
        nom = etat["systeme"]["nom"]
        self.nav.serveur.setText(nom or "serveur")
        self.setWindowTitle(f"Monitoring · {nom}" if nom else "Monitoring")
        if self.pile.currentWidget() is self.pages.get(self.page_courante):
            self.sous_titre.setText(self.pages[self.page_courante].sous_titre)  # sous-titre qui cite systeme.nom
        e_sites = [etat_du_site(s, etat) for s in etat["sites"]]
        n["sites"].set_ton("panne" if {"panne", "vide"} & set(e_sites) else
                           "gardien" if "gardien" in e_sites else
                           ("attention" if {"travaux", "reseau"} & set(e_sites) else "ok"))
        e_sv = [etat_service(s) for s in etat["services"]]
        n["services"].set_ton("panne" if "panne" in e_sv else ("attention" if "arret" in e_sv else "ok"))
        ts = etat["tailscale"]
        # C12 : attention aussi si un appareil role=serveur est hors ligne (comme resume() côté serveur)
        serveur_absent = any(a["role"] == "serveur" and a["en_ligne"] is False for a in ts["appareils"])
        princ = serveur_principal(etat)
        serveur_absent = serveur_absent or (princ is not None and princ["en_ligne"] is False)
        n["tailscale"].set_ton("attention" if ts["dns_ok"] is False or serveur_absent else "ok")
        n["serveur"].set_ton("ok" if etat["ssh"]["actif"] in ("active", None) else "panne")
        n["ensemble"].set_ton({"attention": "attention", "panne": "panne"}.get(etat["resume"]["niveau"]))
        self.nav.maj_tons()

    # ------------------------------------------------------------------ pages
    def _page_choisie(self, cle):
        self.page_courante = cle
        if self.etat is not None or cle in ("batterie", "cloud", "journaux", "incidents", "historique", "admin", "parametres",
                                                 "notes"):
            self._montrer_page(cle, animer=True)

    def _montrer_page(self, cle, animer=True):
        page = self.pages[cle]
        self.titre.setText(page.titre)
        self.sous_titre.setText(page.sous_titre)
        if self.pile.currentWidget() is page and not animer:
            return
        avant_page = self.pile.currentWidget()
        ap = getattr(self, "_apercu", None)              # testeur 04/12 n° 2 : l'aperçu du cloud ne reste pas
        if ap is not None and ap.isVisible() and cle != "cloud":   # par-dessus une autre page (menu de l'icône…)
            ap.fermer()
        source, self._source = getattr(self, "_source", None), None
        if self.etat is not None and getattr(page, "_etat_vu", None) is not self.etat:
            page.maj(self.etat)                          # page cachée pendant les dernières mesures : à jour avant d'apparaître
            page._etat_vu = self.etat
        if avant_page is not page:
            page.par_defaut()                            # 1.6 : tout replié, sauf ce qui a un problème
        # J8 (lot 4) : transition D « profondeur verre » (anim.ProfondeurVerre) : copie des pixels affichés (pas de
        # rendu) pour l'ancienne page, un seul rendu de la nouvelle à l'image suivante ; clic pendant le passage :
        # on repart de l'image à l'écran. Carte cliquée : la page apparaît à travers la carte qui grandit.
        from .anim import ProfondeurVerre, image_affichee
        anime = animer and avant_page is not None and avant_page is not page and self.pile.isVisible()
        image_avant = zone_source = None
        if anime:
            image_avant = image_affichee(self.pile)
            if source is not None:
                try:
                    zone_source = QRect(source.mapTo(self.pile, QPoint(0, 0)), source.size())
                except RuntimeError:
                    zone_source = None
        self.pile.setCurrentWidget(page)
        if anime:
            ProfondeurVerre.de(self.pile).lancer(image_avant, page, zone_source)
        elif avant_page is not page:
            ProfondeurVerre.arreter(self.pile)

    def _aller_depuis_page(self, page, cle):
        self._source = getattr(page, "source_transition", None)
        page.source_transition = None
        self.nav.choisir(cle)

    def aller(self, cle):
        self.nav.choisir(cle)

    # ------------------------------------------------------------------ réglages et thème
    def ouvrir_reglages(self, premier):
        self.premier.preparer(self.conf, premier)
        self.ecrans.setCurrentWidget(self.premier)
        apparaitre([self.premier.carte], 0, 0, 600)

    def _reglages_valides(self, relais, jeton):
        self.conf["relais"], self.conf["jeton"] = relais, jeton
        try:
            config.ecrire(self.conf)
        except Exception as e:  # noqa: BLE001  C11 + réserve 4 de J1 : toute erreur d'écriture est affichée : l'échec est affiché (sinon il faudrait tout redonner au prochain lancement)
            self.premier._montrer_erreur(f"Réglages non enregistrés ({type(e).__name__}) dans "
                                         f"{config.dossier()} : corrige les droits du dossier puis réessaie.")
            self.premier.orbe.set_ton("panne")
            return
        self.demarrer()

    def basculer_theme(self):
        self.conf["theme"] = "clair" if self.conf.get("theme") == "sombre" else "sombre"
        try:
            config.ecrire(self.conf)
        except OSError:
            pass
        self._appliquer_theme(animer=True)

    def _appliquer_theme(self, animer=True):
        voile = None
        if animer and self.isVisible():
            # fondu entre l'ancien et le nouveau thème : image de l'ancien posée par-dessus, qui s'efface
            voile = QLabel(self)
            from .anim import image_affichee       # testeur 04/12 n° 6 : copie de l'écran affiché, pas de grab()
            voile.setPixmap(image_affichee(self))
            voile.setGeometry(self.rect())
            voile.show()
        theme.choisir(self.conf.get("theme", "sombre"), self.conf.get("palette", theme.PALETTE_DEFAUT))  # lot 3
        app = QApplication.instance()
        if app is not None:
            theme.appliquer(app, [self] + [w for w in QApplication.topLevelWidgets() if w is not self])
        self.nav.b_theme.icone = "lune" if theme.courant()["nom"] == "clair" else "soleil"
        Verre.vider_caches()                         # testeur 04/12 n° 5 : images des anciennes palettes oubliées
        visible = self.pile.currentWidget()
        for p in self.pages.values():
            p.rafraichir_theme()
            if self.etat is not None:
                if p is visible:
                    p.maj(self.etat)
                    p._etat_vu = self.etat
                else:                                # testeur 04/12 n° 6 : les autres, étalées (_planifier_cachees)
                    p._etat_vu = None
        if self.etat is not None:
            self._planifier_cachees()
        for w in self.findChildren(Pastille):
            w.rafraichir_theme()
        self.update()
        barre_titre_sombre(self, theme.courant()["nom"] == "sombre")
        if voile is not None:
            eff = QGraphicsOpacityEffect(voile)
            voile.setGraphicsEffect(eff)
            anim_valeur(voile, 1.0, 0.0, 450, DOUX, lambda v: eff.setOpacity(float(v)), voile.deleteLater)


# ---------------------------------------------------------------------------------------------- Windows
def barre_titre_sombre(fenetre, sombre):
    """Windows 11 : barre de titre sombre ou claire assortie au thème (sans effet ailleurs)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        valeur = ctypes.c_int(1 if sombre else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(fenetre.winId()), 20, ctypes.byref(valeur),
                                                   ctypes.sizeof(valeur))
    except Exception:
        pass


def icone_appli():
    # J5 : icône dessinée une fois (orbe centré, app/monitoring.png), aussi utilisée par le .exe (monitoring.ico)
    fichier = Path(__file__).resolve().parent / "monitoring.png"
    if fichier.exists():
        return QIcon(str(fichier))
    pm = QPixmap(256, 256)
    pm.fill(Qt.GlobalColor.transparent)
    o = Orbe(200)
    o.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    o.render(pm, QPoint(round((256 - o.width()) / 2), round((256 - o.height()) / 2) + 6))
    return QIcon(pm)


def creer_application(argv=None):
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Louis.Monitoring")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("Monitoring")
    app.setFont(theme.police(14))
    app.setWindowIcon(icone_appli())
    # 03/12/2026 (fluidité) : le ramasse-miettes de Python faisait de petites pauses pendant les animations ; seuils
    # relevés (les objets de l'appli vivent longtemps, peu de cycles).
    import gc
    gc.set_threshold(20000, 50, 100)
    return app


class ApparitionDouce(QObject):
    """19/12/2026 (note de Louis : « grisillement » au lancement) : la fenêtre était montrée avant son premier dessin
    (fond gris de Windows le temps de peindre le verre) et la barre de titre passait en sombre APRÈS l'affichage.
    Ici la fenêtre est montrée à opacité 0, puis apparaît en 160 ms juste après son premier dessin (secours : 1,5 s).
    Rien n'est lu dans le dessin de la fenêtre (pas de grab : voir anim._fenetre_prete)."""

    DUREE_MS = 160
    SECOURS_MS = 1500

    def __init__(self, fen):
        super().__init__(fen)
        self.fen = fen
        self.fait = False
        self.anim = None
        fen.setWindowOpacity(0.0)
        fen.installEventFilter(self)
        QTimer.singleShot(self.SECOURS_MS, self.montrer)

    def eventFilter(self, objet, ev):
        if not self.fait and objet is self.fen and ev.type() == QEvent.Type.Paint:
            QTimer.singleShot(0, self.montrer)   # après la fin de ce premier dessin
        return False

    def montrer(self):
        if self.fait:
            return
        self.fait = True
        self.fen.removeEventFilter(self)
        a = QVariantAnimation(self)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setDuration(self.DUREE_MS)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.valueChanged.connect(lambda v: self.fen.setWindowOpacity(float(v)))
        a.finished.connect(lambda: self.fen.setWindowOpacity(1.0))
        self.anim = a
        a.start()


def preparer_apparition(f):
    """Première apparition de la fenêtre (lancement normal, ou depuis l'icône après un lancement --cache) : apparition
    douce une seule fois ; ensuite rien (la fenêtre est déjà dessinée)."""
    if getattr(f, "_deja_montree", False) or f.isVisible():
        return
    f._deja_montree = True
    f._apparition = ApparitionDouce(f)


Fenetre.preparer_apparition = preparer_apparition


def main():
    app = creer_application()
    f = Fenetre()
    f.resize(1280, 800)
    # barre de titre sombre posée AVANT l'affichage (winId() crée la fenêtre Windows sans la montrer)
    barre_titre_sombre(f, theme.courant()["nom"] == "sombre")
    if "--cache" in sys.argv and f.zone_notif.tray is not None:
        pass                                     # lancé avec Windows : seulement l'icône près de l'horloge
    else:
        preparer_apparition(f)
        f.show()
    # testeur 04/12 n° 10 : les ~70 000 objets de l'interface vivent toute la session : une fois l'appli construite
    # (et la première mesure arrivée), ils sortent du ramasse-miettes (passes de génération 2 de 66-69 ms sinon)
    import gc

    def geler():
        gc.collect()
        gc.freeze()
    QTimer.singleShot(8000, geler)
    # J10 lot I : la sortie (« Quitter », « Mettre à jour », dernière fenêtre fermée) ne passe plus par la fin normale de
    # Python (atexit de paramiko, fils non daemon) : os._exit après flush, et au plus tard 2 s après quitter()
    from . import sortie
    sortie.armer()
    sortie.fin_de_boucle(app.exec())
