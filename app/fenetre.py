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
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QLinearGradient, QPainterPath, QRadialGradient, QBrush, QPainter, QPen, QPixmap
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
        self.apparition = 1.0             # enfant : opacité pendant que le menu se déroule
        self.angle = 0.0                  # groupe : chevron (0 = replié, 90 = déroulé)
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
        s = max(0.0, min(1.0, self._survol))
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
            coul = melange(t["discret"], t["texte"], self._survol)
        c_ic = 17 if enfant else 19
        x_txt = 62 if enfant else 46
        g_ic, dx = c_ic * (1 + .16 * s), 0 if self.genre == "groupe" else 3 * s                   # survol : l'icône grossit, le texte avance un peu
        icones.dessiner(p, self.icone, QRectF((34 if enfant else 16) + (c_ic - g_ic) / 2, r.center().y() - g_ic / 2,
                                              g_ic, g_ic), coul)
        if self.genre == "groupe":
            from .depliant import dessiner_chevron
            dessiner_chevron(p, QPointF(r.right() - 18, r.center().y()), self.angle, coul)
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


class Nav(Verre):
    """1.6 : 5 entrées. Un menu se déroule au clic (il reste ouvert) ou au survol. 23/12/2026 (Louis) : ouvert par
    survol sans clic, il se replie dès que le curseur passe sur une autre entrée, au-dessus comme au-dessous. Au repos,
    un seul menu est ouvert : `repos`, celui de la page affichée ou le dernier cliqué.
    Ce que l'on vise ne bouge jamais sous la souris : `_point` retient l'élément visé et sa hauteur ; quand un menu se
    replie au-dessus, ce sont les entrées du haut qui descendent (décalage `_r_dec`, rendu quand la souris s'en va)."""
    choisi = Signal(str)
    DELAI_SURVOL_MS = 110
    DELAI_SORTIE_MS = 320
    RATTRAPAGE = .35          # px remontés par px de souris vers le bas (moitié vers le haut)…
    LENT = 400                # … si elle va moins vite (px/s) : un geste vif vise un endroit, il ne doit pas bouger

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
        self.zone = QWidget()                 # place réservée : entrées et pages y sont posées à la main (_placer)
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
        self.pages_de, self.groupe_de, self._r_ouv = {}, {}, {}
        for cle, lib, ic, pages in GROUPES:
            if not pages:
                el = self.elements[cle] = ElementNav(cle, lib, ic, self)
                el.clicked.connect(lambda _=False, c=cle: self.choisir(c))
                continue
            g = self.groupes[cle] = ElementNav(cle, lib, ic, self, "groupe")
            g.clicked.connect(lambda _=False, c=cle: self._clic_groupe(c))
            self.pages_de[cle] = pages
            self._r_ouv[cle] = Ressort(self, 0.0, 300, 34.6, quand=lambda _v: self._placer())
            for c in pages:
                el = self.elements[c] = ElementNav(c, *infos[c], self, "enfant")
                el.clicked.connect(lambda _=False, c=c: self.choisir(c))
                el.hide()
                self.groupe_de[c] = cle
        for el in (*self.elements.values(), *self.groupes.values()):
            el.installEventFilter(self)
        self.elements["parametres"] = self.b_reglages
        self._point = None                    # (élément visé, sa hauteur dans la zone) : il ne bouge pas
        self._r_dec = Ressort(self, 0.0, 300, 34.6, quand=lambda _v: self._placer())
        self._y_souris, self._t_souris, self._reste = None, 0.0, 0.0
        self.setMouseTracking(True)
        self._pos_repli = None                # curseur au moment d'un repli : une entrée qui passe dessous n'ouvre rien
        self.repos = None
        self.ouverts = set()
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
        self._t_sortie.timeout.connect(self.refermer)
        self._filet = FiletSurvol(self, self._t_sortie.start)
        self._t_sortie.setInterval(self.DELAI_SORTIE_MS)

    # -------------------------------------------------------------- menus
    def _hauteurs(self):
        """(entrée, page d'un menu, écart) : tout tient même avec tous les menus déroulés, jusqu'à 28 px par page."""
        nb_e, nb_p = len(GROUPES), len(self.groupe_de)
        k = max(.74, min(1.0, self.zone.height() / (nb_e * 48 + nb_p * 40)))
        return int(44 * k), int(36 * k), 2 if k < .9 else 4       # arrondi vers le bas : la dernière page tient toujours

    def _total(self, ouverts):
        h, hp, e = self._hauteurs()
        return len(GROUPES) * (h + e) + sum(len(self.pages_de[g]) * (hp + 2) for g in ouverts)

    def _hauteurs_de(self, ouverture):
        """({clé: hauteur dans la zone}, total), sans décalage ; `ouverture(menu)` de 0 (replié) à 1 (déroulé)."""
        h, hp, ecart = self._hauteurs()
        y, ys = 0.0, {}
        for cle, _l, _i, pages in GROUPES:
            ys[cle] = y
            y += h + ecart
            if pages:
                o = ouverture(cle)
                for i, c in enumerate(pages):
                    ys[c] = y + i * (hp + 2) * o - (1 - o) * 6
                y += len(pages) * (hp + 2) * o
        return ys, y

    def _placer(self):
        z = self.zone.geometry()
        h, hp, _e = self._hauteurs()
        ouv = {g: max(0.0, min(1.0, r.valeur)) for g, r in self._r_ouv.items()}
        ys, total = self._hauteurs_de(ouv.get)
        if self._point is not None:
            el, y = self._point
            self._r_dec.valeur = self._r_dec.cible = y - ys[el.cle]
            self._r_dec.vitesse = 0.0
        dec = max(0.0, min(self._r_dec.valeur, z.height() - total))
        for cle, _l, _i, pages in GROUPES:
            tete = self.groupes.get(cle) or self.elements[cle]
            if tete.height() != h:
                tete.setFixedHeight(h)
            tete.setGeometry(z.left(), round(z.top() + dec + ys[cle]), z.width(), h)
            if not pages:
                continue
            o = ouv[cle]
            tete.angle = 90 * o
            tete.update()
            n = len(pages)
            for i, c in enumerate(pages):
                el = self.elements[c]
                if el.height() != hp:
                    el.setFixedHeight(hp)
                el.setGeometry(z.left(), round(z.top() + dec + ys[c]), z.width(), hp)
                el.apparition = max(0.0, min(1.0, 1.4 * (o * (1 + .2 * (n - 1)) - .2 * i) - .4))   # l'une après l'autre
                el.setVisible(o > .02)
                el.update()
        self._poser_pilule()

    def _fixer(self, el):
        """`el` reste où il est pendant que les menus bougent ; None : tout revient en place."""
        if el is not None:
            self._point = (el, el.y() - self.zone.geometry().top())
        elif self._point is not None or self._r_dec.valeur:
            self._point = None
            if self.isVisible():
                self._r_dec.vers(0.0)
            else:
                self._r_dec.poser(0.0)

    def _ouvrir(self, ouverts, animer=True, garder=None):
        """`garder` : menu demandé à l'instant. Fenêtre basse : la place manque, les autres se replient."""
        self.ouverts = set(ouverts)
        for g in sorted(self.ouverts, key=lambda x: (x == garder, x == self.repos)):
            if self._total(self.ouverts) <= self.zone.height() or len(self.ouverts) == 1:
                break
            self.ouverts.discard(g)
        for g, r in self._r_ouv.items():
            v = 1.0 if g in self.ouverts else 0.0
            if animer and self.isVisible():
                if r.cible != v:
                    r.vers(v)
            elif r.valeur != v or r.cible != v:
                r.poser(v)
            self.groupes[g].setAccessibleDescription("Déroulé" if v else "Replié")
        self._placer()
        self._viser_pilule(animer)
        self.maj_tons()

    def refermer(self):
        """Souris sortie des entrées : il ne reste que le menu de repos."""
        self._t_survol.stop()
        self._vise = None                              # sortie ratée par Qt : au retour, le menu se rouvre
        self._pos_repli = QCursor.pos()
        self._y_souris = None
        self._fixer(None)
        voulu = {self.repos} if self.repos else set()
        if self.ouverts != voulu:
            self._ouvrir(voulu)

    def _rattraper(self, y):
        """Le vide laissé en haut se résorbe pendant que la souris bouge (jamais quand elle est immobile)."""
        avant, self._y_souris = self._y_souris, y
        if avant is None or self._point is None or self._r_dec.valeur <= 0:
            return
        dy = y - avant
        from .anim import Horloge, phase
        dt, self._t_souris = min(.016, max(.001, phase() - self._t_souris)), phase()
        if not dy or abs(dy) / dt > self.LENT:
            return
        if not self._reste:
            Horloge.get().abonner(self._pas_souris)              # une fois par image, quelle que soit la souris
        self._reste += dy * self.RATTRAPAGE if dy > 0 else -dy * self.RATTRAPAGE / 2

    def _pas_souris(self, _dt):
        from .anim import Horloge
        Horloge.get().desabonner(self._pas_souris)
        pas, self._reste = min(self._r_dec.valeur, self._reste), 0.0
        if pas > 0 and self._point is not None:
            self._point = (self._point[0], self._point[1] - pas)
            self._placer()

    def _clic_groupe(self, g):
        self._t_survol.stop()
        self._fixer(self.groupes[g] if self.underMouse() else None)
        if g in self.ouverts and self.repos == g:
            self.repos = None                          # deuxième clic : replié
            self._ouvrir(())
        else:
            self.repos = g                             # déroulé (ou déjà déroulé par le survol : il reste)
            self._ouvrir({g}, garder=g)

    def _survoler(self):
        """L'entrée visée ouvre son menu ; tout autre menu ouvert par survol se replie."""
        el = self.groupes.get(self._vise) or self.elements.get(self._vise)
        if el is None:
            return
        g = self._vise if self._vise in self.groupes else self.groupe_de.get(self._vise)
        repos = {self.repos} if self.repos else set()
        haut, place = el.y() - self.zone.geometry().top(), self.zone.height()
        for voulu in ([{g} | repos, {g}] if g else [repos]):
            ys, total = self._hauteurs_de(lambda x: float(x in voulu))
            dec = haut - ys[self._vise]
            if -1 <= dec and dec + total <= place + 1:
                break
        else:                                          # fenêtre trop basse : rien ne s'ouvre, le reste se replie
            voulu = self.ouverts & ({g} | repos)
        self._fixer(el)
        if voulu != self.ouverts:
            self._ouvrir(voulu, garder=g)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if isinstance(obj, ElementNav):
            if t in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                self._rattraper(ev.globalPosition().y())
                if t == QEvent.Type.MouseMove and self._vise == obj.cle:
                    return False
                if self._pos_repli is not None and \
                        (ev.globalPosition().toPoint() - self._pos_repli).manhattanLength() <= 1:
                    return False                       # c'est l'entrée qui a bougé, pas la souris
                self._pos_repli = None
                self._vise = obj.cle
                self._t_sortie.stop()
                self._filet.armer()                    # retour après une sortie ratée par Qt : pas de nouvel Enter
                self._t_survol.start(self.DELAI_SURVOL_MS)
            elif t == QEvent.Type.Leave:
                self._vise = None
                self._t_survol.stop()
                self._t_sortie.start()
        return False

    def mouseMoveEvent(self, e):
        """Souris dans l'interstice entre deux entrées : rien ne se replie."""
        z, y = self.zone.geometry(), e.position().y()
        haut = self.elements[GROUPES[0][0]].y()
        bas = max(x.geometry().bottom() for x in (*self.groupes.values(), *self.elements.values()) if x.parent() is self
                  and isinstance(x, ElementNav) and x.isVisible())
        if haut <= y <= bas and z.left() <= e.position().x() <= z.right():
            self._t_sortie.stop()
        elif not self._t_sortie.isActive() and (self.ouverts != {self.repos} - {None} or self._point is not None):
            self._t_sortie.start()                               # dans le vide de la barre : comme dehors
        super().mouseMoveEvent(e)

    def enterEvent(self, e):
        self._filet.armer()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._filet.desarmer()
        self._t_survol.stop()
        self._t_sortie.start()
        super().leaveEvent(e)

    def maj_tons(self):
        """Un menu replié montre le point de sa page la plus grave ; déroulé, chaque page montre le sien."""
        for g, el in self.groupes.items():
            tons = [self.elements[c].ton for c in self.pages_de[g] if self.elements[c].ton in GRAVITE_TON]
            el.set_ton(min(tons, key=GRAVITE_TON.get) if tons and g not in self.ouverts else None)

    # -------------------------------------------------------------- page choisie et pilule
    def choisir(self, cle, animer=True):
        change = cle != self.courant
        self.courant = cle
        if change:
            g = self.groupe_de.get(cle)
            self.repos = g
            el = self.elements[cle]
            self._fixer(el if isinstance(el, ElementNav) and el.underMouse() and animer else None)
            self._ouvrir({g} if g else (), animer)
        self._viser_pilule(animer)
        if change:
            self.choisi.emit(cle)

    def _porteur(self):
        """La page affichée, ou l'en-tête de son menu s'il est replié."""
        g = self.groupe_de.get(self.courant)
        return self.groupes[g] if g and g not in self.ouverts else self.elements[self.courant]

    def _viser_pilule(self, animer=True):
        if self.courant is None:
            return
        el = self._porteur()
        meme = el is self._ancre
        self._ancre = el
        for x in (*self.elements.values(), *self.groupes.values()):
            x.setChecked(x is el)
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
        """Pilule sur son élément, même pendant qu'un menu se déroule (l'élément bouge, elle le suit)."""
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
        self._tout_replacer()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._pilule is None:
            return
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for g, x in self._r_ouv.items():                 # fil lumineux qui relie un menu à ses pages
            o = max(0.0, min(1.0, x.valeur))
            if o > .02:
                a, z = self.groupes[g].geometry(), self.elements[self.pages_de[g][-1]].geometry()
                haut, bas = a.bottom() + 1.0, z.center().y() + 6.0
                if haut > e.rect().bottom() + 2 or bas < e.rect().top() - 2:
                    continue                             # seule une autre entrée est à redessiner
                f = QLinearGradient(0, haut, 0, max(haut + 1, bas))
                f.setColorAt(0, alpha(t["bleu_vif"], .55 * o))
                f.setColorAt(1, alpha(t["bleu_vif"], .08 * o))
                p.setPen(QPen(QBrush(f), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(a.x() + 25.5, haut), QPointF(a.x() + 25.5, max(haut, bas)))
        r = self._pilule
        if not r.adjusted(-20, -20, 20, 20).intersects(QRectF(e.rect())):
            return
        if self._ancre is not None and getattr(self._ancre, "apparition", 1.0) < 1 and self._k == 1.0:
            p.setOpacity(max(0.0, min(1.0, self._ancre.apparition)))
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
        self.ic = Icone("wifi_off", 36, ton="panne")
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
