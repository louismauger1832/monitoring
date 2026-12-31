"""Barre des onglets du terminal : un onglet par session (pastille d'état, nom, ×) et « + ». Peinte, sans état propre.

Lit le gestionnaire (sessions.Sessions) ; demande les actions par signaux (la page décide, ex. confirmation) :
    choisi(session) ; fermer(session) ; nouveau() ; renomme(session, nom)
Gestes : clic = choisir ; × ou clic du milieu = fermer ; double-clic = renommer (Entrée valide, Échap annule) ;
clic droit = menu (renommer, fermer, fermer et arrêter la session tmux) ; « + » = nouvel onglet.
Règles de place :
  - la largeur d'un onglet ne dépend que de la largeur de la barre (pas du nombre d'onglets) : ajouter un onglet
    pousse « + » d'une largeur d'onglet vers la droite ; le 2e clic d'un double-clic sur « + » tombe donc sur l'onglet
    qui vient de s'ouvrir (il le choisit, sans le renommer) et n'en ouvre pas un 2e ;
  - aucun onglet hors de vue, « + » jamais par-dessus un onglet : quand il n'y a plus la place d'un onglet, « + » est
    grisé (barre pleine) ; si la fenêtre rétrécit avec plus d'onglets qu'il n'en tient, ils se resserrent ;
  - un onglet fermé laisse sa place VIDE tant que la souris reste sur la barre (le × de l'onglet suivant n'arrive pas
    sous le pointeur) ; la barre se resserre quand la souris la quitte. Pâle : bulles arrondies ; vif : « [ 1 nom ] » sur filet, comme la barre de la fenêtre.
"""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QSizePolicy, QWidget

from ..ui import theme

LARGEUR = 188          # largeur d'un onglet (px) au plus
LARGEUR_MIN = 120      # … et au moins (barre étroite) : le nom reste lisible
ONGLETS_VISES = 6      # largeur = place de la barre / 6 (bornée) : au moins 6 onglets tiennent à toute taille
HAUT = 32
ECART = 6
PLUS = 32

TONS = {"connecte": "ok", "muet": "attention", "connexion": "attention", "attente": "attention", "perdu": "danger",
        "erreur": "danger", "ferme": "eteint", "neuf": "eteint"}


