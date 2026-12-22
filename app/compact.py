"""Mode compact (J8, lot 3 ; option des Paramètres, décochée par défaut).

Petite fenêtre de verre sans cadre, toujours au-dessus : pastilles des 4 sites, batterie, état du relais.
Elle se déplace à la souris (position retenue dans config.json « compact_pos »), un double-clic ouvre la fenêtre
principale, un clic droit propose « Ouvrir Monitoring » / « Fermer le mode compact ».
"""
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from . import config, formats as F, icones, theme
from .pages import etat_du_site
from .widgets import Pastille, alpha, definir_ton, melange, texte

DB = QFont.Weight.DemiBold
COURTS = {"devis": "Devis", "site": "Famille", "famille": "Famille", "orbit": "Orbit", "cloud": "Cloud"}
MARGE = 10                     # place pour l'ombre autour de la pilule


class _Separateur(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(9, 26)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QPen(theme.courant()["puce_bord"], 1))
        p.drawLine(QPointF(4.5, 2), QPointF(4.5, 24))
        p.end()


class _IconeBatterie(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(20, 20)
        self.ton = None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = theme.ton(self.ton) if self.ton else theme.courant()["discret"]
        icones.dessiner(p, "batterie", QRectF(1, 1, 18, 18), c)
        p.end()


class FenetreCompacte(QWidget):
    ouvrir = Signal()
    fermer_mode = Signal()

    def __init__(self, conf):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.conf = conf
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)   # ne garde jamais l'appli ouverte à elle seule
        self.setWindowTitle("Monitoring (compact)")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(MARGE + 12, MARGE + 6, MARGE + 16, MARGE + 6)
        h.setSpacing(6)
        self.sites = []
        for i in range(4):
            v = QVBoxLayout()
            v.setSpacing(0)
            v.setContentsMargins(0, 0, 0, 0)
            pa = Pastille("inconnu", 10, vivant=False)
            nom = texte("—", 10.5, DB, role="discret")
            nom.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            nom.setMinimumWidth(44)
            v.addWidget(pa, 0, Qt.AlignmentFlag.AlignHCenter)
            v.addWidget(nom)
            h.addLayout(v)
            self.sites.append((pa, nom))
        h.addWidget(_Separateur())
        self.ic_batterie = _IconeBatterie()
        self.batterie = texte("—", 13, DB, chiffres=True)
        h.addWidget(self.ic_batterie)
        h.addWidget(self.batterie)
        h.addWidget(_Separateur())
        self.relais = Pastille("transition", 9, vivant=True)
        self.relais_txt = texte("Connexion…", 12, DB)
        h.addWidget(self.relais)
        h.addWidget(self.relais_txt)
        self._prise = None
        self.adjustSize()
        self.setFixedHeight(self.sizeHint().height())

    # -- données ----------------------------------------------------------------------------------------------
    def maj(self, etat):
        sites = (etat.get("sites") or [])[:4]
        for i, (pa, nom) in enumerate(self.sites):
            if i < len(sites):
                s = sites[i]
                ton = etat_du_site(s, etat)
                pa.set_ton(ton)
                pa.setToolTip(f"{s.get('nom')} : {ton}")
                nom.setText(COURTS.get(s.get("id"), (s.get("nom") or "?")[:7]))
            else:
                pa.set_ton("inconnu")
                nom.setText("—")
        b = ((etat.get("systeme") or {}).get("batterie")) or {}
        niveau = b.get("niveau")
        self.batterie.setText(f"{F.nombre(niveau)} %" if niveau is not None else "—")
        ton = None if niveau is None else ("panne" if niveau < 15 and b.get("etat") == "decharge" else
                                            "attention" if niveau < 30 and b.get("etat") == "decharge" else "ok")
        self.ic_batterie.ton = ton
        self.ic_batterie.update()
        definir_ton(self.batterie, "panne" if ton == "panne" else None)
        self.relais.set_ton("ok")
        self.relais_txt.setText("En direct")
        self.ajuster()

    def echec(self, genre="", message=""):
        for pa, _ in self.sites:
            pa.set_ton("reseau")
        self.relais.set_ton("panne")
        self.relais_txt.setText("Jeton refusé" if genre == "jeton" else "Hors ligne")
        self.ajuster()

    def ajuster(self):
        self.setFixedWidth(self.sizeHint().width())

    def rafraichir_theme(self):
        for w in self.findChildren(Pastille):
            w.rafraichir_theme()
        for lab in self.findChildren(QLabel):
            theme.colorer(lab)
        self.update()

    # -- position ---------------------------------------------------------------------------------------------
    def placer(self):
        """Position retenue si elle est encore sur un écran, sinon en haut à droite de l'écran principal."""
        pos = None
        try:
            x, y = (int(v) for v in str(self.conf.get("compact_pos") or "").split(","))
            pos = QPoint(x, y)
        except ValueError:
            pos = None
        if pos is not None and QGuiApplication.screenAt(pos + QPoint(20, 20)) is None:
            pos = None
        if pos is None:
            ecran = QGuiApplication.primaryScreen()
            zone = ecran.availableGeometry() if ecran is not None else None
            pos = QPoint(zone.right() - self.width() - 24, zone.top() + 24) if zone is not None else QPoint(40, 40)
        self.move(pos)

    def retenir(self):
        self.conf["compact_pos"] = f"{self.x()},{self.y()}"
        try:
            config.ecrire(self.conf)
        except OSError:
            pass

    # -- souris -----------------------------------------------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._prise = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._prise is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._prise)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._prise is not None:
            self._prise = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.retenir()
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.ouvrir.emit()

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction("Ouvrir Monitoring").triggered.connect(self.ouvrir.emit)
        m.addAction("Fermer le mode compact").triggered.connect(self.fermer_mode.emit)
        m.exec(e.globalPos())

    # -- dessin : pilule de verre opaque (pas de flou derrière une fenêtre Windows) -----------------------------
    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(MARGE, MARGE - 2, -MARGE, -MARGE - 2)
        rayon = r.height() / 2
        for i in range(6):                                   # ombre douce
            k = (i + 1) / 6
            rr = r.adjusted(-4 * k, -2 * k + 3, 4 * k, 5 * k + 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(t["ombre"], t["ombre"].alphaF() * .22 * (1 - k)))
            p.drawRoundedRect(rr, rr.height() / 2, rr.height() / 2)
        fond = QLinearGradient(r.topLeft(), r.bottomRight())
        # opaque (0,97) : derrière une fenêtre Windows il y a le bureau, pas le fond de l'appli
        fond.setColorAt(0, alpha(melange(t["fond"], alpha(t["tache1"], 1.0), t["tache1"].alphaF() * .45), .97))
        fond.setColorAt(1, alpha(melange(t["fond"], alpha(t["tache2"], 1.0), t["tache2"].alphaF() * .35), .97))
        p.setBrush(fond)
        p.drawRoundedRect(r, rayon, rayon)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, t["verre_haut"])
        g.setColorAt(1, t["verre_bas"])
        p.setBrush(g)
        p.drawRoundedRect(r, rayon, rayon)
        lg = QLinearGradient(r.topLeft(), r.bottomLeft())
        lg.setColorAt(0, t["lisere_haut"])
        lg.setColorAt(.5, t["lisere_milieu"])
        lg.setColorAt(1, t["lisere_bas"])
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(lg, 1))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), rayon, rayon)
        p.end()
