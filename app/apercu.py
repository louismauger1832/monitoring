"""J8 (lot 4) : aperçu des images et des PDF du cloud, sans quitter l'appli.

- Panneau de verre posé sur la fenêtre (voile + carte) ; Échap ou clic dehors : fermer ; ← / → : fichier précédent /
  suivant du dossier ; molette : zoom de l'image (autour du curseur, ressort), glisser : déplacer, double-clic :
  ajusté ↔ 100 % ; PDF : pages qui défilent (molette, ↑ ↓, Page préc. / suiv.).
- Téléchargement et décodage dans un fil (la fenêtre ne gèle jamais), plafond 30 Mo : au-delà, « Ouvrir avec l'appli
  Windows » (téléchargé dans Téléchargements\\Monitoring puis ouvert par Windows).
- Cache local dans le dossier de config (%APPDATA%\\Monitoring\\cache_apercu), vidé à la fermeture de l'aperçu, à
  l'ouverture de la page Cloud et à la sortie de l'appli ; jamais ailleurs.
- PDF : pypdfium2 (moteur PDF de Chrome, ~3 Mo ; QtPdf n'est pas dans PySide6-Essentials, il faudrait
  PySide6-Addons, plus de 200 Mo). Sans pypdfium2 : message et bouton « Ouvrir avec l'appli Windows ».
"""
import threading

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import config, theme
from .anim import Ressort
from .widgets import Barre, Bouton, BoutonRond, LabelElide, Verre, alpha, anim_valeur, definir_role, texte, DOUX

B = QFont.Weight.Bold
EXT_IMAGES = {"png", "jpg", "jpeg", "webp", "gif", "bmp"}
EXT_PDF = {"pdf"}
PLAFOND = 30 * 1024 * 1024          # au-delà : « Ouvrir avec l'appli Windows »
PAGES_PDF_MAX = 20                  # pages affichées au plus (le reste : appli Windows) ; J8 correcteur : 60 → 20
#   (60 pages à 1350 px ≈ 600 Mo de RAM ; 20 pages ≈ 200 Mo au pire, mesuré par test_apercu.test_pdf_60_pages_memoire)
_verrou_pdf = threading.Lock()      # pdfium n'est pas fait pour plusieurs fils à la fois


def genre(element):
    """'image', 'pdf' ou None d'après l'extension (dossiers : None)."""
    if element is None or getattr(element, "dossier", False):
        return None
    ext = element.nom.rsplit(".", 1)[-1].lower() if "." in element.nom else ""
    return "image" if ext in EXT_IMAGES else "pdf" if ext in EXT_PDF else None


def dossier_cache():
    return config.dossier() / "cache_apercu"


def vider_cache():
    """Efface les fichiers du cache d'aperçu (et seulement eux : dossier de config / cache_apercu)."""
    d = dossier_cache()
    if not d.is_dir() or d.parent != config.dossier():
        return
    for f in d.iterdir():
        try:
            if f.is_file():
                f.unlink()
        except OSError:
            pass                    # fichier encore ouvert (Windows) : il partira la prochaine fois


def pdf_disponible():
    try:
        import pypdfium2  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _nom_sur(nom):
    return "".join(c if c.isalnum() or c in "._- " else "_" for c in nom)[-80:] or "fichier"


def lire_image(chemin):
    """QImage d'un fichier (orientation EXIF appliquée) ; GIF : première image."""
    r = QImageReader(str(chemin))
    r.setAutoTransform(True)
    img = r.read()
    if img.isNull():
        raise ValueError(r.errorString() or "image illisible")
    return img


def pages_pdf(chemin, largeur_px, rendue):
    """Rend les pages (largeur `largeur_px` pixels réels) et appelle rendue(i, QImage, nb) pour chacune ; s'arrête si
    rendue renvoie False. Dans un fil."""
    import pypdfium2 as pdfium
    with _verrou_pdf:
        doc = pdfium.PdfDocument(str(chemin))
        try:
            nb = len(doc)
            for i in range(min(nb, PAGES_PDF_MAX)):
                page = doc[i]
                try:
                    largeur_pt = page.get_width() or 595.0
                    bm = page.render(scale=max(.2, min(4.0, largeur_px / largeur_pt)), prefer_bgrx=True)
                    try:
                        # BGRX en mémoire = QImage.Format_RGB32 (petit-boutiste, Windows / Linux x86)
                        img = QImage(bm.buffer, bm.width, bm.height, bm.stride, QImage.Format.Format_RGB32).copy()
                    finally:
                        bm.close()
                finally:
                    page.close()
                if rendue(i, img, nb) is False:
                    return
        finally:
            doc.close()