class BarreSessions(QWidget):
    choisi = Signal(object)
    fermer = Signal(object)
    nouveau = Signal()
    renomme = Signal(object, str)
    menu = Signal(object, object)          # (session, position globale) : clic droit sur un onglet

    def __init__(self, gestion, parent=None):
        super().__init__(parent)
        self.gestion = gestion
        self.places = []                  # sessions dans l'ordre affiché ; None = place vide laissée par une fermeture
        self.survol = None                # ("onglet", i) | ("x", i) | ("plus", None)
        self.edition = None
        self._appuis = ((None, None), (None, None))      # (touché, session) des deux derniers appuis
        self.setMouseTracking(True)
        self.setFixedHeight(HAUT + 2)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        gestion.liste_change.connect(self._liste_change)
        gestion.courante_change.connect(self.update)
        theme.coller(self, self._theme)
        self._theme()
        self._liste_change()

    def _theme(self, *_a):
        self.f = theme.police("texte", 13, 600 if not theme.est_vif() else 500)
        self.update()

    def sizeHint(self):
        return QSize(400, HAUT + 2)

    # ---------------------------------------------------------------- disposition
    def _liste_change(self):
        """Nouvelle liste : les sessions retirées deviennent des places vides si la souris est sur la barre."""
        vivantes = list(self.gestion.liste)
        if self.underMouse():
            places = [s if s in vivantes else None for s in self.places]
            for s in vivantes:
                if s not in places:
                    places.append(s)
            while places and places[-1] is None:
                places.pop()
            self.places = places
        else:
            self.places = vivantes
        self.update()

    def leaveEvent(self, e):
        self.survol = None
        if None in self.places:
            self.places = list(self.gestion.liste)
        self.update()
        super().leaveEvent(e)

    def _dispo(self):
        return self.width() - PLUS - ECART

    def largeur_base(self):
        """Largeur d'un onglet selon la seule largeur de la barre."""
        return max(LARGEUR_MIN, min(LARGEUR, (self._dispo() + ECART) / ONGLETS_VISES - ECART))

    def capacite(self):
        """Nombre d'onglets (places vides comprises) qui tiennent à la largeur de base."""
        return max(1, int((self._dispo() + ECART) // (self.largeur_base() + ECART)))

    def pleine(self):
        return len(self.places) >= self.capacite()

    def largeur_onglet(self):
        n = len(self.places)
        if n <= self.capacite():
            return self.largeur_base()
        return max(1.0, (self._dispo() - ECART * (n - 1)) / n)      # fenêtre rétrécie : tout reste visible

    def rect_onglet(self, i):
        w = self.largeur_onglet()
        return QRectF(i * (w + ECART) + .5, 1.5, w - 1, HAUT - 1)

    def rect_x(self, i):
        r = self.rect_onglet(i)
        return QRectF(r.right() - 24, r.top() + (r.height() - 18) / 2, 18, 18)

    def rect_plus(self):
        n = len(self.places)
        x = n * (self.largeur_onglet() + ECART)      # ≤ width() - PLUS par construction (capacite, largeur_onglet)
        return QRectF(x + .5, 1.5, PLUS - 1, HAUT - 1)

    def _touche(self, pos):
        if self.rect_plus().contains(pos):
            return ("plus", None)
        for i, s in enumerate(self.places):
            if s is None:
                continue
            if self.rect_onglet(i).contains(pos):
                return ("x", i) if self.rect_x(i).adjusted(-3, -3, 3, 3).contains(pos) else ("onglet", i)
        return None

    # ---------------------------------------------------------------- souris
    def mouseMoveEvent(self, e):
        t = self._touche(e.position())
        if t != self.survol:
            self.survol = t
            self.setCursor(Qt.CursorShape.PointingHandCursor if t else Qt.CursorShape.ArrowCursor)
            self.setToolTip(self._bulle(t))
            self.update()

    def _bulle(self, t):
        if t is None:
            return ""
        if t[0] == "plus":
            return "Barre pleine : ferme un onglet pour en ouvrir un autre" if self.pleine() else \
                "Nouvel onglet (Ctrl+Maj+T)"
        s = self.places[t[1]]
        if t[0] == "x":
            return "Fermer cet onglet (Ctrl+Maj+W)"
        return f"{s.nom()} · {s.message}\nDouble-clic : renommer"

    def mousePressEvent(self, e):
        t = self._touche(e.position())
        self._appuis = (self._appuis[1], (t, None if t is None or t[0] == "plus" else self.places[t[1]]))
        if t is None:
            return
        if t[0] == "plus":
            if e.button() == Qt.MouseButton.LeftButton and not self.pleine():
                self.nouveau.emit()
            return
        s = self.places[t[1]]
        if e.button() == Qt.MouseButton.RightButton:
            self.menu.emit(s, e.globalPosition().toPoint())
        elif e.button() == Qt.MouseButton.MiddleButton or (t[0] == "x" and e.button() == Qt.MouseButton.LeftButton):
            self.fermer.emit(s)
        elif e.button() == Qt.MouseButton.LeftButton:
            self.choisi.emit(s)

    def mouseDoubleClickEvent(self, e):
        """Renommer seulement si les DEUX appuis du double-clic sont sur le même onglet (pas « + » puis l'onglet qui
        vient d'arriver sous la souris)."""
        t = self._touche(e.position())
        (t1, s1), (t2, s2) = self._appuis
        if t is not None and t[0] == "onglet" and e.button() == Qt.MouseButton.LeftButton and \
                t1 is not None and t1[0] == "onglet" and s1 is s2 is self.places[t[1]]:
            self.renommer(self.places[t[1]])

    # ---------------------------------------------------------------- renommer
    def renommer(self, s):
        if s not in self.places:
            return
        self._fin_edition(False)
        i = self.places.index(s)
        r = self.rect_onglet(i).adjusted(22, 4, -30, -4)
        ed = QLineEdit(s.titre or s.nom(), self)
        ed.setFont(self.f)
        ed.setGeometry(r.toRect())
        ed.selectAll()
        ed.returnPressed.connect(lambda: self._fin_edition(True))
        ed.editingFinished.connect(lambda: self._fin_edition(True))
        ed.installEventFilter(self)
        self.edition = (s, ed)
        ed.show()
        ed.setFocus()

    def eventFilter(self, obj, e):
        if self.edition is not None and obj is self.edition[1] and e.type() == e.Type.KeyPress \
                and e.key() == Qt.Key.Key_Escape:
            self._fin_edition(False)
            return True
        return False

    def _fin_edition(self, garder):
        if self.edition is None:
            return
        s, ed = self.edition
        self.edition = None
        if garder:
            self.renomme.emit(s, ed.text())
        ed.hide()
        ed.deleteLater()

    # ---------------------------------------------------------------- dessin
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vif = theme.est_vif()
        fm = QFontMetricsF(self.f)
        p.setFont(self.f)
        if vif:
            p.setPen(QPen(theme.c("bord"), 1))
            p.drawLine(QPointF(0, HAUT + 1.5), QPointF(self.width(), HAUT + 1.5))
        for i, s in enumerate(self.places):
            if s is None:
                continue
            r = self.rect_onglet(i)
            actif = s is self.gestion.courante
            survole = self.survol is not None and self.survol[1] == i
            if vif:
                if actif:
                    p.fillRect(r, theme.c("surface"))
                    p.setPen(QPen(theme.c("accent"), 1))
                    p.drawLine(QPointF(r.left(), HAUT + 1.5), QPointF(r.right(), HAUT + 1.5))
                    p.drawLine(QPointF(r.left(), HAUT + .5), QPointF(r.right(), HAUT + .5))
                elif survole:
                    p.fillRect(r, theme.c("surface2"))
            else:
                if actif:
                    p.setPen(QPen(theme.c("carte_bord"), 1))
                    p.setBrush(theme.c("onglet_actif_fond"))
                elif survole:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(theme.c("seg"))
                else:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            # pastille d'état
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.c(TONS.get(s.etat, "eteint")))
            p.drawEllipse(QRectF(r.left() + 12, r.center().y() - 4, 8, 8))
            # nom
            gauche = r.left() + 28
            droite = self.rect_x(i).left() - 6
            nom = f"{s.numero} {s.nom()}" if vif else s.nom()
            p.setPen(theme.c("onglet_texte_actif") if actif else theme.c("doux"))
            p.drawText(QRectF(gauche, r.top(), droite - gauche, r.height()), theme.AL_G,
                       fm.elidedText(nom, Qt.TextElideMode.ElideRight, droite - gauche))
            # ×
            rx = self.rect_x(i)
            if actif or survole:
                if self.survol == ("x", i):
                    p.setBrush(theme.alpha(theme.c("danger"), .16))
                    p.drawRoundedRect(rx, 0 if vif else 9, 0 if vif else 9)
                p.setPen(QPen(theme.c("danger_txt") if self.survol == ("x", i) else theme.c("doux"), 1.4))
                c = rx.center()
                p.drawLine(QPointF(c.x() - 3.5, c.y() - 3.5), QPointF(c.x() + 3.5, c.y() + 3.5))
                p.drawLine(QPointF(c.x() - 3.5, c.y() + 3.5), QPointF(c.x() + 3.5, c.y() - 3.5))
        # +
        rp = self.rect_plus()
        if self.survol == ("plus", None) and not self.pleine():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.c("surface2") if vif else theme.c("seg"))
            p.drawRoundedRect(rp, 0 if vif else rp.height() / 2, 0 if vif else rp.height() / 2)
        p.setPen(QPen(theme.c("eteint") if self.pleine() else theme.c("accent"), 1.6))
        c = rp.center()
        p.drawLine(QPointF(c.x() - 6, c.y()), QPointF(c.x() + 6, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - 6), QPointF(c.x(), c.y() + 6))
        p.end()
