"""Page Paramètres (J8, lot 3, demande de Louis du 03/12/2026).

« on ajoutera un menu paramètre avec ces paramètres décochés par défaut [résumé du matin, raccourci clavier global,
mode compact], on complètera avec les autres paramètres déjà accessibles en coché par défaut dedans » ;
« Dans les paramètres je veux que les réglages soient triés dans des sections. Je veux une section thème où tu créeras
le même motif, mêmes anims, tout pareil mais avec différentes couleurs. Couleurs modernes assez pâles. »

Sections : Général / Démarrage · Alertes · Apparence & thème · Mise à jour · Fonctions en option · Admin / Sécurité ·
À propos. Tout est enregistré dans config.json (config.DEFAUTS) ; le menu de l'icône près de l'horloge
(zone_notif.ZoneNotif) et cette page restent d'accord dans les deux sens par le « bus » des réglages (`regler`).
Les fonctions en option (résumé du matin, Ctrl+Alt+M, mode compact) sont pilotées par `Options`, créée avec la page
(donc au démarrage de l'appli, même si la page n'est jamais ouverte).
"""
from PySide6.QtCore import QObject, QPointF, QRectF, QSize, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import VERSION, config, icones, theme
from .depliant import Mosaique
from .pages import Page
from .widgets import Bouton, GrilleSouple, Verre, alpha, etiquette, melange, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold

# réglages simples (une case = une clé de config.json) ; « demarrage » = registre Windows (état réel)
CASES = ("garder_ouvert", "alertes", "alerte_disque", "alerte_temperature", "alerte_ram", "alerte_sauvegarde",
         "alerte_ssh", "alerte_majsys", "alerte_disque_sante",          # v0.8 (J9 lot A)
         "alerte_certificat",                                           # v0.9 (J10 lot D)
         "alerte_supervision",                                          # v0.9 (J10 lot F)
         "fond_anime", "fond_souris",                                   # v0.9 (J10 lot G)
         "forme_3d",                                                    # J10 lot L
         "lueur_souris",                                                # lot N (06/12/2026)
         "maj_auto", "resume_matin", "raccourci", "compact")
INTENSITES = ("doux", "normal", "vif")    # v0.9.1 (J10 lot H) : « fond_intensite » (Segments Doux / Normal / Vif)
SOUS_ALERTES = ("alerte_disque", "alerte_temperature", "alerte_ram", "alerte_sauvegarde",
                "alerte_ssh", "alerte_majsys", "alerte_disque_sante", "alerte_certificat",
                "alerte_supervision")


# ---------------------------------------------------------------------------------------------- bus des réglages
class Bus(QObject):
    change = Signal(str, object)          # (clé, nouvelle valeur) : page, menu de l'icône et options s'y alignent


def bus(fenetre):
    b = getattr(fenetre, "_bus_reglages", None)
    if b is None:
        b = Bus(fenetre)
        fenetre._bus_reglages = b
    return b


def regler(fenetre, cle, valeur):
    """Change un réglage, l'enregistre dans config.json et prévient tout le monde. Rend la valeur retenue."""
    if cle == "demarrage":
        from .zone_notif import demarrage_actif, regler_demarrage
        regler_demarrage(bool(valeur))
        valeur = demarrage_actif()                       # l'état réel du registre fait foi
    else:
        valeur = bool(valeur) if cle in CASES else valeur
        if fenetre.conf.get(cle) == valeur:
            return valeur
        fenetre.conf[cle] = valeur
        try:
            config.ecrire(fenetre.conf)
        except OSError:
            pass
    bus(fenetre).change.emit(cle, valeur)
    return valeur


