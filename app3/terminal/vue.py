"""Vue du terminal : UN widget peint qui montre la session choisie (repris du widget Terminal de la 2.0).

    v = Vue() ; v.afficher(session)     la vue s'abonne à la session ; la taille de la vue devient celle du pty
    signaux : demande_connexion (Entrée sur une session fermée), raccourci(str) (« nouveau », « fermer »,
              « suivant », « precedent »), taille_change(cols, lignes)
La vue ne garde AUCUN état de session (l'écran est dans la session) : seulement le défilement et la sélection, remis à
zéro quand on change d'onglet. Repeinte : seulement les lignes touchées (ecran.dirty) et le curseur.
Raccourcis gardés par la vue : Ctrl+Maj+T nouvel onglet, Ctrl+Maj+W fermer, Ctrl+Page haut / bas onglet voisin,
Ctrl+Tab sortir du terminal, Ctrl+Maj+C / Ctrl+C (avec sélection) copier, Ctrl+V / Maj+Inser coller, Maj+Page haut /
bas historique. Tout le reste va au shell (Tab compris). Ctrl+1…0 restent les onglets de la fenêtre (barre).
J23 (01/01/2027, demande de Louis) : clic droit = copier s'il y a une sélection (puis elle s'efface), sinon coller
directement, comme le terminal de Windows ; Maj + clic droit = le menu (Copier, Coller, Effacer l'écran).
  Règles : le collage passe par coller() (même chemin que Ctrl+V : collage encadré, marques retirées) ; un
  double clic droit = UN geste (sinon « copier » puis « coller » au même endroit, ou un collage en double) : le 2e
  appui d'un double-clic est reconnu à l'heure de l'événement (même bouton, moins que l'intervalle de double-clic du
  système), aucun minuteur ; le double-clic gauche seul sélectionne un mot.
"""
import time

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QMenu, QSizePolicy, QWidget

from ..ui import theme
from .ecran import NOMS, PALETTES, couleur, touche_vers_octets

FAMILLES_MONO = ["JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New"]
PX = 14                       # taille de la police du terminal (px)
CLIGNOTE_MS = 530
REPEINTE_MS = 33              # au plus ~30 repeintes par seconde pendant un flot (une frappe repeint tout de suite)


def police_mono(px=PX, graisse=400):
    """Police à chasse fixe (JetBrains Mono embarquée) ; graisse par l'axe « wght » (pas de faux gras plus large)."""
    theme.charger_polices()
    f = QFont()
    f.setFamilies(FAMILLES_MONO)
    f.setStyleHint(QFont.StyleHint.TypeWriter)
    f.setFixedPitch(True)
    f.setPixelSize(px)
    ok = False
    if hasattr(f, "setVariableAxis"):
        try:
            f.setVariableAxis(QFont.Tag("wght"), float(graisse))
            ok = True
        except Exception:   # noqa: BLE001
            ok = False
    if not ok:
        f.setWeight(QFont.Weight(int(graisse)))
    f.setKerning(False)
    # Explicites : un QFont() prend sinon l'espacement de la police de l'appli (pâle : espace entre mots + 12 %),
    # et une suite de lettres ne tombe plus sur la grille des cases (accents décalés, vu en capture).
    f.setWordSpacing(0.0)
    f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100.0)
    return f


