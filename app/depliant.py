"""Tuiles et panneaux (1.6, Louis, 22/12/2026 : « trop d'onglets […] trop remplis […] plus des menus déroulants », puis
« je préfère les rectangles qui ressemblent plus à des carrés, je veux pas de lignes »).

- TuileVolet : rectangle presque carré « icône / titre / résumé » ; Mosaique : grille de tuiles.
- Volet : état d'une section (ouverte / fermée). Un clic sur la tuile ouvre son panneau sous la rangée, à la place de
  celui qui y était. Fermé par défaut ; un PROBLÈME l'ouvre tout seul (`signaler`), et le referme à la fin du problème
  si Louis n'y a pas touché. En arrivant sur une page : `par_defaut()`.
- CalquePage : mouvement d'un volet et défilement à la molette, à la fréquence de l'écran. La vraie page prend tout de
  suite sa forme finale ; par-dessus, une image du contenu est coupée à hauteur du volet et sa moitié basse glisse.
  Chaque image ne coûte donc que des copies (rien n'est redessiné ni remis en page pendant le mouvement).
"""
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QPainter, QPen, QPixmap, QRegion, QTransform
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import icones, theme
from .widgets import LabelElide, Verre, alpha, definir_role, definir_ton, melange, texte

DB = QFont.Weight.DemiBold
SEPARATEUR = "  ·  "         # entre les morceaux d'un résumé : une ligne chacun sur une tuile
TONS_TEINTE = ("panne", "attention", "travaux", "gardien", "vide", "reseau")
PIXELS_MAX = 24_000_000       # image du contenu au plus (pages très longues : défilement direct)


def dessiner_chevron(p, centre, angle, couleur):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(centre)
    p.rotate(angle)
    icones.dessiner(p, "chevron", QRectF(-8, -8, 16, 16), couleur)
    p.restore()


class Resume(QWidget):
    """Résumé d'une tuile : « a  ·  b  ·  c » sur trois lignes au plus ; le ton (couleur) va à la première."""
    LIGNES = 3

    def __init__(self, px=13, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        self._texte = ""
        self.lignes = []
        for _ in range(self.LIGNES):
            lab = LabelElide("")
            lab.setFont(theme.police(px))
            definir_role(lab, "discret")
            lab.hide()
            v.addWidget(lab)
            self.lignes.append(lab)

    def text(self):
        return self._texte

    def setText(self, t):
        self._texte = t
        morceaux = [m for m in t.split(SEPARATEUR) if m]
        if len(morceaux) > self.LIGNES:
            morceaux[self.LIGNES - 1:] = [SEPARATEUR.join(morceaux[self.LIGNES - 1:])]
        for i, lab in enumerate(self.lignes):
            m = morceaux[i] if i < len(morceaux) else ""
            if lab.text() != m:
                lab.setText(m)
            lab.setVisible(bool(m))

    def set_ton(self, ton):
        definir_ton(self.lignes[0], ton)


class GrandChiffre(QWidget):
    """Donnée clé d'une tuile (« 140 ms », « 9/9 »), en grand ; la police rétrécit si le texte ne tient pas."""

    def __init__(self, px=26, parent=None):
        super().__init__(parent)
        self.px, self._texte, self.ton = px, "", None
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(px * 1.3))
        self.hide()

    def text(self):
        return self._texte

    def set(self, t, ton=None):
        if (t, ton) != (self._texte, self.ton):
            self._texte, self.ton = t, ton
            self.setVisible(bool(t))
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        px = self.px
        while True:
            p.setFont(theme.police(px, QFont.Weight.Bold))
            if px <= 14 or p.fontMetrics().horizontalAdvance(self._texte) <= self.width():
                break
            px -= 1
        p.setPen(theme.ton(self.ton) if self.ton else theme.courant()["texte"])
        t = p.fontMetrics().elidedText(self._texte, Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, t)
        p.end()