# ---------------------------------------------------------------------------------------------- interrupteur à ressort
class Bascule(QAbstractButton):
    """Interrupteur pilule : la bille rejoint sa place par un ressort (léger rebond), la piste se colore avec elle ;
    survol par ressort + filet de sécurité (anim.FiletSurvol), comme les autres boutons de l'appli."""

    def __init__(self, coche=False, parent=None):
        super().__init__(parent)
        from .anim import Ressort
        self.setCheckable(True)
        self.setChecked(bool(coche))
        self._k = 1.0 if coche else 0.0
        self._s = 0.0
        self._r = Ressort(self, self._k, 420, 19, quand=self._mk)
        self._rs = Ressort(self, 0.0, 300, 26, quand=self._ms)
        self._filet_survol = None
        self.setFixedSize(48, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toggled.connect(lambda v: self._r.vers(1.0 if v else 0.0))

    def poser(self, v):
        """Change l'état SANS émettre toggled (synchronisation venue d'ailleurs) ; la bille glisse quand même."""
        v = bool(v)
        if v == self.isChecked():
            return
        self.blockSignals(True)
        self.setChecked(v)
        self.blockSignals(False)
        if self.isVisible():
            self._r.vers(1.0 if v else 0.0)
        else:
            self._r.poser(1.0 if v else 0.0)

    def _mk(self, v):
        self._k = float(v)
        self.update()

    def _ms(self, v):
        self._s = float(v)
        self.update()

    def _filet(self):
        if self._filet_survol is None:
            from .anim import FiletSurvol
            self._filet_survol = FiletSurvol(self, lambda: self._rs.vers(0.0))
        return self._filet_survol

    def enterEvent(self, e):
        self._rs.vers(1.0)
        self._filet().armer()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._rs.vers(0.0)
        self._filet().desarmer()
        super().leaveEvent(e)

    def hideEvent(self, e):
        self._rs.poser(0.0)
        super().hideEvent(e)

    def sizeHint(self):
        return QSize(48, 30)

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.38)
        k = max(0.0, min(1.0, self._k))
        piste = QRectF(2, 4, 44, 22)
        if self._s > 0 and self.isEnabled():                        # halo de survol
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(t["bleu_vif"], .16 * self._s))
            p.drawRoundedRect(piste.adjusted(-2, -2, 2, 2), 13, 13)
        if k > 0:
            g = QLinearGradient(piste.topLeft(), piste.bottomRight())
            g.setColorAt(0, melange(t["piste"], t["degrade"], k))
            g.setColorAt(1, melange(t["piste"], t["violet"], k))
            p.setBrush(QBrush(g))
        else:
            p.setBrush(t["piste"])
        p.setPen(QPen(t["puce_bord"], 1))
        p.drawRoundedRect(piste, 11, 11)
        # bille : position par ressort (le dépassement la fait s'écraser un peu contre le bord)
        x = piste.left() + 11 + 22 * self._k
        ecrase = max(0.0, abs(self._k - 0.5) - 0.5) * 18
        rb = 8.0 + .6 * self._s
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QPointF(x, piste.center().y() + 1.2), rb + ecrase * .5, rb - ecrase * .3)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(x, piste.center().y()), rb + ecrase * .5, rb - ecrase * .3)
        p.end()