class Vue(QWidget):
    demande_connexion = Signal()
    frappe = Signal()                     # une touche est partie au shell
    raccourci = Signal(str)
    taille_change = Signal(int, int)

    PAD = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 160)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.decalage = 0                     # lignes d'historique remontées (0 = bas)
        self.selection = None                 # ((ligne, col), (ligne, col)) en coordonnées « totales »
        self._sel_debut = None
        self._appui_droit = -1e12             # heure (ms, événement) du dernier appui droit traité (J23)
        self.curseur_visible = True
        self.images = 0                       # nombre de repeintes (tests)
        self._curseur_peint = None            # (x, y) du curseur peint en dernier
        self._t_clignote = QTimer(self)
        self._t_clignote.setInterval(CLIGNOTE_MS)
        self._t_clignote.timeout.connect(self._clignoter)
        self._derniere_repeinte = 0.0
        self._t_repeinte = QTimer(self)
        self._t_repeinte.setSingleShot(True)
        self._t_repeinte.timeout.connect(self._repeindre)
        self._t_taille = QTimer(self)
        self._t_taille.setSingleShot(True)
        self._t_taille.setInterval(120)       # pendant qu'on tire la fenêtre : une seule taille envoyée à la fin
        self._t_taille.timeout.connect(self._envoyer_taille)
        theme.coller(self, self._theme)
        self._theme()

    # ---------------------------------------------------------------- thème, géométrie
    def _theme(self, *_a):
        self.police = police_mono(PX, 400)
        self.police_gras = police_mono(PX, 700)
        fm = QFontMetricsF(self.police)
        self.cw = max(1.0, fm.horizontalAdvance("M"))
        self.ch = max(1.0, float(round(fm.lineSpacing())))
        self.ascent = fm.ascent() + (self.ch - fm.lineSpacing()) / 2
        self._polices = {}
        self._fm = fm
        self._grille = {}
        self.pal = PALETTES["vif" if theme.est_vif() else "pale"]
        self.fond = QColor(self.pal["fond"])
        self.encre = QColor(self.pal["texte"])
        self._planifier_taille()
        self.update()

    def colonnes_lignes(self):
        cols = max(20, int((self.width() - 2 * self.PAD) // self.cw))
        lignes = max(5, int((self.height() - 2 * self.PAD) // self.ch))
        return cols, lignes

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._planifier_taille()

    def _planifier_taille(self):
        """L'écran prend la nouvelle taille tout de suite (dessin juste) ; le pty la reçoit 120 ms après le dernier
        changement (pendant qu'on tire la fenêtre, le shell ne reçoit pas 40 tailles)."""
        if self.session is None or not self.isVisible():
            return
        if self.colonnes_lignes() != self.session.taille:
            self._t_taille.start()

    def _envoyer_taille(self):
        if self.session is None or not self.isVisible():
            return
        cols, lignes = self.colonnes_lignes()
        self.session.redimensionner(cols, lignes)
        self.decalage = min(self.decalage, self._max_decalage())
        self.taille_change.emit(cols, lignes)
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if self.session is not None and self.colonnes_lignes() != self.session.taille:
            self._envoyer_taille()            # montrée : la taille juste tout de suite (pas d'image à la mauvaise taille)
        if self.hasFocus():
            self._demarrer_clignotement()

    def hideEvent(self, e):
        self._t_clignote.stop()               # page cachée : plus aucune minuterie (CPU au repos)
        super().hideEvent(e)

    def sizeHint(self):
        return QSize(int(80 * self.cw + 2 * self.PAD), int(24 * self.ch + 2 * self.PAD))

    # ---------------------------------------------------------------- session affichée
    def afficher(self, session):
        if session is self.session:
            return
        if self.session is not None:
            try:
                self.session.ecran_change.disconnect(self._ecran_change)
                self.session.change.disconnect(self._session_change)
            except (RuntimeError, TypeError):
                pass
        self.session = session
        self.decalage = 0
        self.selection = None
        self._curseur_peint = None
        if session is not None:
            session.ecran_change.connect(self._ecran_change)
            session.change.connect(self._session_change)
            if self.isVisible() and self.colonnes_lignes() != session.taille:
                self._envoyer_taille()
        self._demarrer_clignotement()
        self.update()

    def _session_change(self):
        self._demarrer_clignotement()
        self.update()

    def _ecran_change(self):
        """L'écran a changé : repeinte tout de suite si la dernière date de plus de REPEINTE_MS (frappe), sinon à la
        fin de cet intervalle (pendant un flot, la digestion garde ainsi la plus grande part du temps)."""
        if self._t_repeinte.isActive():
            return
        reste = REPEINTE_MS - (time.monotonic() - self._derniere_repeinte) * 1000
        if reste <= 0:
            self._repeindre()
        else:
            self._t_repeinte.start(int(reste) + 1)

    def _repeindre(self):
        """Repeint seulement les lignes que pyte a marquées (et l'ancienne / la nouvelle place du curseur)."""
        self._derniere_repeinte = time.monotonic()
        e = self.session.ecran if self.session is not None else None
        if e is None or not self.isVisible():
            if e is not None:
                e.dirty.clear()
            return
        if self.decalage:
            # l'historique défile sous l'œil : on reste sur la même ligne de texte
            self.decalage = min(self._max_decalage(), self.decalage)
            e.dirty.clear()
            self.update()
            return
        cur = (min(e.cursor.x, e.columns - 1), e.cursor.y)
        if not e.dirty and (self._curseur_peint == cur or self._curseur_peint is None and not self.session.ouverte):
            return                                     # rien de visible n'a changé (ex. même titre répété)
        self.curseur_visible = True                    # le curseur se montre quand l'écran change
        lignes = set(e.dirty)
        e.dirty.clear()
        if self._curseur_peint is not None:
            lignes.add(self._curseur_peint[1])
        lignes.add(e.cursor.y)
        if len(lignes) > e.lines // 2:
            self.update()
            return
        for y in lignes:
            self.update(QRect(0, int(self.PAD + y * self.ch) - 1, self.width(), int(self.ch) + 3))

    # ---------------------------------------------------------------- lignes affichées
    def _ecran(self):
        return self.session.ecran if self.session is not None else None

    def _max_decalage(self):
        e = self._ecran()
        return len(e.historique) if e is not None else 0

    def _ligne_totale(self, n):
        """Ligne n de l'ensemble « historique + écran » : liste de pyte.Char."""
        e = self._ecran()
        h = e.historique
        if n < len(h):
            return e.ligne_historique(n)
        return e.ligne(n - len(h))

    def _dans_grille(self, ch):
        """Le caractère tombe-t-il juste sur la grille s'il est dessiné dans une suite (ASCII, accents, cadres de la
        police) ? Sinon (emoji, idéogrammes, police de repli) il est dessiné seul, à sa case."""
        r = self._grille.get(ch)
        if r is None:
            r = len(ch) == 1 and (ch < "\x7f" or (self._fm.inFontUcs4(ord(ch)) and
                                                abs(self._fm.horizontalAdvance(ch) - self.cw) < .01))
            self._grille[ch] = r
        return r

    def _ligne_courte(self, n):
        """Ligne n sans les cases vides de la fin (peinture : on ne parcourt que ce qui est écrit)."""
        e = self._ecran()
        h = e.historique
        if n < len(h):
            return h[n][:e.columns]
        l = e.buffer[n - len(h)]
        if not l:
            return ()
        return list(map(l.__getitem__, range(min(max(l) + 1, e.columns))))

    def _effacer_annonce(self):
        """L'annonce « session … retrouvée » (montrée par la ligne d'état de la page) s'efface à la première frappe."""
        s = self.session
        if s is not None and s.annonce:
            s.annonce = None
            s.change.emit()

    def _peindre_selection(self, p, debut):
        sel = self._selection_normalisee()
        if sel is None:
            return
        (l0, c0), (l1, c1) = sel
        e = self._ecran()
        voile = theme.alpha(theme.c("accent"), .38)
        for n in range(max(l0, debut), min(l1, debut + e.lines - 1) + 1):
            a = c0 if n == l0 else 0
            b = c1 if n == l1 else e.columns - 1
            p.fillRect(QRectF(self.PAD + a * self.cw, self.PAD + (n - debut) * self.ch, (b - a + 1) * self.cw,
                              self.ch), voile)

    def lignes_visibles(self):
        e = self._ecran()
        debut = len(e.historique) - self.decalage
        return [(debut + i, self._ligne_totale(debut + i)) for i in range(e.lines)]

    def texte_visible(self):
        if self._ecran() is None:
            return ""
        return "\n".join("".join(c.data for c in l).rstrip() for _, l in self.lignes_visibles())

    # ---------------------------------------------------------------- dessin
    def _police(self, gras, italique, souligne, barre):
        k = (gras, italique, souligne, barre)
        f = self._polices.get(k)
        if f is None:
            f = QFont(self.police_gras if gras else self.police)
            f.setItalic(italique)
            f.setUnderline(souligne)
            f.setStrikeOut(barre)
            self._polices[k] = f
        return f

    def paintEvent(self, ev):
        self.images += 1
        p = QPainter(self)
        zone = ev.rect()
        vif = theme.est_vif()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(theme.c("bord" if vif else "carte_bord"), 1))
        p.setBrush(self.fond)
        ray = 0 if vif else 10
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), ray, ray)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        e = self._ecran()
        if e is None:
            p.setPen(self.encre)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Le paquet pyte manque : reconstruis l'appli.")
            p.end()
            return
        p.setFont(self.police)
        nom_theme = "vif" if theme.est_vif() else "pale"
        debut = len(e.historique) - self.decalage
        grille = self._dans_grille
        for i in range(e.lines):
            y = self.PAD + i * self.ch
            if y + self.ch < zone.top() or y > zone.bottom():
                continue
            cases = self._ligne_courte(debut + i)
            m = len(cases)
            x0 = 0
            while x0 < m:
                c0 = cases[x0]
                st = c0[1:]                            # style (fg, bg, gras, …) : un découpage de tuple, en C
                x1 = x0 + 1
                if grille(c0[0]):                      # morceau de même style, d'un seul trait
                    while x1 < m:
                        c = cases[x1]
                        if c[1:] != st or not grille(c[0]):
                            break
                        x1 += 1
                self._morceau(p, nom_theme, cases, x0, x1, y, st)
                x0 = x1
        self._peindre_selection(p, debut)
        self._curseur(p)
        if self.decalage > 0:                          # repère de défilement dans l'historique
            total = len(e.historique) + e.lines
            h = self.height() - 2 * self.PAD
            haut = (len(e.historique) - self.decalage) / total * h
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.alpha(theme.c("accent"), .6))
            p.drawRoundedRect(QRectF(self.width() - 6, self.PAD + haut, 3, max(18.0, e.lines / total * h)), 1.5, 1.5)
        p.end()

    def _couleurs(self, nom_theme, st):
        fg_nom, bg_nom, gras, _it, _so, _ba, inverse = st[:7]
        fg = couleur(fg_nom, self.encre, nom_theme)
        if gras and fg_nom in NOMS:                    # gras = couleur vive, comme les terminaux classiques
            fg = couleur("bright" + fg_nom, fg, nom_theme)
        bg = couleur(bg_nom, None, nom_theme) if bg_nom != "default" else None
        if inverse:
            fg, bg = (bg if bg is not None else self.fond), fg
        return fg, bg

    def _morceau(self, p, nom_theme, cases, x0, x1, y, st):
        fg, bg = self._couleurs(nom_theme, st)
        x = self.PAD + x0 * self.cw
        if bg is not None:
            p.fillRect(QRectF(x, y, (x1 - x0) * self.cw, self.ch), bg)
        txt = "".join([c[0] for c in cases[x0:x1]])
        if not txt.strip():
            return
        f = self._police(st[2], st[3], st[4], st[5])
        p.setFont(f)
        p.setPen(fg)
        p.drawText(QPointF(x, y + self.ascent), txt)

    def _curseur(self, p):
        """Bloc d'accent quand le terminal a le focus (le caractère dessous reste lisible), contour sinon."""
        e = self._ecran()
        s = self.session
        self._curseur_peint = None
        if s is None or not s.ouverte or e.cursor.hidden or self.decalage or not self.curseur_visible:
            return
        cx, cy = min(e.cursor.x, e.columns - 1), e.cursor.y
        r = QRectF(self.PAD + cx * self.cw, self.PAD + cy * self.ch, self.cw, self.ch)
        acc = theme.c("accent")
        if self.hasFocus():
            p.fillRect(r, acc)
            c = e.ligne(cy)[cx]
            if c.data.strip():
                p.setFont(self._police(c.bold, c.italics, False, False))
                p.setPen(self.fond)
                p.drawText(QPointF(r.x(), cy * self.ch + self.PAD + self.ascent), c.data)
        else:
            p.setPen(QPen(acc, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r.adjusted(.5, .5, -.5, -.5))
        self._curseur_peint = (cx, cy)

    # ---------------------------------------------------------------- curseur clignotant
    def _demarrer_clignotement(self):
        s = self.session
        if s is not None and s.ouverte and self.hasFocus() and self.isVisible():
            if not self._t_clignote.isActive():
                self._t_clignote.start()
        else:
            self._t_clignote.stop()
            self.curseur_visible = True

    def _clignoter(self):
        if self.session is None or not self.session.ouverte or not self.isVisible():
            self._t_clignote.stop()           # rien à faire clignoter : la minuterie s'arrête (CPU au repos)
            self.curseur_visible = True
            return
        self.curseur_visible = not self.curseur_visible
        self._maj_curseur()

    def _maj_curseur(self):
        e = self._ecran()
        if e is None:
            return
        self.update(QRect(int(self.PAD + e.cursor.x * self.cw) - 1, int(self.PAD + e.cursor.y * self.ch) - 1,
                          int(self.cw) + 3, int(self.ch) + 3))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.curseur_visible = True
        self._demarrer_clignotement()
        self._maj_curseur()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._t_clignote.stop()
        self.curseur_visible = True
        self._maj_curseur()

    # ---------------------------------------------------------------- clavier
    def focusNextPrevChild(self, suivant):
        return False                           # Tab va au shell (complétion), pas au widget suivant

    def event(self, e):
        # Toute touche va au shell avant les raccourcis de la fenêtre, sauf Ctrl+chiffre (onglets de la barre)
        if e.type() == e.Type.ShortcutOverride:
            ctrl_chiffre = (e.modifiers() & Qt.KeyboardModifier.ControlModifier) and Qt.Key.Key_0 <= e.key() <= Qt.Key.Key_9
            if not ctrl_chiffre:
                e.accept()
                return True
        return super().event(e)

    def keyPressEvent(self, e):
        K = Qt.Key
        mods = e.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        maj = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        touche = e.key()
        s = self.session
        if ctrl and touche in (K.Key_Tab, K.Key_Backtab):      # sortir du terminal au clavier
            super().focusNextPrevChild(not maj and touche == K.Key_Tab)
            return
        if ctrl and K.Key_0 <= touche <= K.Key_9 and not maj:  # Ctrl+chiffre : onglets de la fenêtre (barre)
            e.ignore()
            return
        if ctrl and maj and touche == K.Key_T:
            self.raccourci.emit("nouveau")
            return
        if ctrl and maj and touche == K.Key_W:
            self.raccourci.emit("fermer")
            return
        if ctrl and touche in (K.Key_PageUp, K.Key_PageDown):
            self.raccourci.emit("precedent" if touche == K.Key_PageUp else "suivant")
            return
        if ctrl and maj and touche == K.Key_C:
            self.copier()
            return
        if (ctrl and touche == K.Key_V) or (maj and touche == K.Key_Insert):
            self.coller()
            return
        if ctrl and not maj and touche == K.Key_C and self.selection is not None:
            self.copier()                          # comme Windows Terminal : Ctrl+C copie s'il y a une sélection
            self.selection = None
            self.update()
            return
        if maj and touche in (K.Key_PageUp, K.Key_PageDown):
            e_ = self._ecran()
            self.defiler(((e_.lines if e_ else 24) - 1) * (1 if touche == K.Key_PageUp else -1))
            return
        if s is None or not s.ouverte:
            if touche in (K.Key_Return, K.Key_Enter) and s is not None and not s.occupee:
                self.demande_connexion.emit()
            return
        d = touche_vers_octets(touche, mods, e.text(), self._ecran() is not None and self._ecran().mode_prive(1))
        if d:
            self._effacer_annonce()
            self.frappe.emit()
            if self.selection is not None:
                self.selection = None
                self.update()
            if self.decalage:
                self.decalage = 0
                self.update()
            s.envoyer(d)

    def inputMethodEvent(self, e):
        if e.commitString() and self.session is not None and self.session.ouverte:
            self.session.envoyer(e.commitString().encode("utf-8"))
        e.accept()

    # ---------------------------------------------------------------- défilement
    def defiler(self, n):
        avant = self.decalage
        self.decalage = max(0, min(self._max_decalage(), self.decalage + n))
        if self.decalage != avant:
            self.update()

    def wheelEvent(self, e):
        pas = e.angleDelta().y() / 120.0
        ec = self._ecran()
        if ec is not None and ec.alterne is not None and self.session.ouverte:
            n = int(abs(pas) * 3)              # écran alternatif (less, htop…) : la molette envoie des flèches
            self.session.envoyer((b"\x1b[A" if pas > 0 else b"\x1b[B") * n)
        else:
            self.defiler(int(round(pas * 3)))
        e.accept()

    # ---------------------------------------------------------------- sélection, copier / coller
    def _case(self, pos):
        e = self._ecran()
        col = int(max(0, min(e.columns - 1, (pos.x() - self.PAD) // self.cw)))
        li = int(max(0, min(e.lines - 1, (pos.y() - self.PAD) // self.ch)))
        return len(e.historique) - self.decalage + li, col

    def _selection_normalisee(self):
        if self.selection is None:
            return None
        a, b = self.selection
        return (a, b) if a <= b else (b, a)

    def mousePressEvent(self, e):
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self._ecran() is None:
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._sel_debut = self._case(e.position())
            if self.selection is not None:
                self.selection = None
                self.update()
        elif e.button() == Qt.MouseButton.RightButton:
            t = e.timestamp()
            deuxieme = 0 <= t - self._appui_droit < QGuiApplication.styleHints().mouseDoubleClickInterval()
            self._appui_droit = -1e12 if deuxieme else t      # un 3e appui rapide est un nouveau geste
            if deuxieme:
                return                                        # 2e appui d'un double clic droit : déjà traité
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._menu(e.globalPosition().toPoint())
            else:
                self.clic_droit()

    def mouseMoveEvent(self, e):
        if self._sel_debut is not None and e.buttons() & Qt.MouseButton.LeftButton:
            fin = self._case(e.position())
            if fin != self._sel_debut:
                self.selection = (self._sel_debut, fin)
                self.update()

    def mouseReleaseEvent(self, e):
        self._sel_debut = None

    def mouseDoubleClickEvent(self, e):
        """Double-clic (gauche) : sélectionne le mot (adresse, chemin…). Le double clic droit ne fait rien de plus."""
        if self._ecran() is None or e.button() != Qt.MouseButton.LeftButton:
            return
        n, x = self._case(e.position())
        ligne = self._ligne_totale(n)
        sep = " \t\"'()[]{}<>|;,"
        if x >= len(ligne) or ligne[x].data in sep:
            return
        a = x
        while a > 0 and ligne[a - 1].data not in sep:
            a -= 1
        b = x
        while b < len(ligne) - 1 and ligne[b + 1].data not in sep:
            b += 1
        self.selection = ((n, a), (n, b))
        self.update()

    def texte_selection(self):
        sel = self._selection_normalisee()
        if sel is None or self._ecran() is None:
            return ""
        (l0, c0), (l1, c1) = sel
        morceaux = []
        for n in range(l0, l1 + 1):
            ligne = self._ligne_totale(n)
            a = c0 if n == l0 else 0
            b = c1 if n == l1 else len(ligne) - 1
            morceaux.append("".join(c.data for c in ligne[a:b + 1]).rstrip())
        return "\n".join(morceaux)

    def clic_droit(self):
        """J23 : copier la sélection (puis l'effacer) s'il y en a une, sinon coller (comme Ctrl+V). Rend le geste fait :
        « copie », « collage » ou "" (rien à coller, session fermée)."""
        if self.selection is not None:
            self.copier()
            self.selection = None
            self.update()
            return "copie"
        s = self.session
        if s is None or not s.ouverte or not QGuiApplication.clipboard().text():
            return ""
        self.coller()
        return "collage"

    def copier(self):
        txt = self.texte_selection()
        if txt:
            QGuiApplication.clipboard().setText(txt)
        return txt

    def coller(self, txt=None):
        s = self.session
        if txt is None:
            txt = QGuiApplication.clipboard().text()
        if not txt or s is None or not s.ouverte:
            return
        txt = txt.replace("\r\n", "\r").replace("\n", "\r")
        # les marques du collage encadré sont retirées du texte : sinon « …ESC[201~commande\r » sortirait du
        # collage et s'exécuterait
        txt = txt.replace("\x1b[200~", "").replace("\x1b[201~", "")
        d = txt.encode("utf-8")
        if self._ecran() is not None and self._ecran().mode_prive(2004):      # collage « encadré » (bash, claude)
            d = b"\x1b[200~" + d + b"\x1b[201~"
        self.decalage = 0
        s.envoyer(d)

    def effacer(self):
        e = self._ecran()
        if e is not None:
            e.reset()
            e.historique.clear()
            e.alterne = None
        self.decalage = 0
        self.selection = None
        self.update()

    def _menu(self, pos):
        self.menu().exec(pos)

    def menu(self):
        """Menu de Maj + clic droit (J23 : construit à part pour être essayé sans exec)."""
        m = QMenu(self)
        a = m.addAction("Copier", self.copier)
        a.setEnabled(self.selection is not None)
        a = m.addAction("Coller", self.coller)
        a.setEnabled(self.session is not None and self.session.ouverte and bool(QGuiApplication.clipboard().text()))
        m.addSeparator()
        m.addAction("Effacer l'écran", self.effacer)
        return m