class Points(QWidget):
    """Un petit point de couleur par élément d'un groupe (services, appareils) : l'état se lit sans ouvrir."""
    TAILLE, PAS = 7, 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tons = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.hide()

    def set(self, tons):
        if tons != self.tons:
            self.tons = list(tons)
            self.setVisible(bool(tons))
            self._ajuster()
            self.update()

    def _par_ligne(self):
        return max(1, (self.width() + self.PAS - self.TAILLE) // self.PAS)

    def _ajuster(self):
        self.setFixedHeight(max(1, -(-len(self.tons) // self._par_ligne())) * self.PAS)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajuster()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        n = self._par_ligne()
        for i, ton in enumerate(self.tons):
            p.setBrush(theme.ton(ton))
            p.drawEllipse(QRectF(i % n * self.PAS, i // n * self.PAS + 2, self.TAILLE, self.TAILLE))
        p.end()


class TuileVolet(Verre):
    """Rectangle presque carré : icône en haut, titre et résumé en bas ; un clic ouvre le détail sous sa rangée.
    `gauche` : widget à la place de l'icône ; `titre` : libellé déjà fait ; `droite` : widgets en haut à droite ;
    `bas` : widgets sous le résumé ; `petite` : tuile à plat, dans un panneau."""
    clicked = Signal()
    contenu_change = Signal()             # une ligne de plus ou de moins : la mosaïque revoit la hauteur

    def __init__(self, titre="", icone=None, gauche=None, droite=(), bas=(), petite=False, parent=None):
        self.petite = petite
        self.OMBRE = (0, 0, 0, 0) if petite else Verre.OMBRE
        bord = 14 if petite else 18
        super().__init__(parent, rayon=18 if petite else theme.RAYON, padding=(bord, bord - 2, bord, bord - 2))
        self.cliquable = True
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.ouvert = False
        self.sans_chevron = False         # pendant le mouvement, le calque dessine le chevron qui tourne
        self.titre_panneau = None         # libellé du panneau, tenu à jour avec celui de la tuile
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3 if petite else 4)
        self.icone = None
        if gauche is None and icone:
            from .pages import Icone
            gauche = self.icone = Icone(icone, 30 if petite else 40)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 24, 0)
        h.setSpacing(8)
        if gauche is not None:
            h.addWidget(gauche, 0, Qt.AlignmentFlag.AlignTop)
        h.addStretch(1)
        for w in droite:
            h.addWidget(w, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(h)
        v.addStretch(1)
        self.chiffre = GrandChiffre(18 if petite else 26)
        v.addWidget(self.chiffre)
        self.titre = titre if isinstance(titre, QWidget) else texte(titre, 14 if petite else 15, DB)
        self.titre.setWordWrap(True)
        v.addWidget(self.titre)
        self.resume = Resume(12 if petite else 13)
        v.addWidget(self.resume)
        self.points = Points()
        v.addWidget(self.points)
        for w in bas:
            v.addWidget(w, 0, Qt.AlignmentFlag.AlignLeft)
        self._nommer()

    def _nommer(self):
        self.setAccessibleName(self.titre.text())
        self.setAccessibleDescription(("Ouvert. " if self.ouvert else "Fermé. ") + SEPARATEUR.join(
            x for x in (self.chiffre.text(), self.resume.text()) if x))
        if self.titre_panneau is not None and self.titre_panneau.text() != self.titre.text():
            self.titre_panneau.setText(self.titre.text())

    def set_resume(self, t, ton=None, chiffre=""):
        """`chiffre` : la donnée clé, en grand ; `t` : les lignes sous le titre ; `ton` colore la première des deux."""
        avant = self._forme()
        self.chiffre.set(chiffre, ton)
        if t != self.resume.text():
            self.resume.setText(t)
        self.resume.set_ton(None if chiffre else ton)
        self.definir_teinte(theme.ton(ton) if ton in TONS_TEINTE else None)
        self._nommer()
        if self._forme() != avant:
            self.contenu_change.emit()

    def _forme(self):
        return bool(self.chiffre.text()), sum(1 for x in self.resume.lignes if not x.isHidden())

    def set_ouvert(self, oui):
        self.ouvert = oui
        self._nommer()
        self.update()

    def centre_chevron(self):
        r = QRectF(self.rect())
        o = self.OMBRE
        d = 20 if self.petite else 26
        return QPointF(r.right() - o[2] - d, r.top() + o[1] + d)

    def couleur_chevron(self):
        t = theme.courant()
        return melange(t["discret"], t["texte"], 1.0 if self.ouvert else self._survol)

    def click(self):
        if self.isEnabled():
            self.clicked.emit()

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.click()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and not e.isAutoRepeat():
            self.click()
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.update()

    def corps(self):
        if self.petite:                   # à plat : pas de levée au survol (elle sortirait du widget)
            return QRectF(self.rect()).adjusted(1, 1, -1, -1)
        return super().corps()

    def _dessiner(self, p):
        if not self.petite:
            super()._dessiner(p)
            return
        t = theme.courant()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = t["survol"]
        p.setPen(QPen(t["piste"], 1))
        p.setBrush(alpha(c, min(1.0, c.alphaF() * (.75 + .6 * self._survol_q()))))
        p.drawRoundedRect(self.corps(), self.rayon, self.rayon)
        if self.teinte is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(self.teinte, .12))
            p.drawRoundedRect(self.corps(), self.rayon, self.rayon)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.ouvert or self.hasFocus():
            c = self.teinte if self.teinte is not None and self.ouvert else theme.courant()["bleu"]
            p.setPen(QPen(alpha(c, .85 if self.hasFocus() else .6), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self.corps().adjusted(.8, .8, -.8, -.8), self.rayon, self.rayon)
        if not self.sans_chevron:
            dessiner_chevron(p, self.centre_chevron(), 90 if self.ouvert else 0, self.couleur_chevron())
        p.end()


class PanneauPlat(QWidget):
    """Détail d'une petite tuile, dans un panneau de verre : fond à plat."""

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(t["piste"], 1))
        p.setBrush(t["survol"])
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 18, 18)
        p.end()


class Mosaique(QWidget):
    """Grille de tuiles presque carrées. Le panneau d'une tuile ouverte prend toute la largeur, sous sa rangée.
    `elements` : panneaux (cartes) dans l'ordre ; la tuile d'une carte est `carte.volet.entete`."""

    def __init__(self, mini=196, maxi=236, espace=0, petite=False, parent=None):
        super().__init__(parent)
        if petite:
            mini, maxi, espace = 150, 176, 8
        self.mini, self.maxi, self.petite = mini, maxi, petite
        self.grille = QGridLayout(self)
        self.grille.setContentsMargins(0, 0, 0, 0)
        self.grille.setHorizontalSpacing(espace)
        self.grille.setVerticalSpacing(espace)
        self.grille.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.elements = []
        self._cle = None

    # --- mêmes gestes que GrilleSouple
    def ajouter(self, *cartes):
        for c in cartes:
            c.volet.mosaique = self
            c.volet.entete.contenu_change.connect(self._revoir)
            self.elements.append(c)
        self._placer(force=True)

    def vider(self):
        calque = self.elements[0].volet._calque() if self.elements else None
        if calque is not None:
            calque.terminer()                 # jamais d'animation sur un panneau qu'on retire
        for c in self.elements:
            for w in (c.volet.entete, c):
                self.grille.removeWidget(w)
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.elements = []
        self._cle = None

    def presentes(self):
        return [c for c in self.elements if c.volet.present]

    def tuiles(self):
        return [c.volet.entete for c in self.presentes()]

    def colonnes(self, n):
        """Nombre de colonnes : tuiles entre `mini` et `maxi` de large, le moins de trous possible en fin de grille."""
        e, larg = self.grille.horizontalSpacing(), self.width()
        haut = max(1, (larg + e) // (self.mini + e))
        bas = max(1, min(haut, -(-(larg + e) // (self.maxi + e))))
        return min(range(bas, haut + 1), key=lambda k: ((-n) % k, -k))

    def _placer(self, force=False):
        cartes = self.presentes()
        e, larg = self.grille.horizontalSpacing(), self.width()
        k = self.colonnes(max(1, len(cartes)))
        l = min(self.maxi, max(1, (larg - (k - 1) * e) // k))
        cle = (k, l, [id(c) for c in cartes])
        if cle == self._cle and not force:
            return
        memes = self._cle is not None and self._cle[0] == k and self._cle[2] == cle[2] and not force
        self._cle = cle
        self._hauteurs(l)
        for i in range(self.grille.columnCount()):
            self.grille.setColumnMinimumWidth(i, l if i < k else 0)
            self.grille.setColumnStretch(i, 0)
        self.grille.setColumnStretch(k, 1)
        if memes:
            return
        for c in self.elements:
            self.grille.removeWidget(c.volet.entete)
            self.grille.removeWidget(c)
        for i in range(k):
            self.grille.setColumnMinimumWidth(i, l)
        for i, c in enumerate(cartes):
            r, col = i // k * (k + 1), i % k
            self.grille.addWidget(c.volet.entete, r, col)
            cote = Qt.AlignmentFlag.AlignLeft if c.volet.serre else Qt.AlignmentFlag(0)
            self.grille.addWidget(c, r + 1 + col, 0, 1, k + 1, cote)  # rangées cachées : aucune place prise
            c.volet.entete.show()
        for c in self.elements:
            if not c.volet.present:
                c.volet.entete.hide()
                c.hide()

    def _hauteurs(self, l):
        """Même hauteur pour toute une rangée, celle de sa tuile la plus remplie : pas de vide (Louis, 22/12/2026)."""
        tuiles, k = self.tuiles(), self._cle[0]
        for i in range(0, len(tuiles), k):
            rangee, h = tuiles[i:i + k], 0
            for t in rangee:
                m = t.layout()
                m.invalidate()
                h = max(h, m.totalHeightForWidth(l) if m.hasHeightForWidth() else m.totalSizeHint().height())
            for t in rangee:
                if t.width() != l or t.height() != h or t.minimumHeight() != h:
                    t.setFixedSize(l, h)

    def _revoir(self):
        if self._cle is not None:
            self._hauteurs(self._cle[1])

    def showEvent(self, e):
        super().showEvent(e)
        self._revoir()

    def event(self, e):
        r = super().event(e)
        if e.type() == QEvent.Type.LayoutRequest:
            self._revoir()                        # titre ou points changés dans une tuile
        return r

    def sizeHint(self):
        """Petites tuiles : le panneau se resserre autour d'elles, sauf si un détail est ouvert dessous."""
        s = super().sizeHint()
        cartes = self.presentes()
        if self.petite and cartes:
            e = self.grille.horizontalSpacing()
            ouvert = any(c.volet.ouvert for c in cartes)
            return QSize(4000 if ouvert else len(cartes) * (self.maxi + e) - e, s.height())
        return s

    def rangee(self, volet):
        """Volets de la même rangée de tuiles (sans lui)."""
        cartes = self.presentes()
        i = next((i for i, c in enumerate(cartes) if c.volet is volet), None)
        if i is None or self._cle is None:
            return []
        k = self._cle[0]
        return [c.volet for c in cartes[i // k * k:i // k * k + k] if c.volet is not volet]

    def minimumSizeHint(self):
        # la largeur des tuiles suit celle de la page : elle ne doit pas l'empêcher de rétrécir
        larg = max([self.mini] + [c.minimumSizeHint().width() for c in self.elements if not c.isHidden()])
        return QSize(larg, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer()


class Volet(QObject):
    """Section : `entete` (TuileVolet) + `corps` (panneau caché quand la tuile est fermée)."""

    def __init__(self, proprietaire, entete, corps):
        super().__init__(proprietaire)
        self.entete, self.corps = entete, corps
        self.mosaique = None
        self.serre = False                # panneau pas plus large que son contenu (peu de chose à montrer)
        self.present = True               # False : rien à montrer, la tuile disparaît (`montrer`)
        self.ouvert = False
        self.probleme = False
        self.auto = False                 # ouvert par un problème (pas par Louis)
        corps.hide()
        entete.clicked.connect(self.clic)

    def _calque(self):
        w = self.corps.parentWidget()
        while w is not None and not hasattr(w, "calque"):
            w = w.parentWidget()
        return w.calque if w is not None else None

    def montrer(self, oui):
        """La tuile existe ou non (à la place de carte.setVisible, qui ouvrirait le panneau)."""
        oui = bool(oui)
        if oui == self.present:
            return
        self.present = oui
        if not oui and self.ouvert:
            self.appliquer(False)
        elif oui and self.probleme and self.auto and not self.ouvert:
            self.appliquer(True)              # problème signalé avant que la tuile existe
        if self.mosaique is not None:
            self.mosaique._placer(force=True)

    def appliquer(self, oui):
        """Forme finale, sans animation."""
        self.ouvert = oui
        self.corps.setVisible(oui and self.present)
        self.entete.set_ouvert(oui)

    def basculer(self, oui, animer=True, seul=False):
        """`seul` : ferme le panneau déjà ouvert sous la même rangée (le nouveau prend sa place)."""
        if oui == self.ouvert or (oui and not self.present):
            return
        remplaces = [v for v in self.mosaique.rangee(self) if v.ouvert] if oui and seul and self.mosaique else []
        c = self._calque() if animer and self.entete.isVisible() else None
        if c is None or not c.basculer(self, oui, remplaces):
            for v in remplaces:
                v.auto = False
                v.appliquer(False)
            self.appliquer(oui)

    def clic(self):
        self.auto = False
        self.basculer(not self.ouvert, seul=True)

    def ouvrir(self):
        """Ouverture demandée par l'appli ou par Louis : elle reste ouverte."""
        self.auto = False
        self.basculer(True, seul=True)

    def signaler(self, probleme):
        probleme = bool(probleme)
        if probleme == self.probleme:
            return
        self.probleme = probleme
        if probleme and not self.ouvert:
            self.auto = True                  # tuile absente : `montrer` l'ouvrira
            self.basculer(True)
        elif not probleme and self.auto:
            self.auto = False
            self.basculer(False)

    def par_defaut(self):
        self.auto = self.probleme
        if self.ouvert != self.probleme:
            self.appliquer(self.probleme)


def rendre_repliable(carte, titre, icone=None, gauche=None, droite=(), bas=()):
    """Fait d'une carte Verre déjà remplie le panneau d'une tuile (`carte.volet.entete`), à poser dans une Mosaique.
    Les attributs de la carte (y compris ses mises en page gardées) restent valables."""
    carte.avec_survol = False
    carte.setAttribute(Qt.WidgetAttribute.WA_Hover, False)
    corps = QWidget()
    corps.setLayout(carte.layout())       # Qt déplace la mise en page ET ses widgets
    v = QVBoxLayout(carte)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(10)
    tuile = TuileVolet(titre, icone, gauche, droite, bas)
    tuile.titre_panneau = texte(tuile.titre.text(), 15, DB)
    v.addWidget(tuile.titre_panneau)
    v.addWidget(corps)
    carte.volet = Volet(carte, tuile, carte)
    return carte.volet


class CalquePage(QWidget):
    """Calque opaque posé sur la zone visible d'une page pendant un mouvement (volet ou molette)."""
    RAIDEUR = 300.0
    AMORTI = 34.6                 # 2·√raideur : aucun rebond

    def __init__(self, page):
        super().__init__(page.viewport())
        from .anim import Ressort
        self.page = page
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.genre = None         # None | "volet" | "molette"
        self.volet = None
        self.image = self.fond = None
        self.haut_image = 0       # ordonnée (contenu) du haut de l'image
        self.coupe = 0            # ordonnée (contenu déplié) du haut du volet
        self.H = 0                # hauteur du volet déplié
        self.s0 = self.s1 = 0.0   # défilement au départ / à l'arrivée d'un volet
        self.k0 = 0.0
        self.s = 0.0
        self.d = 1.0
        self._pose = False
        self.r = Ressort(self, 0.0, self.RAIDEUR, self.AMORTI, quand=self._pas, fini=self.terminer)
        page.verticalScrollBar().valueChanged.connect(self._barre)
        page.viewport().installEventFilter(self)
        self.hide()

    @property
    def en_cours(self):
        return self.genre is not None

    # -------------------------------------------------------------- images
    def _remettre_en_page(self):
        """Mise en page finale tout de suite (sinon Qt l'attend à la prochaine boucle d'événements)."""
        c = self.page.contenu
        for _ in range(5):
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        c.layout().activate()

    def _preparer(self, y0, y1):
        c = self.page.contenu
        self.d = d = self.devicePixelRatioF()
        y0, y1 = max(0, int(y0)), min(c.height(), int(y1) + 1)
        if y1 <= y0 or c.width() * (y1 - y0) * d * d > PIXELS_MAX:
            return False
        self._faire_fond()
        im = QPixmap(round(c.width() * d), round((y1 - y0) * d))
        im.setDevicePixelRatio(d)
        im.fill(Qt.GlobalColor.transparent)
        p = QPainter(im)
        c.render(p, QPoint(0, 0), QRegion(0, y0, c.width(), y1 - y0), QWidget.RenderFlag.DrawChildren)
        p.end()
        im.setDevicePixelRatio(1.0)
        self.image, self.haut_image = im, y0
        return True

    def _faire_fond(self):
        vp, d = self.page.viewport(), self.d
        from .anim import _dessiner_fond_sous
        self.fond = QPixmap(round(vp.width() * d), round(vp.height() * d))
        self.fond.setDevicePixelRatio(d)
        p = QPainter(self.fond)
        _dessiner_fond_sous(p, vp)
        p.end()
        self.fond.setDevicePixelRatio(1.0)

    def _montrer(self):
        vp = self.page.viewport()
        if self.fond is None or self.fond.width() != round(vp.width() * self.d):
            self._faire_fond()                # la barre de défilement vient d'apparaître ou de disparaître
        self.setGeometry(vp.rect())
        self.page.contenu.setUpdatesEnabled(False)
        self.show()
        self.raise_()

    # -------------------------------------------------------------- volet
    def basculer(self, volet, oui, remplaces=()):
        """Lance le mouvement ; False si la page n'est pas affichée (le volet prend alors sa forme finale)."""
        page, c = self.page, self.page.contenu
        if not page.isVisible() or not page.updatesEnabled() or not c.isAncestorOf(volet.corps):
            self.terminer()
            return False
        barre = page.verticalScrollBar()
        vh = page.viewport().height()
        demi_tour = self.genre == "volet" and self.volet is volet
        s = self.s if self.en_cours else float(barre.value())
        if not demi_tour:
            self.terminer()
            volet.entete.sans_chevron = True
            if not oui:
                self.coupe, self.H = volet.corps.mapTo(c, QPoint(0, 0)).y(), volet.corps.height()
                ok = self._preparer(s - self.H, s + vh + self.H)
        self._pose = True
        place = 0                             # hauteur déjà ouverte sous la rangée : le nouveau panneau en part
        try:
            for v in remplaces:
                place += v.corps.height()
                v.auto = False
                v.appliquer(False)
            volet.appliquer(oui)
            self._remettre_en_page()
            if oui and not demi_tour:
                self.coupe, self.H = volet.corps.mapTo(c, QPoint(0, 0)).y(), volet.corps.height()
            s1 = min(s, barre.maximum())
            if oui:
                # volet plus bas que la fenêtre : la page monte juste assez, sans jamais cacher sa tuile
                trop = self.coupe + self.H + 20 - (s1 + vh)
                entete = volet.entete.mapTo(c, QPoint(0, 0)).y() - 16
                if trop > 0:
                    s1 = max(s1, min(s1 + trop, entete, barre.maximum()))
            barre.setValue(round(s1))
            s1 = float(barre.value())
            if oui and not demi_tour:
                ok = self._preparer(min(s, s1), max(s, s1) + vh + self.H)
        finally:
            self._pose = False
        if demi_tour and self.image is None:  # mouvement arrêté entre-temps : la page est déjà à sa forme finale
            self.terminer()
            volet.entete.sans_chevron = False
            self.hide()
            c.setUpdatesEnabled(True)
            return True
        if not demi_tour and (not ok or self.H <= 0):
            volet.entete.sans_chevron = False
            self.image = self.fond = None
            return True                       # déjà à sa forme finale
        if not demi_tour:
            self.r.poser(min(1.0, place / self.H) if oui else 1.0)
        self.genre, self.volet = "volet", volet
        self.s, self.s0, self.s1, self.k0 = s, s, s1, self.r.valeur
        self._montrer()
        self.r.vers(1.0 if oui else 0.0)
        self.update()
        return True

    # -------------------------------------------------------------- molette
    def defiler(self, dy):
        page = self.page
        barre = page.verticalScrollBar()
        if barre.maximum() <= 0:
            return False
        if self.genre == "volet":
            self.terminer()
        if self.genre is None:
            self.s = float(barre.value())
            if self.s + dy < 0 and self.s <= 0 or self.s + dy > barre.maximum() and self.s >= barre.maximum():
                return True
            if not page.updatesEnabled() or not self._preparer(0, page.contenu.height()):
                barre.setValue(round(self.s + dy))
                return True
            self.genre = "molette"
            self.r.poser(self.s)
            self.genre = "molette"
            self._montrer()
        self.r.vers(max(0.0, min(float(barre.maximum()), self.r.cible + dy)))
        return True

    # -------------------------------------------------------------- mouvement
    def _pas(self, v):
        if self.genre == "volet":
            reste = self.r.cible - self.k0
            k = (v - self.k0) / reste if abs(reste) > 1e-6 else 1.0
            self.s = self.s0 + (self.s1 - self.s0) * max(0.0, min(1.0, k))
        elif self.genre == "molette":
            self.s = v
            if abs(v - self.r.cible) < .4 and abs(self.r.vitesse) < 20:      # moins d'un pixel : fini
                self.r.valeur, self.r.vitesse = self.r.cible, 0.0
                self.s = self.r.cible
            self._poser_barre(self.s)
        else:
            return
        self.update()

    def _poser_barre(self, s):
        self._pose = True
        try:
            self.page.verticalScrollBar().setValue(round(s))
        finally:
            self._pose = False

    def _barre(self, _v):
        if self.en_cours and not self._pose:  # barre tirée à la main, page déplacée par l'appli
            self.terminer()

    def eventFilter(self, obj, ev):
        # 1.7 (Louis : « double clic en boucle sur une bulle, tout disparaît ») : pendant `basculer`, la barre de
        # défilement qui apparaît ou disparaît change la largeur ; s'arrêter là jetait l'image d'un volet qui repart.
        if self.en_cours and (ev.type() == QEvent.Type.Hide or ev.type() == QEvent.Type.Resize and not self._pose):
            self.terminer()
        return False

    def terminer(self):
        if self.genre is None:
            return
        self.genre = None
        volet, self.volet = self.volet, None
        self.r.cible = self.r.valeur          # arrêt au prochain pas (s'il tourne encore)
        self.r.vitesse = 0.0
        if volet is not None:
            volet.entete.sans_chevron = False
        self.image = self.fond = None
        self.hide()
        self.page.contenu.setUpdatesEnabled(True)

    def paintEvent(self, e):
        p = QPainter(self)
        if self.image is None:
            from .anim import _dessiner_fond_sous
            _dessiner_fond_sous(p, self.page.viewport())
            p.end()
            return
        d = self.d
        p.setWorldTransform(QTransform.fromScale(1 / d, 1 / d))         # pixels réels : copies sans mise à l'échelle
        p.drawPixmap(0, 0, self.fond)
        W, haut = self.image.width(), round(self.haut_image * d)
        s = round(self.s * d)
        if self.genre != "volet":
            p.drawPixmap(0, haut - s, self.image)
            p.end()
            return
        k = max(0.0, min(1.0, self.r.valeur))
        coupe = round((self.coupe + self.H * k) * d)                    # contenu montré au-dessus de la coupe
        bas = round((self.coupe + self.H) * d)
        n = coupe - haut
        if n > 0:
            p.drawPixmap(0, haut - s, self.image, 0, 0, W, n)
        reste = self.image.height() - (bas - haut)
        if reste > 0:
            y = max(0, bas - haut)
            p.drawPixmap(0, coupe - s + (y - (bas - haut)), self.image, 0, y, W, self.image.height() - y)
        # chevron qui tourne avec le volet
        en = self.volet.entete
        o = en.mapTo(self.page.contenu, QPoint(0, 0))
        p.setWorldTransform(QTransform())
        c = en.centre_chevron()
        dessiner_chevron(p, QPointF(o.x() + c.x(), o.y() + c.y() - self.s), 90 * k, en.couleur_chevron())
        p.end()