# ---------------------------------------------------------------------------------------------- vues
class VueImage(QWidget):
    """Image ajustée à la vue ; molette = zoom autour du curseur (ressort), glisser = déplacer, double-clic = ajusté ↔
    100 %. Lissage seulement à l'arrêt (pendant le zoom : image posée au plus proche, rapide)."""
    zoom_change = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.pm = None
        self.centre = QPointF(0, 0)        # point de l'image au centre de la vue (pixels de l'image)
        self._z = Ressort(self, 1.0, 320, 32, quand=self._maj)
        self._ancre = None                  # (point de la vue, point de l'image) gardé fixe pendant le zoom
        self._glisse = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def montrer(self, img):
        self.pm = QPixmap.fromImage(img)
        self.centre = QPointF(self.pm.width() / 2, self.pm.height() / 2)
        self._ancre = None
        self._z.poser(self.ajuste())
        self.update()

    def vider(self):
        self.pm = None
        self.update()

    def ajuste(self):
        if self.pm is None or self.pm.isNull():
            return 1.0
        dpr = self.devicePixelRatioF()
        w, h = self.pm.width() / dpr, self.pm.height() / dpr          # 100 % = 1 pixel de l'image par pixel réel
        return min(1.0, (self.width() - 24) / max(1, w), (self.height() - 24) / max(1, h))

    @property
    def zoom(self):
        return self._z.valeur

    def _maj(self, v):
        if self._ancre is not None and self.pm is not None:
            vue, img = self._ancre
            echelle = v / self.devicePixelRatioF()
            c = QPointF(self.width() / 2, self.height() / 2)
            self.centre = img - (vue - c) / echelle
        self.zoom_change.emit(v)
        self.update()

    def zoomer(self, facteur, autour=None):
        if self.pm is None:
            return
        autour = QPointF(self.width() / 2, self.height() / 2) if autour is None else QPointF(autour)
        self._ancre = (autour, self._vers_image(autour))
        mini, maxi = min(.05, self.ajuste()), 8.0
        self._z.vers(max(mini, min(maxi, self._z.cible * facteur)))

    def _vers_image(self, pt):
        echelle = self._z.valeur / self.devicePixelRatioF()
        c = QPointF(self.width() / 2, self.height() / 2)
        return self.centre + (QPointF(pt) - c) / echelle

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.pm is not None and not self._z._actif and self._ancre is None:
            self._z.poser(self.ajuste())                   # encore « ajusté » : suit la taille de la fenêtre

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if d:
            self.zoomer(1.2 ** (d / 120), e.position())
        e.accept()

    def mouseDoubleClickEvent(self, e):
        if self.pm is None:
            return
        cible = 1.0 if abs(self._z.cible - self.ajuste()) < 1e-3 else self.ajuste()
        self.zoomer(cible / max(1e-6, self._z.cible), e.position())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._glisse = (e.position(), QPointF(self.centre))
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        e.accept()

    def mouseMoveEvent(self, e):
        if self._glisse is not None:
            depart, centre = self._glisse
            self._ancre = None
            self.centre = centre - (e.position() - depart) / (self._z.valeur / self.devicePixelRatioF())
            self.update()

    def mouseReleaseEvent(self, e):
        self._glisse = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def paintEvent(self, e):
        if self.pm is None:
            return
        p = QPainter(self)
        if not self._z._actif and self._glisse is None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)        # net à l'arrêt seulement
        echelle = self._z.valeur / self.devicePixelRatioF()
        c = QPointF(self.width() / 2, self.height() / 2)
        coin = c - self.centre * echelle
        p.drawPixmap(QRectF(coin.x(), coin.y(), self.pm.width() * echelle, self.pm.height() * echelle), self.pm,
                     QRectF(self.pm.rect()))
        p.end()