class LigneReglage(QWidget):
    """Une ligne : titre + explication à gauche, interrupteur à droite (un clic sur la ligne bascule aussi)."""
    bascule_change = Signal(bool)

    def __init__(self, titre, detail="", coche=False, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(16)
        v = QVBoxLayout()
        v.setSpacing(1)
        self.titre = texte(titre, 14, DB)
        self.detail = texte(detail, 12.5, role="discret", retour=True)
        self.detail.setVisible(bool(detail))
        v.addWidget(self.titre)
        v.addWidget(self.detail)
        h.addLayout(v, 1)
        self.bascule = Bascule(coche)
        self.bascule.setAccessibleName(titre)
        self.bascule.toggled.connect(self.bascule_change.emit)
        h.addWidget(self.bascule, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._detail_base = detail

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.bascule.isEnabled() and self.rect().contains(
                e.position().toPoint()):
            self.bascule.toggle()
        super().mouseReleaseEvent(e)

    def permettre(self, oui, raison=""):
        self.bascule.setEnabled(oui)
        self.setCursor(Qt.CursorShape.PointingHandCursor if oui else Qt.CursorShape.ArrowCursor)
        self.titre.setProperty("role", None if oui else "tres_discret")
        theme.colorer(self.titre)
        txt = self._detail_base + (f" · {raison}" if raison and not oui else "")
        self.detail.setText(txt)
        self.detail.setVisible(bool(txt))


class Section(Verre):
    def __init__(self, titre, icone, intro="", resume=""):
        super().__init__(padding=(24, 18, 24, 14), survol=False)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(2)
        if intro:
            self.v.addWidget(texte(intro, 12.5, role="discret", retour=True))
            self.v.addSpacing(4)
        from .depliant import rendre_repliable
        rendre_repliable(self, titre, icone).entete.set_resume(resume)       # 1.6 : self.v reste le contenu

    def ligne(self, titre, detail="", coche=False):
        lg = LigneReglage(titre, detail, coche)
        self.v.addWidget(lg)
        return lg


class _PetiteIcone(QWidget):
    def __init__(self, nom):
        super().__init__()
        self.nom = nom
        self.setFixedSize(18, 18)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        icones.dessiner(p, self.nom, QRectF(0, 0, 18, 18), theme.courant()["bleu"])
        p.end()


# ---------------------------------------------------------------------------------------------- vignettes des palettes
def dessiner_apercu(p, r, t, avec_carte=True):
    """Miniature d'une palette : fond + 3 taches (comme widgets.Fond, à l'échelle), une carte de verre, un bouton,
    les pastilles d'état (qui gardent leur sens dans toutes les palettes)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    chemin = QPainterPath()
    chemin.addRoundedRect(r, 14, 14)
    p.setClipPath(chemin)
    p.fillRect(r, t["fond"])
    w, h = r.width(), r.height()
    e = w / 1280 * 1.6                     # échelle des taches (Fond : rayons en px pour ~1280 px de large)
    for (cx, cy, rx, ry, coul) in ((.15, .10, 900, 600, t["tache1"]), (.90, .80, 800, 700, t["tache2"]),
                                  (.62, .18, 520, 420, t["tache3"])):
        centre = QPointF(r.left() + w * cx, r.top() + h * cy)
        g = QRadialGradient(centre, 1.0)
        g.setColorAt(0, coul)
        g.setColorAt(.6, alpha(coul, 0))
        g.setColorAt(1, alpha(coul, 0))
        p.save()
        p.translate(centre)
        p.scale(rx * e, ry * e)
        p.translate(-centre)
        p.fillRect(QRectF(centre.x() - 1, centre.y() - 1, 2, 2), QBrush(g))
        p.restore()
    if avec_carte:
        c = QRectF(r.left() + w * .12, r.top() + h * .22, w * .62, h * .56)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(t["ombre"], t["ombre"].alphaF() * .5))
        p.drawRoundedRect(c.translated(0, 3), 9, 9)
        g = QLinearGradient(c.topLeft(), c.bottomLeft())
        g.setColorAt(0, t["verre_haut"])
        g.setColorAt(1, t["verre_bas"])
        p.setBrush(g)
        lg = QLinearGradient(c.topLeft(), c.bottomLeft())
        lg.setColorAt(0, t["lisere_haut"])
        lg.setColorAt(.5, t["lisere_milieu"])
        lg.setColorAt(1, t["lisere_bas"])
        p.setPen(QPen(QBrush(lg), 1))
        p.drawRoundedRect(c, 9, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t["texte"])
        p.drawRoundedRect(QRectF(c.left() + 9, c.top() + 9, c.width() * .5, 4.5), 2, 2)
        p.setBrush(t["discret"])
        p.drawRoundedRect(QRectF(c.left() + 9, c.top() + 18, c.width() * .7, 3.5), 1.7, 1.7)
        p.drawRoundedRect(QRectF(c.left() + 9, c.top() + 25, c.width() * .38, 3.5), 1.7, 1.7)
        for i, k in enumerate(("vert", "orange", "violet_etat", "rouge")):
            p.setBrush(t[k])
            p.drawEllipse(QPointF(c.left() + 12 + i * 10, c.bottom() - 10), 3.2, 3.2)
        b = QRectF(r.left() + w * .58, r.top() + h * .66, w * .3, h * .17)
        gb = QLinearGradient(b.topLeft(), b.bottomRight())
        gb.setColorAt(0, t["degrade"])
        gb.setColorAt(.5, t["bleu_vif"])
        gb.setColorAt(1, t["violet"])
        p.setBrush(QBrush(gb))
        p.drawRoundedRect(b, b.height() / 2, b.height() / 2)
    p.restore()


class Vignette(QAbstractButton):
    """Vignette cliquable d'une palette (dans le mode courant) : choisie = anneau + coche ; survol et appui par
    ressorts."""
    LARGEUR, HAUTEUR_IMAGE = 156, 92

    def __init__(self, cle, parent=None):
        super().__init__(parent)
        from .anim import Ondes, Ressort
        self.cle = cle
        self.setText(theme.nom_palette(cle))
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"Palette {self.text()}")
        self.setFont(theme.police(13, DB))
        self.setFixedSize(self.LARGEUR + 8, self.HAUTEUR_IMAGE + 34)
        self._s = 0.0
        self._a = 0.0
        self._rs = Ressort(self, 0.0, 300, 26, quand=self._ms)
        self._ra = Ressort(self, 0.0, 500, 18, quand=self._ma)
        self._ondes = Ondes(self)
        self._filet_survol = None
        self._cache = {}

    def _ms(self, v):
        self._s = float(v)
        self.update()

    def _ma(self, v):
        self._a = float(v)
        self.update()

    def _filet(self):
        if self._filet_survol is None:
            from .anim import FiletSurvol
            self._filet_survol = FiletSurvol(self, lambda: self._rs.vers(0.0))
        return self._filet_survol

    def enterEvent(self, e):
        self._rs.vers(1.0)
        self._filet().armer()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._rs.vers(0.0)
        self._filet().desarmer()
        super().leaveEvent(e)

    def hideEvent(self, e):
        self._rs.poser(0.0)
        super().hideEvent(e)

    def mousePressEvent(self, e):
        self._ra.vers(1.0)
        self._ondes.lancer(e.position())
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._ra.vers(0.0)
        super().mouseReleaseEvent(e)

    def _image(self, mode):
        ratio = self.devicePixelRatioF()
        cle = (mode, ratio)
        if cle not in self._cache:
            pm = QPixmap(round(self.LARGEUR * ratio), round(self.HAUTEUR_IMAGE * ratio))
            pm.setDevicePixelRatio(ratio)
            pm.fill(Qt.GlobalColor.transparent)
            pp = QPainter(pm)
            dessiner_apercu(pp, QRectF(0, 0, self.LARGEUR, self.HAUTEUR_IMAGE), theme.theme_de(self.cle, mode))
            pp.end()
            self._cache[cle] = pm
        return self._cache[cle]

    def paintEvent(self, e):
        t = theme.courant()
        mode = getattr(t["nom"], "mode", str(t["nom"]))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lever = 2.5 * self._s - 1.5 * self._a
        echelle = 1.0 - .03 * self._a
        img = QRectF(4, 4 - lever, self.LARGEUR, self.HAUTEUR_IMAGE)
        p.save()
        p.translate(img.center())
        p.scale(echelle, echelle)
        p.translate(-img.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(t["ombre"], t["ombre"].alphaF() * (.35 + .35 * self._s)))
        p.drawRoundedRect(img.translated(0, 3 + 2 * self._s), 14, 14)
        p.drawPixmap(img.topLeft(), self._image(mode))
        chemin = QPainterPath()
        chemin.addRoundedRect(img, 14, 14)
        self._ondes.dessiner(p, chemin, QColor("#ffffff"), .30)
        if self.isChecked():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(t["bleu"], 2.4))
            p.drawRoundedRect(img.adjusted(-1.5, -1.5, 1.5, 1.5), 15, 15)
            pastille = QRectF(img.right() - 24, img.top() + 6, 18, 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t["bleu_vif"])
            p.drawEllipse(pastille)
            icones.dessiner(p, "check", pastille.adjusted(3, 3, -3, -3), QColor("#ffffff"), 2.4)
        elif self._s > 0:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(alpha(t["bleu"], .55 * self._s), 1.5))
            p.drawRoundedRect(img.adjusted(-1, -1, 1, 1), 15, 15)
        p.restore()
        p.setFont(self.font())
        p.setPen(t["texte"] if self.isChecked() or self._s > .5 else t["discret"])
        p.drawText(QRectF(0, self.HAUTEUR_IMAGE + 8, self.width(), 22), Qt.AlignmentFlag.AlignHCenter |
                   Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()


# ---------------------------------------------------------------------------------------------- options
class Options(QObject):
    """Fonctions en option : résumé du matin, raccourci Ctrl+Alt+M, mode compact ; et la vérification des mises à
    jour. Créée au démarrage (avec la page) ; suit le bus des réglages."""

    def __init__(self, fenetre):
        super().__init__(fenetre)
        from .raccourci import Raccourci, basculer_fenetre
        from .resume import ResumeMatin
        self.f = fenetre
        self.conf = fenetre.conf
        self.compact = None
        self.raccourci = Raccourci(lambda: basculer_fenetre(self.f))
        self.resume = ResumeMatin(fenetre)
        from .rapport import RapportSemaine          # v0.8 (J9 lot C) : suit lui-même les mesures du sondeur
        self.rapport = RapportSemaine(fenetre)
        self._dernier_etat = None
        bus(fenetre).change.connect(self._change)
        fenetre.sondeur.recu.connect(self._recu)
        fenetre.sondeur.echec.connect(self._echec)
        self._maj_auto(self.conf.get("maj_auto", True))
        QTimer.singleShot(0, self._demarrer)

    def _demarrer(self):
        if self.conf.get("raccourci"):
            self._raccourci(True)
        if self.conf.get("compact"):
            self._compact(True)

    def _change(self, cle, v):
        if cle == "raccourci":
            self._raccourci(v)
        elif cle == "compact":
            self._compact(v)
        elif cle == "maj_auto":
            self._maj_auto(v)
        elif cle == "resume_matin" and v and self._dernier_etat is not None:
            self.resume.verifier(self._dernier_etat)

    def _maj_auto(self, v):
        m = getattr(self.f, "maj_auto", None)
        if m is not None:
            m.permis = bool(v)

    def _raccourci(self, v):
        if v:
            self.raccourci.activer()
        else:
            self.raccourci.desactiver()

    def _compact(self, v):
        if v:
            if self.compact is None:
                from .compact import FenetreCompacte
                self.compact = FenetreCompacte(self.conf)
                self.compact.ouvrir.connect(lambda: self._ouvrir_principale())
                self.compact.fermer_mode.connect(lambda: regler(self.f, "compact", False))
                if self._dernier_etat is not None:
                    self.compact.maj(self._dernier_etat)
                elif getattr(self.f, "erreur", None):
                    self.compact.echec(*self.f.erreur)
            self.compact.ajuster()
            self.compact.placer()
            self.compact.show()
        elif self.compact is not None:
            self.compact.retenir()
            self.compact.hide()

    def _ouvrir_principale(self):
        self.f.showNormal()
        self.f.raise_()
        self.f.activateWindow()

    def _recu(self, etat, ms=0.0):
        etat = self.f.etat if getattr(self.f, "etat", None) is not None else etat
        self._dernier_etat = etat
        if self.compact is not None and self.compact.isVisible():
            self.compact.maj(etat)
        self.resume.verifier(etat)

    def _echec(self, genre, message):
        if self.compact is not None and self.compact.isVisible():
            self.compact.echec(genre, message)

    def rafraichir_theme(self):
        if self.compact is not None:
            self.compact.rafraichir_theme()


# ---------------------------------------------------------------------------------------------- page
class PageParametres(Page):
    titre = "Paramètres"
    sous_titre = "Réglages de Monitoring, rangés par sections · enregistrés sur ce PC (config.json)"
    sans_etat = True                     # s'ouvre même avant la première mesure (relais injoignable)

    def __init__(self, fenetre, parent=None):
        super().__init__(parent)
        from .raccourci import LIBELLE, disponible as raccourci_possible
        self.f = fenetre
        self.conf = fenetre.conf
        self.options = Options(fenetre)
        self.lignes = {}
        self.mosaique = Mosaique()
        windows = _windows()

        # 1. Général / Démarrage
        s = Section("Général", "power", resume="ouverture  ·  rapport du lundi")
        self.lignes["garder_ouvert"] = s.ligne("Rester près de l'horloge à la fermeture",
                                               "La croix range Monitoring à côté de l'horloge : le suivi et les "
                                               "alertes continuent.", self.conf.get("garder_ouvert", True))
        self.lignes["demarrage"] = s.ligne("Démarrer avec Windows",
                                           "Lancé discrètement à l'ouverture de session (icône près de l'horloge).",
                                           False)
        self.lignes["demarrage"].permettre(windows, "Windows seulement")
        self.lignes["rapport_semaine"] = s.ligne(                      # v0.8 (J9 lot C) : coché par défaut
            "Rapport de la semaine", "Chaque lundi : synthèse des 7 jours en PDF dans Documents\\Monitoring et une "
            "bulle. Aussi à la demande (page Incidents).", self.conf.get("rapport_semaine", True))
        self.mosaique.ajouter(s)

        # 2. Alertes
        s = Section("Alertes", "alerte", "Bulles Windows quand quelque chose change sur le serveur (une seule fois "
                                         "par changement).", "bulles Windows  ·  panne, batterie, relais")
        self.lignes["alertes"] = s.ligne("Alertes Windows", "Site en panne ou relancé par un gardien, batterie basse, "
                                         "relais injoignable.", self.conf.get("alertes", True))
        for cle, titre, detail in (
                ("alerte_disque", "Disque presque plein", "Espace libre du disque du serveur trop bas."),
                ("alerte_temperature", "Température du processeur", "Processeur du serveur trop chaud."),
                ("alerte_ram", "Mémoire (RAM) saturée", "Mémoire du serveur presque pleine."),
                ("alerte_sauvegarde", "Sauvegarde trop vieille", "Dernière sauvegarde d'un site trop ancienne."),
                # v0.8 (J9 lot A) : page Système
                ("alerte_ssh", "Série de refus SSH", "Beaucoup de connexions ssh refusées en une heure."),
                ("alerte_majsys", "Mises à jour de sécurité en attente", "Depuis 7 jours ou plus."),
                ("alerte_disque_sante", "Santé du disque", "Usure ≥ 80 %, erreurs média ou état SMART en échec."),
                # v0.9 (J10 lot D) : page Sites
                ("alerte_certificat", "Certificat HTTPS d'un site", "Expire dans moins de 14 jours, ou refusé."),
                # v0.9 (J10 lot F) : supervision des gardiens par le relais
                ("alerte_supervision", "Relances automatiques des gardiens", "Le relais a relancé un gardien de "
                 "lui-même (c'était justifié), ou un gardien reste en échec.")):
            self.lignes[cle] = s.ligne(titre, detail, self.conf.get(cle, True))
            self.lignes[cle].setContentsMargins(22, 0, 0, 0)
        self.mosaique.ajouter(s)

        # 3. Apparence & thème
        s = Section("Apparence & thème", "soleil", "Même verre, mêmes animations : seules les couleurs changent. "
                                                   "Les couleurs d'état gardent leur sens partout (vert ok, orange "
                                                   "travaux, violet gardien, rouge panne, gris éteint).", "couleurs  ·  clair ou sombre")
        self.lignes["sombre"] = s.ligne("Thème sombre", "Comme le bouton soleil / lune en bas de la barre de gauche.",
                                        self.conf.get("theme", "sombre") == "sombre")
        s.v.addSpacing(6)
        self.grille = GrilleSouple(largeur_min=Vignette.LARGEUR + 8, espace=10, max_colonnes=7)
        # vignettes de taille fixe : sans ça, la grille garde la largeur de ses colonnes quand la fenêtre rétrécit
        self.grille.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.vignettes = {}
        for cle in theme.ORDRE_PALETTES:
            vg = Vignette(cle)
            vg.setChecked(cle == self.conf.get("palette", theme.PALETTE_DEFAUT))
            vg.clicked.connect(lambda _=False, c=cle: self.choisir_palette(c))
            self.vignettes[cle] = vg
            self.grille.ajouter(vg)
        s.v.addWidget(self.grille)
        self.mosaique.ajouter(s)

        # 3 bis. Graphismes (06/12/2026, Louis : « on met le paramètre dodécaèdre dans paramètres graphiques ») :
        # fond animé, suivi de la souris, dodécaèdre et intensité, sortis de « Apparence & thème »
        s = Section("Graphismes", "maille", "Fond animé, lueur et dodécaèdre : à couper sur un PC lent.",
                    "fond et lueur  ·  fluidité")
        self.lignes["fond_anime"] = s.ligne("Fond animé", "Les taches de couleur du fond dérivent, respirent et "
                                            "changent doucement de teinte (cycles de 20 à 30 s) ; en pause quand la "
                                            "fenêtre n'est pas au premier plan.",
                                            self.conf.get("fond_anime", True))
        self.lignes["fond_souris"] = s.ligne("Le fond suit la souris", "Les taches glissent doucement vers le "
                                             "curseur. Les deux décochés : fond fixe.",
                                             self.conf.get("fond_souris", True))
        self.lignes["forme_3d"] = s.ligne("Forme 3D (dodécaèdre)", "Un dodécaèdre de verre, discret, pivote et se "
                                          "promène de gauche à droite dans le fond ; il suit un peu la souris (si "
                                          "le fond suit la souris).",
                                          self.conf.get("forme_3d", True))                     # J10 lot L
        self.lignes["lueur_souris"] = s.ligne("Lueur de la souris", "Un halo doux suit le curseur au-dessus du "
                                              "fond (rafraîchi à 50 i/s ou plus) ; décochée : plus de halo ni de "
                                              "rafraîchissement rapide.",
                                              self.conf.get("lueur_souris", True))                 # lot N
        # v0.9.1 (J10 lot H) : ampleur du mouvement
        from .widgets import Segments
        lg = LigneReglage("Intensité du mouvement", "Doux, Normal ou Vif : ampleur de la dérive du fond.")
        lg.bascule.hide()
        lg.bascule.setEnabled(False)                 # un clic sur la ligne ne bascule rien
        self.intensite = Segments(["Doux", "Normal", "Vif"], INTENSITES.index(self.conf.get("fond_intensite", "normal"))
                                  if self.conf.get("fond_intensite") in INTENSITES else 1, largeur=74, hauteur=34)
        self.intensite.setAccessibleName("Intensité du mouvement")
        self.intensite.choisi.connect(lambda i: regler(self.f, "fond_intensite", INTENSITES[i]))
        lg.layout().addWidget(self.intensite, 0, Qt.AlignmentFlag.AlignVCenter)
        lg.setCursor(Qt.CursorShape.ArrowCursor)
        s.v.addWidget(lg)
        self.ligne_intensite = lg
        # 1.6 : fluidité réelle sur CE PC (écran et dernière animation mesurée)
        self.fluidite = texte("", 12.5, role="discret", retour=True)
        s.v.addSpacing(6)
        s.v.addWidget(self.fluidite)
        self._t_fluidite = QTimer(self)
        self._t_fluidite.timeout.connect(self._maj_fluidite)
        self.mosaique.ajouter(s)

        # 4. Mise à jour
        self.s_maj = s = Section("Mise à jour", "rafraichir", resume=f"version {VERSION}  ·  vérification auto")
        self.lignes["maj_auto"] = s.ligne("Vérifier automatiquement les nouvelles versions",
                                          "Au démarrage puis toutes les 30 min, sur GitHub et sur le partage du "
                                          "serveur ; un bouton « Mettre à jour » apparaît en haut.",
                                          self.conf.get("maj_auto", True))
        # 1.6 (demande de Louis) : mise à jour depuis le dépôt GitHub, annoncée par update.xml
        s.v.addSpacing(8)
        self.maj_etat = texte(f"Version installée : {VERSION}", 14, DB, retour=True)
        self.maj_points = texte("", 13, role="discret", retour=True)
        self.maj_points.hide()
        s.v.addWidget(self.maj_etat)
        s.v.addWidget(self.maj_points)
        s.v.addSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.b_github = Bouton("Vérifier sur GitHub", "normal", "rafraichir", petit=True)
        self.b_github.clicked.connect(self._verifier_github)
        self.b_installer = Bouton("Mettre à jour", "principal", petit=True)
        self.b_installer.clicked.connect(self._installer_maj)
        self.b_installer.hide()
        b = Bouton("Voir les versions", "fantome", "lien", petit=True)
        b.clicked.connect(self._voir_versions)
        for x in (self.b_github, self.b_installer, b):
            h.addWidget(x)
        h.addStretch(1)
        s.v.addLayout(h)
        m = getattr(fenetre, "maj_auto", None)
        if m is not None:
            m.github_lu.connect(self._github_lu)
            m.progres.connect(lambda x: self.maj_etat.setText(f"Téléchargement depuis GitHub : {round(100 * x)} %"))
            m.lance.connect(self._maj_lancee)
            m.termine.connect(lambda: self.b_installer.setEnabled(True))
        self.mosaique.ajouter(s)

        # 5. Fonctions en option (décochées par défaut)
        s = Section("Fonctions en option", "plus", "Désactivées au départ : coche celles que tu veux essayer.",
                    "résumé du matin  ·  raccourci, compact")
        self.lignes["resume_matin"] = s.ligne("Résumé du matin", "Une bulle par jour : relances de la nuit, "
                                              "disponibilité des sites, batterie.", self.conf.get("resume_matin", False))
        self.lignes["raccourci"] = s.ligne(f"Raccourci {LIBELLE}", "Montre ou cache Monitoring depuis n'importe "
                                           "quelle appli.", self.conf.get("raccourci", False))
        self.lignes["raccourci"].permettre(raccourci_possible(), "Windows seulement")
        self.lignes["compact"] = s.ligne("Mode compact", "Petite fenêtre toujours au-dessus : pastilles des 4 sites, "
                                         "batterie, relais. Double-clic : fenêtre principale.",
                                         self.conf.get("compact", False))
        self.mosaique.ajouter(s)

        # 6. Admin / Sécurité
        s = Section("Admin · sécurité", "bouclier", "Terminal SSH intégré et coffre des jetons : tout est dans "
                                                    "la page Admin.", "relais et jeton  ·  terminal, coffre")
        h = QHBoxLayout()
        self.b_admin = Bouton("Ouvrir la page Admin", "normal", "terminal", petit=True)
        self.b_admin.clicked.connect(self.ouvrir_admin)
        h.addWidget(self.b_admin)
        self.b_relais = Bouton("Relais et jeton", "normal", "lien", petit=True)      # 1.6 : était en bas à gauche
        self.b_relais.clicked.connect(lambda: self.f.ouvrir_reglages(False))
        h.addWidget(self.b_relais)
        self.info_admin = texte("", 12.5, role="discret")
        h.addWidget(self.info_admin, 1)
        s.v.addLayout(h)
        self.mosaique.ajouter(s)

        # 7. À propos
        s = Section("À propos", "horloge", resume=f"Monitoring {VERSION}  ·  dossier des réglages")
        s.v.addWidget(texte(f"Monitoring {VERSION}", 15, B))
        s.v.addWidget(texte("Réglages enregistrés dans :", 12.5, role="discret"))
        self.dossier = texte(str(config.chemin()), 12.5, role="discret", retour=True)
        self.dossier.setFont(theme.police_mono(12.5))
        self.dossier.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        s.v.addWidget(self.dossier)
        s.v.addSpacing(4)
        b = Bouton("Ouvrir le dossier", "fantome", "dossier", petit=True)
        b.clicked.connect(self.ouvrir_dossier)
        s.v.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        self.mosaique.ajouter(s)
        self.colonne.addWidget(self.mosaique)
        self.colonne.addStretch(1)

        for cle, lg in self.lignes.items():
            lg.bascule_change.connect(lambda v, c=cle: self._bascule(c, v))
        bus(fenetre).change.connect(self._change)
        self._griser_alertes()

    def cartes(self):
        return self.mosaique.tuiles()

    # -- synchronisation ------------------------------------------------------------------------------------------
    def _bascule(self, cle, v):
        if cle == "sombre":
            if (self.conf.get("theme", "sombre") == "sombre") != bool(v):
                self.f.basculer_theme()
            return
        retenu = regler(self.f, cle, v)
        if retenu != v:                                  # registre refusé : la case montre l'état réel
            self.lignes[cle].bascule.poser(retenu)
        if cle == "raccourci" and v and _windows() and not self.options.raccourci.actif:
            # Ctrl+Alt+M déjà pris par une autre appli : on décoche et on le dit
            regler(self.f, "raccourci", False)
            self.lignes[cle].detail.setText(self.lignes[cle]._detail_base + " · " +
                                            (self.options.raccourci.erreur or "raccourci refusé par Windows"))
        if cle == "alertes":
            self._griser_alertes()

    def _change(self, cle, v):
        lg = self.lignes.get(cle)
        if lg is not None:
            lg.bascule.poser(bool(v))
        if cle == "fond_intensite" and v in INTENSITES:                               # v0.9.1 (J10 lot H)
            self.intensite.choisir(INTENSITES.index(v), emettre=False)
        if cle in ("fond_anime", "fond_souris", "fond_intensite", "forme_3d", "lueur_souris") and \
                hasattr(self.f, "regler_fond"):                                        # G/H/L, lot N : lueur
            self.f.regler_fond()
        if cle == "alertes":
            self._griser_alertes()

    def _griser_alertes(self):
        on = bool(self.conf.get("alertes", True))
        for cle in SOUS_ALERTES:
            self.lignes[cle].permettre(on, "alertes Windows coupées")

    def _maj_fluidite(self):
        from .anim import Horloge
        t = f"Écran : {Horloge.HZ:.0f} Hz"
        m = Horloge.get().mesure
        if m is not None:
            t += f" · dernière animation : {m[0]:.0f} images/s, la plus lente {m[1]:.0f} ms"
        if t != self.fluidite.text():
            self.fluidite.setText(t)

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t_fluidite.stop()

    def showEvent(self, e):
        super().showEvent(e)
        self._maj_fluidite()
        self._t_fluidite.start(1000)
        if _windows():
            from .zone_notif import demarrage_actif
            self.lignes["demarrage"].bascule.poser(demarrage_actif())     # état réel du registre
        self.info_admin.setText("" if "admin" in getattr(self.f, "pages", {}) else
                                "L'onglet Admin arrive avec cette version (lot Admin).")
        self.b_admin.setEnabled("admin" in getattr(self.f, "pages", {}))

    # -- mise à jour depuis GitHub (1.6) --------------------------------------------------------------------------------
    def _verifier_github(self):
        self.b_github.setEnabled(False)
        self.maj_etat.setText("Lecture de GitHub…")
        self.f.maj_auto.verifier_github()

    def _github_lu(self, info, erreur):
        from .mise_a_jour import version_plus_recente
        self.b_github.setEnabled(True)
        tuile = self.s_maj.volet.entete
        neuve = bool(info) and version_plus_recente(info["version"])
        self.b_installer.setVisible(neuve and self.f.maj_auto.active)
        if info is None:
            self.maj_etat.setText(f"{erreur}. Version installée : {VERSION}")
            return
        if neuve:
            self.maj_etat.setText(f"Version {info['version']} disponible sur GitHub (tu as la {VERSION})" +
                                  ("" if self.f.maj_auto.active else " ; installation depuis Monitoring.exe seulement"))
            self.b_installer.setText(f"Mettre à jour ({info['version']})")
            tuile.set_resume(f"version {VERSION}  ·  {info['version']} disponible", "info")
        else:
            self.maj_etat.setText(f"Tu as la dernière version publiée ({VERSION})" if info["version"] == VERSION else
                                  f"Tu as la {VERSION}, plus récente que celle de GitHub ({info['version']})")
            tuile.set_resume(f"version {VERSION}  ·  à jour")
        self.maj_points.setText("\n".join("•  " + p for p in info["nouveautes"]) if neuve else "")
        self.maj_points.setVisible(neuve and bool(info["nouveautes"]))

    def _installer_maj(self):
        if getattr(self.f, "_maj_en_cours", False):
            return
        self.b_installer.setEnabled(False)
        self.f._mettre_a_jour(github=True)              # ce bouton annonce la version de GitHub : c'est elle qu'il installe

    def _maj_lancee(self, ok):
        self.b_installer.setEnabled(True)
        if not ok:
            self.maj_etat.setText("Mise à jour impossible : " + (self.f.maj_auto.raison or "partage injoignable"))

    def _voir_versions(self):
        from .maj_github import PAGE
        QDesktopServices.openUrl(QUrl(PAGE))

    # -- actions ----------------------------------------------------------------------------------------------------
    def choisir_palette(self, cle):
        for c, vg in self.vignettes.items():
            vg.setChecked(c == cle)
        if self.conf.get("palette") == cle:
            return
        self.conf["palette"] = cle
        try:
            config.ecrire(self.conf)
        except OSError:
            pass
        self.f._appliquer_theme(animer=True)
        bus(self.f).change.emit("palette", cle)

    def ouvrir_admin(self):
        if "admin" in getattr(self.f, "pages", {}):
            self.f.aller("admin")

    def ouvrir_dossier(self):
        try:
            config.dossier().mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.dossier())))

    def rafraichir_theme(self):
        super().rafraichir_theme()
        self.lignes["sombre"].bascule.poser(self.conf.get("theme", "sombre") == "sombre")
        for c, vg in self.vignettes.items():
            vg.setChecked(c == self.conf.get("palette", theme.PALETTE_DEFAUT))
            vg.update()
        self.options.rafraichir_theme()


def _windows():
    import os
    return os.name == "nt"