class VuePdf(QScrollArea):
    """Pages du PDF les unes sous les autres (feuilles blanches à coins arrondis), qui défilent."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False)
        self.contenu = QWidget()
        self.contenu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.col = QVBoxLayout(self.contenu)
        self.col.setContentsMargins(8, 4, 8, 18)
        self.col.setSpacing(14)
        self.col.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.setWidget(self.contenu)
        self.pages = []

    def vider(self):
        for w in self.pages:
            w.deleteLater()
        self.pages = []
        self.verticalScrollBar().setValue(0)

    def ajouter(self, img):
        lab = QLabel()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        lab.setPixmap(pm)
        lab.setFixedSize(QSize(round(pm.width() / pm.devicePixelRatio()), round(pm.height() / pm.devicePixelRatio())))
        self.col.addWidget(lab, 0, Qt.AlignmentFlag.AlignHCenter)
        self.pages.append(lab)


# ---------------------------------------------------------------------------------------------- panneau
class Apercu(QWidget):
    """Aperçu posé sur la fenêtre. `ouvrir(page_cloud, elements, index)` : elements = fichiers affichables du dossier."""
    _pret = Signal(int, object, str)            # (jeton, QImage | chemin du PDF, erreur)
    _page = Signal(int, int, object, int)       # (jeton, numéro, QImage, nombre de pages)
    _avance = Signal(int, int, int)             # (jeton, fait, total)

    def __init__(self, fenetre):
        super().__init__(fenetre)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self.page_cloud = None
        self.elements, self.index = [], 0
        self._jeton = 0
        self._k = 0.0
        self._pret.connect(self._fichier_pret)
        self._page.connect(self._page_rendue)
        self._avance.connect(self._progression)

        self.carte = Verre(self, padding=(0, 0, 0, 0), survol=False)
        v = QVBoxLayout(self.carte)
        o = Verre.OMBRE
        v.setContentsMargins(o[0] + 20, o[1] + 14, o[2] + 20, o[3] + 16)
        v.setSpacing(10)
        self.b_prec = BoutonRond("retour", 36, "Fichier précédent (←)")
        self.b_suiv = BoutonRond("fleche", 36, "Fichier suivant (→)")
        self.b_prec.clicked.connect(lambda: self.aller(-1))
        self.b_suiv.clicked.connect(lambda: self.aller(1))
        self.l_nom = LabelElide("")
        self.l_nom.setFont(theme.police(16, B))
        definir_role(self.l_nom, "texte")
        self.l_info = texte("", 12.5, role="discret")
        bloc = QVBoxLayout()
        bloc.setSpacing(1)
        bloc.addWidget(self.l_nom)
        bloc.addWidget(self.l_info)
        self.b_windows = Bouton("Ouvrir avec l'appli Windows", "normal", "lien", petit=True)
        self.b_windows.clicked.connect(self._ouvrir_windows)
        self.b_fermer = BoutonRond("croix", 36, "Fermer (Échap)")
        self.b_fermer.clicked.connect(self.fermer)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(self.b_prec)
        h.addWidget(self.b_suiv)
        h.addSpacing(4)
        h.addLayout(bloc, 1)
        h.addWidget(self.b_windows)
        h.addWidget(self.b_fermer)
        v.addLayout(h)
        self.pile = QStackedWidget()
        # message (chargement, trop gros, erreur)
        self.v_msg = QWidget()
        vm = QVBoxLayout(self.v_msg)
        vm.addStretch(1)
        self.l_msg = texte("", 15, role="discret", retour=True)
        self.l_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.barre = Barre(seuils=(2.0, 2.0))            # barre de progression : jamais orange / rouge
        self.barre.setFixedWidth(280)
        vm.addWidget(self.l_msg)
        vm.addSpacing(8)
        vm.addWidget(self.barre, 0, Qt.AlignmentFlag.AlignHCenter)
        vm.addStretch(1)
        self.v_image = VueImage()
        self.v_image.zoom_change.connect(self._zoom_affiche)
        self.v_pdf = VuePdf()
        for w in (self.v_msg, self.v_image, self.v_pdf):
            self.pile.addWidget(w)
        v.addWidget(self.pile, 1)
        self.hide()
        app = QApplication.instance()
        if app is not None and not getattr(app, "_apercu_nettoyage", False):
            app._apercu_nettoyage = True
            app.aboutToQuit.connect(vider_cache)          # sortie de l'appli : cache vidé

    # -------------------------------------------------------------- ouverture / navigation
    def ouvrir(self, page_cloud, elements, index):
        self.page_cloud = page_cloud
        self.elements, self.index = list(elements), index
        self.setGeometry(self.parentWidget().rect())
        self._placer()
        self.raise_()
        self.show()
        self.setFocus()
        if self._k < 1.0:
            anim_valeur(self, self._k, 1.0, 260, DOUX, self._voile)
        self._charger()

    def aller(self, sens):
        if len(self.elements) < 2:
            return
        self.index = (self.index + sens) % len(self.elements)
        self._charger()

    @property
    def element(self):
        return self.elements[self.index] if self.elements else None

    def fermer(self):
        self._jeton += 1                         # téléchargement / rendu en cours : abandonnés
        self.hide()
        self._k = 0.0
        self.v_image.vider()
        self.v_pdf.vider()
        vider_cache()
        if self.page_cloud is not None:
            try:
                self.page_cloud.liste.setFocus()
            except RuntimeError:
                pass

    def _ouvrir_windows(self):
        e = self.element
        if e is not None and self.page_cloud is not None:
            self.page_cloud._telecharger([e], ouvrir=True)
            self.l_info.setText(self.l_info.text().split("  ·  Téléchargement")[0] + "  ·  Téléchargement pour Windows…")

    # -------------------------------------------------------------- chargement (fil)
    def _charger(self):
        from .cloud import taille_lisible
        e = self.element
        if e is None:
            return
        self._jeton += 1
        jeton = self._jeton
        g = genre(e)
        self.l_nom.setText(e.nom)
        n = len(self.elements)
        self.l_info.setText(("Image" if g == "image" else "PDF") + (f"  ·  {taille_lisible(e.taille)}" if e.taille else "")
                            + (f"  ·  {self.index + 1} / {n}" if n > 1 else ""))
        self._info_base = self.l_info.text()
        self.b_prec.setEnabled(n > 1)
        self.b_suiv.setEnabled(n > 1)
        self.v_image.vider()
        self.v_pdf.vider()
        if (e.taille or 0) > PLAFOND:
            self._message(f"Fichier trop gros pour l'aperçu ({taille_lisible(e.taille)}, plafond 30 Mo).\n"
                          "Utilise « Ouvrir avec l'appli Windows ».")
            return
        if g == "pdf" and not pdf_disponible():
            self._message("Aperçu PDF indisponible sur ce PC (module pypdfium2 absent).\n"
                          "Utilise « Ouvrir avec l'appli Windows ».")
            return
        client = getattr(self.page_cloud, "client", None)
        if client is None:
            self._message("Pas connecté au cloud.")
            return
        self._message("Chargement…", barre=True)
        d = dossier_cache()
        self.carte.layout().activate()
        largeur = round(min(900, max(360, self.pile.width() - 60)) * self.devicePixelRatioF())   # sans débord

        def annule():
            return jeton != self._jeton

        def progression(fait, total):
            if fait > PLAFOND:
                raise _TropGros()
            self._avance.emit(jeton, fait, total or 0)

        def travail():
            try:
                d.mkdir(parents=True, exist_ok=True)
                dest = d / f"{jeton}_{_nom_sur(e.nom)}"
                client.telecharger(e.chemin, str(dest), progression=progression, annule=annule)
                if annule():
                    return
                if g == "image":
                    self._pret.emit(jeton, lire_image(dest), "")
                else:
                    self._pret.emit(jeton, str(dest), "")
                    pages_pdf(dest, largeur, lambda i, img, nb: (not annule()) and (self._page.emit(jeton, i, img, nb)
                                                                                    or True))
            except _TropGros:
                self._pret.emit(jeton, None, "trop")
            except Exception as x:  # noqa: BLE001  ErreurCloud, image ou PDF illisible, disque
                if not annule():
                    self._pret.emit(jeton, None, str(x) or type(x).__name__)
        threading.Thread(target=travail, daemon=True).start()

    def _progression(self, jeton, fait, total):
        if jeton == self._jeton and total:
            self.barre.set(min(1.0, fait / total))

    def _fichier_pret(self, jeton, donnee, erreur):
        if jeton != self._jeton:
            return
        if erreur == "trop":
            self._message("Fichier trop gros pour l'aperçu (plus de 30 Mo).\nUtilise « Ouvrir avec l'appli Windows ».")
            return
        if erreur:
            self._message(f"Aperçu impossible : {erreur}\nUtilise « Ouvrir avec l'appli Windows ».")
            return
        if isinstance(donnee, QImage):
            self.pile.setCurrentWidget(self.v_image)
            self.v_image.montrer(donnee)
            self.l_info.setText(self._info_base + f"  ·  {donnee.width()} × {donnee.height()}")
            self._info_base = self.l_info.text()
            self._zoom_affiche(self.v_image.zoom)
        else:
            self._message("Rendu des pages…", barre=False)

    def _page_rendue(self, jeton, i, img, nb):
        if jeton != self._jeton:
            return
        if self.pile.currentWidget() is not self.v_pdf:
            self.pile.setCurrentWidget(self.v_pdf)
        self.v_pdf.ajouter(img)
        txt = f"  ·  {nb} page{'s' if nb > 1 else ''}"
        if nb > PAGES_PDF_MAX:
            txt += f" ({PAGES_PDF_MAX} premières ici)"
        self.l_info.setText(self._info_base + txt)

    def _zoom_affiche(self, z):
        if self.pile.currentWidget() is self.v_image:
            self.l_info.setText(self._info_base + f"  ·  {z * 100:.0f} %")

    def _message(self, txt, barre=False):
        self.l_msg.setText(txt)
        self.barre.setVisible(barre)
        if barre:
            self.barre.set(0.0)
        self.pile.setCurrentWidget(self.v_msg)

    # -------------------------------------------------------------- disposition, clavier, souris, dessin
    def _placer(self):
        m = 36 if self.width() >= 1100 else 18
        self.carte.setGeometry(m, m, self.width() - 2 * m, self.height() - 2 * m)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer()

    def _voile(self, v):
        self._k = float(v)
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.fermer()
        elif k == Qt.Key.Key_Left:
            self.aller(-1)
        elif k == Qt.Key.Key_Right:
            self.aller(1)
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.v_image.zoomer(1.25)
        elif k == Qt.Key.Key_Minus:
            self.v_image.zoomer(.8)
        elif k in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home,
                   Qt.Key.Key_End) and self.pile.currentWidget() is self.v_pdf:
            sb = self.v_pdf.verticalScrollBar()
            pas = {Qt.Key.Key_Up: -sb.singleStep() * 3, Qt.Key.Key_Down: sb.singleStep() * 3,
                   Qt.Key.Key_PageUp: -sb.pageStep(), Qt.Key.Key_PageDown: sb.pageStep(),
                   Qt.Key.Key_Home: -sb.maximum(), Qt.Key.Key_End: sb.maximum()}[k]
            sb.setValue(sb.value() + pas)
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if not self.carte.geometry().contains(e.position().toPoint()):
            self.fermer()

    def wheelEvent(self, e):
        e.accept()                                # la page du dessous ne défile pas

    def paintEvent(self, e):
        t = theme.courant()
        sombre = QColor(t["fond"]).lightnessF() < .5
        p = QPainter(self)
        voile = alpha(QColor("#02040c") if sombre else t["texte"], (.62 if sombre else .32) * self._k)
        p.fillRect(self.rect(), voile)
        # fond presque opaque sous le verre : l'image ou le PDF se lit sans les cartes du dessous
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.carte.corps().translated(self.carte.pos().x(), self.carte.pos().y())
        fond = alpha(QColor("#070b1d") if sombre else t["fond"], .93 * self._k)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fond)
        p.drawRoundedRect(r, theme.RAYON, theme.RAYON)
        p.end()


class _TropGros(Exception):
    pass


def ouvrir(page_cloud, element):
    """Ouvre l'aperçu de `element` (et des autres fichiers affichables du même dossier) sur la fenêtre."""
    fen = page_cloud.window()
    ap = getattr(fen, "_apercu", None)
    if ap is None:
        ap = fen._apercu = Apercu(fen)
    elements = [x for x in getattr(page_cloud, "_elements", []) if genre(x)]
    if element not in elements:
        elements = [element]
    ap.ouvrir(page_cloud, elements, elements.index(element))
    return ap

