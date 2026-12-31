"""Listes de l'appli 3.0 : la liste dessinée (Tableau) et la règle d'ordre commune à toutes les listes classées.

Règle d'ordre (une seule, codée ici ; Processus, top 5 de la Vue d'ensemble, « Ce qui consomme » la suivent) :
  1. Gelée tant que la souris est sur la liste ou qu'une confirmation d'arrêt est en cours : aucune ligne ne bouge ;
     un élément disparu reste à sa place (« terminé ») ; un nouveau s'ajoute en bas.
  2. Sinon, reclassée à chaque relevé avec un écart minimal : une ligne ne change de place que si sa valeur a bougé
     de plus de `ecart` depuis qu'elle a été placée (un vrai pic remonte en tête au relevé suivant ; un bruit de
     0,3 point ne fait rien sauter) ; les terminés sont retirés.
  3. Un tri demandé (clic d'en-tête, ouverture de l'onglet) classe tout, sans écart.
  Pourquoi un écart « depuis la place » plutôt qu'entre voisins (échanges de voisins à chaque relevé, version V du
  J3) : une ligne qui doit monter de 200 places le fait en un relevé (tri stable sur la valeur de placement), au
  lieu d'une place par passe.

Une seule durée de confirmation pour tous les « Arrêter » : CONFIRMATION_S.
"""
from typing import NamedTuple

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QScrollBar, QSizePolicy, QToolTip, QWidget

from . import theme

CONFIRMATION_S = 6               # « Confirmer » revient à « Arrêter » au bout de 6 s (Processus et Vue d'ensemble)
ECART_ORDRE = 5.0                # points de processeur : en dessous, une ligne garde sa place (un pic passe)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class OrdreStable(object):
    """Ordre affiché d'une liste classée (règle d'ordre ci-dessus). Clés quelconques (hachables) ; valeurs triables
    (nombres : écart minimal ; textes, tuples : exactes)."""

    def __init__(self, ecart=ECART_ORDRE):
        self.ecart = ecart
        self.cles = []                 # ordre affiché
        self.termines = set()          # affichées mais absentes du dernier relevé (seulement pendant le gel)
        self._place = {}               # clé -> valeur au moment où la ligne a été placée

    def _proche(self, v, p, ecart):
        if _num(v) and _num(p):
            return abs(v - p) <= ecart
        return v == p

    def reclasser(self, valeurs, desc=True, gele=False, complet=False, ecart=None):
        """valeurs : {clé: valeur} des éléments vivants. Rend la liste des clés dans l'ordre affiché."""
        ecart = self.ecart if ecart is None else ecart
        connus = set(self.cles)
        nouveaux = [k for k in valeurs if k not in connus]
        if gele and not complet:
            for k in nouveaux:
                self._place[k] = valeurs[k]
            self.termines = {k for k in self.cles if k not in valeurs}
            self.cles = self.cles + sorted(nouveaux, key=self._place.__getitem__, reverse=desc)
            return self.cles
        base = [k for k in self.cles if k in valeurs] + nouveaux
        place = {}
        for k in base:
            v, p = valeurs[k], self._place.get(k)
            place[k] = p if (not complet and k in self._place and self._proche(v, p, ecart)) else v
        self._place = place
        self.termines = set()
        self.cles = sorted(base, key=place.__getitem__, reverse=desc)     # tri stable : l'ordre d'avant départage
        return self.cles

    def retirer(self, cles):
        """Retire des clés (lignes terminées que la page ne veut plus montrer)."""
        cles = set(cles)
        self.cles = [k for k in self.cles if k not in cles]
        self.termines -= cles
        for k in cles:
            self._place.pop(k, None)


# ------------------------------------------------------------------------------------------------ liste dessinée
_AL_G = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_AL_D = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_AL_C = Qt.AlignmentFlag.AlignCenter
_COUPER = Qt.TextElideMode.ElideRight

TEXTE_PILULE = {"accent": "primaire", "ok": "ok_txt", "attention": "att_txt", "danger": "danger_txt",
                "eteint": "eteint_txt"}     # pâle : jeton du fond de la pilule -> jeton de son texte


def texte_coupe(texte, fm, largeur):
    """Texte d'une cellule : entier s'il tient, sinon coupé et terminé par « … » (toutes les colonnes)."""
    return fm.elidedText(texte, _COUPER, largeur) if fm.horizontalAdvance(texte) > largeur else texte


class Colonne(NamedTuple):
    cle: str
    titre: str
    largeur: int = 0          # 0 = prend le reste (une seule colonne élastique)
    al: str = "g"             # g | d
    triable: bool = True
    cache_sous: int = 0       # colonne masquée si la liste est plus étroite que ça (px)


def signature(l):
    """Ce qui se voit d'une ligne : si rien ne change, elle n'est pas repeinte."""
    return (tuple(sorted((l.get("cellules") or {}).items())), bool(l.get("gris")),
            tuple(sorted((l.get("pilules") or {}).items())), tuple(sorted((l.get("tons") or {}).items())),
            l.get("niveau"), l.get("enfants"), l.get("deplie"), l.get("fort"))


class LignesParesseuses(object):
    """Suite de lignes fabriquées à la demande (seules les lignes peintes ou lues sont construites) : un relevé de
    230 processus ne fabrique que la vingtaine de lignes visibles. Même interface qu'une liste pour Tableau."""

    def __init__(self, cles, fabrique):
        self.cles = list(cles)
        self.fabrique = fabrique
        self._faites = {}

    def __len__(self):
        return len(self.cles)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self.cles)))]
        if i < 0:
            i += len(self.cles)
        if not 0 <= i < len(self.cles):
            raise IndexError(i)
        l = self._faites.get(i)
        if l is None:
            l = self._faites[i] = self.fabrique(self.cles[i])
        return l

    def __iter__(self):
        return (self[i] for i in range(len(self.cles)))

    def __bool__(self):
        return bool(self.cles)


class Tableau(QWidget):
    """Liste dessinée (en-tête cliquable, lignes de hauteur fixe, sélection, survol, barre de défilement).

    L'ORDRE des lignes appartient à l'appelant (definir, avec OrdreStable) : le tableau ne trie jamais seul. Une
    ligne est un dict : cle (identité), cellules {colonne: texte}, tons {colonne: jeton}, pilules {colonne: (texte, jeton)},
    gris (terminé), niveau / enfants / deplie (arbre), fort (gras).
    """
    choisi = Signal(object)
    active = Signal(object)
    tri_demande = Signal(str)
    basculer = Signal(object)

    def __init__(self, colonnes, parent=None, arbre=False):
        super().__init__(parent)
        self.colonnes = list(colonnes)
        self.arbre = arbre
        self.lignes = []
        self._index = {}
        self.selection = None
        self.survol = -1
        self.souris_dessus = False    # règle d'ordre : liste gelée tant que la souris est dessus
        self.tri = None               # (colonne, décroissant)
        self.vide = "Chargement…"
        self._peint = {}              # index -> (clé, signature) des lignes déjà peintes
        self._etat_peint = None       # ce qui oblige à tout repeindre s'il change (nombre, défilement, sélection…)
        self.nb_lignes_peintes = 0
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.barre = QScrollBar(Qt.Orientation.Vertical, self)
        self.barre.valueChanged.connect(lambda _v: self.update())
        self.barre.hide()
        theme.coller(self, self._theme)
        self._theme()

    # ---- apparence
    def _theme(self, *_a):
        self.f = theme.police("texte", 13, 500)
        self.f_fort = theme.police("texte", 13, 650)
        self.f_mono = theme.police("mono", 13, 500)
        self.f_tete = theme.police("texte", 12, 600 if not theme.est_vif() else 500)
        self.f_pilule = theme.police("texte", 11.5, 600 if not theme.est_vif() else 500)
        self.fm, self.fm_fort = QFontMetricsF(self.f), QFontMetricsF(self.f_fort)
        self.fm_mono = QFontMetricsF(self.f_mono)
        self.fm_pilule = QFontMetricsF(self.f_pilule)
        self._couleurs = {}
        self.h_ligne = theme.m("ligne_h") - (10 if not theme.compact() else 8)
        self.h_tete = 28
        self._placer_barre()
        self.update()

    def minimum_lignes(self, n):
        self.setMinimumHeight(self.h_tete + n * self.h_ligne)

    # ---- données
    def definir(self, lignes):
        """lignes : liste de dicts, ou LignesParesseuses (fabriquées seulement quand elles sont peintes)."""
        if isinstance(lignes, LignesParesseuses):
            self.lignes = lignes
            self._index = {k: i for i, k in enumerate(lignes.cles)}
        else:
            self.lignes = list(lignes)
            self._index = {l["cle"]: i for i, l in enumerate(self.lignes)}
        self._placer_barre()
        self._repeindre_change()

    def _etat(self):
        return (len(self.lignes), self.barre.value(), self.barre.isVisible(), self.width(), self.height(),
                self.selection, self.survol, self.tri, self.vide if not self.lignes else None)

    def _repeindre_change(self):
        """Repeint seulement les lignes visibles dont le texte a changé (un relevé toutes les 2 s ne change souvent
        que quelques CPU) ; tout, si la forme de la liste a changé."""
        if self._etat_peint != self._etat() or not self.isVisible():
            self.update()
            return
        premier, dernier = self._visibles()
        for i in range(premier, dernier):
            l = self.lignes[i]
            if self._peint.get(i) != (l["cle"], signature(l)):
                self.update(0, int(self.y_de(i)), self.width(), self.h_ligne)

    def _visibles(self):
        h = self.h_ligne
        premier = max(0, self.barre.value() // h)
        dernier = min(len(self.lignes), (self.barre.value() + self.height() - self.h_tete) // h + 1)
        return premier, dernier

    def definir_tri(self, col, desc):
        self.tri = (col, desc)
        self.update()

    def ligne(self, cle):
        i = self._index.get(cle)
        return None if i is None else self.lignes[i]

    def choisir(self, cle, emettre=True, montrer=True):
        if cle == self.selection:
            return
        self.selection = cle
        if montrer:
            self.montrer(cle)
        self.update()
        if emettre:
            self.choisi.emit(cle)

    def montrer(self, cle):
        i = self._index.get(cle)
        if i is None:
            return
        haut, bas = i * self.h_ligne, (i + 1) * self.h_ligne
        zone = self.height() - self.h_tete
        if haut < self.barre.value():
            self.barre.setValue(haut)
        elif bas > self.barre.value() + zone:
            self.barre.setValue(bas - zone)

    # ---- géométrie
    def _placer_barre(self):
        total = len(self.lignes) * self.h_ligne
        zone = max(0, self.height() - self.h_tete)
        exc = max(0, total - zone)
        self.barre.setRange(0, exc)
        self.barre.setPageStep(max(1, zone))
        self.barre.setSingleStep(self.h_ligne)
        self.barre.setVisible(exc > 0)
        self.barre.setGeometry(self.width() - 10, self.h_tete, 10, max(0, self.height() - self.h_tete))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer_barre()

    def largeur_utile(self):
        return self.width() - (12 if self.barre.isVisible() else 0)

    def colonnes_visibles(self):
        """[(colonne, x, largeur)] selon la largeur : les colonnes « cache_sous » disparaissent d'abord ; la colonne
        élastique prend le reste."""
        W = self.largeur_utile()
        cols = [c for c in self.colonnes if not c.cache_sous or W >= c.cache_sous]
        ecart = 14
        fixe = sum(c.largeur for c in cols if c.largeur) + ecart * (len(cols) - 1)
        elastique = max(90, W - fixe)
        res, x = [], 0
        for c in cols:
            l = c.largeur or elastique
            res.append((c, x, l))
            x += l + ecart
        return res

    def ligne_a(self, y):
        """Index de la ligne sous y (coordonnées du widget), ou -1 (en-tête, vide)."""
        if y < self.h_tete:
            return -1
        i = int((y - self.h_tete + self.barre.value()) // self.h_ligne)
        return i if 0 <= i < len(self.lignes) else -1

    def y_de(self, i):
        return self.h_tete + i * self.h_ligne - self.barre.value()

    def _colonne_a(self, x):
        for c, cx, l in self.colonnes_visibles():
            if cx - 7 <= x < cx + l + 7:
                return c
        return None

    # ---- peinture
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        W = self.largeur_utile()
        cols = self.colonnes_visibles()
        vif = theme.est_vif()
        zone = e.rect()
        if zone.top() < self.h_tete:
            self._peindre_tete(p, cols, W, vif)
        self._etat_peint = self._etat()
        p.setClipRect(QRectF(0, self.h_tete, W, self.height() - self.h_tete).intersected(QRectF(zone)))
        if not self.lignes:
            self._peint = {}
            p.setFont(self.f)
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(0, self.h_tete, W, min(120, self.height() - self.h_tete)),
                       Qt.AlignmentFlag.AlignCenter, self.vide)
            p.end()
            return
        h = self.h_ligne
        premier, dernier = self._visibles()
        if zone.top() > self.h_tete or zone.bottom() < self.height() - 1:      # repeinte partielle
            premier = max(premier, int((zone.top() - self.h_tete + self.barre.value()) // h))
            dernier = min(dernier, int((zone.bottom() - self.h_tete + self.barre.value()) // h) + 1)
        else:
            self._peint = {}
        sep = QPen(theme.c("bord"), 1)
        if vif:
            sep.setStyle(Qt.PenStyle.CustomDashLine)
            sep.setDashPattern([3, 3])
        for i in range(premier, dernier):
            l = self.lignes[i]
            y = self.y_de(i)
            r = QRectF(0, y, W, h)
            choisi = l["cle"] == self.selection
            if choisi:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.alpha(theme.c("accent"), .16 if not vif else .14))
                if vif:
                    p.drawRect(r)
                    p.setBrush(theme.c("accent"))
                    p.drawRect(QRectF(0, y, 2, h))
                else:
                    p.drawRoundedRect(r.adjusted(-6, 1, 0, -1), 8, 8)
            elif i == self.survol:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.alpha(theme.c("texte"), .045))
                if vif:
                    p.drawRect(r)
                else:
                    p.drawRoundedRect(r.adjusted(-6, 1, 0, -1), 8, 8)
            if i > 0:
                p.setPen(sep)
                p.drawLine(QPointF(0, y + .5), QPointF(W, y + .5))
            self._peindre_ligne(p, l, cols, y, h)
            self._peint[i] = (l["cle"], signature(l))
            self.nb_lignes_peintes += 1
        p.end()

    def _peindre_tete(self, p, cols, W, vif):
        p.setFont(self.f_tete)
        for c, x, l in cols:
            actif = self.tri is not None and self.tri[0] == c.cle
            p.setPen(theme.c("accent_txt") if actif else theme.c("discret" if vif else "doux"))
            titre = c.titre
            if actif:
                titre = (titre + (" ▾" if self.tri[1] else " ▴")) if c.al == "g" else ((("▾ " if self.tri[1]
                                                                                       else "▴ ")) + titre)
            al = (Qt.AlignmentFlag.AlignRight if c.al == "d" else Qt.AlignmentFlag.AlignLeft) | \
                Qt.AlignmentFlag.AlignVCenter
            p.drawText(QRectF(x, 0, l, self.h_tete), al, titre)
        p.setPen(QPen(theme.c("bord"), 1))
        p.drawLine(QPointF(0, self.h_tete - .5), QPointF(W, self.h_tete - .5))

    def _peindre_ligne(self, p, l, cols, y, h):
        """Peinture d'une ligne : couleurs, polices et métriques prises dans les caches du thème (cette fonction
        tourne pour chaque ligne visible à chaque relevé : pas d'accès aux énumérations Qt ni d'objet recréé)."""
        gris = l.get("gris")
        pilules = l.get("pilules") or {}
        cellules = l.get("cellules") or {}
        tons = l.get("tons") or {}
        couleurs = self._couleurs
        police_courante = None
        for k, (c, x, lc) in enumerate(cols):
            pil = pilules.get(c.cle)
            if pil:
                self._pilule(p, x, y, h, pil[0], "eteint" if gris else pil[1])
                police_courante = None
                continue
            texte = cellules.get(c.cle, "")
            if not texte:
                continue
            dx = 0
            if k == 0 and self.arbre:
                dx = 18 * int(l.get("niveau", 0))
                if l.get("enfants"):
                    self._chevron(p, x + dx, y, h, bool(l.get("deplie")), gris)
                dx += 18
            jeton = "eteint_txt" if gris else (tons.get(c.cle) or ("texte" if k == 0 else "doux"))
            coul = couleurs.get(jeton)
            if coul is None:
                coul = couleurs[jeton] = theme.c(jeton)
            p.setPen(coul)
            f, fm = (self.f_fort, self.fm_fort) if (k == 0 and l.get("fort")) else \
                ((self.f_mono, self.fm_mono) if c.al == "d" else (self.f, self.fm))
            if f is not police_courante:
                p.setFont(f)
                police_courante = f
            largeur = max(0, lc - dx)
            p.drawText(QRectF(x + dx, y, largeur, h), _AL_D if c.al == "d" else _AL_G, texte_coupe(texte, fm, largeur))

    def _chevron(self, p, x, y, h, deplie, gris):
        p.save()
        p.setPen(QPen(theme.c("eteint" if gris else "doux"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        cx, cy = x + 6, y + h / 2
        if deplie:
            p.drawPolyline([QPointF(cx - 4, cy - 2), QPointF(cx, cy + 2), QPointF(cx + 4, cy - 2)])
        else:
            p.drawPolyline([QPointF(cx - 2, cy - 4), QPointF(cx + 2, cy), QPointF(cx - 2, cy + 4)])
        p.restore()

    def _pilule(self, p, x, y, h, texte, jeton):
        coul = self._couleurs.get(jeton)
        if coul is None:
            coul = self._couleurs[jeton] = theme.c(jeton)
        p.setFont(self.f_pilule)
        if theme.est_vif():
            p.setPen(coul)
            p.drawText(QRectF(x, y, self.fm_pilule.horizontalAdvance(texte) + 24, h), _AL_G, f"[{texte}]")
            return
        w = self.fm_pilule.horizontalAdvance(texte) + 16
        r = QRectF(x, y + (h - 20) / 2, w, 20)
        p.setPen(QPen(theme.alpha(coul, .45), 1))
        p.setBrush(theme.alpha(coul, .13))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(theme.c(TEXTE_PILULE.get(jeton, jeton)))      # D5 : texte lisible (≥ 4,5:1 ou 3:1 grisé)
        p.drawText(r, _AL_C, texte)

    # ---- souris et clavier (rien ne bouge : survol = peinture seulement)
    def mouseMoveEvent(self, e):
        i = self.ligne_a(e.position().y())
        if i != self.survol:
            self.survol = i
            self.update()
        c = self._colonne_a(e.position().x()) if e.position().y() < self.h_tete else None
        main = i >= 0 or (c is not None and c.triable)
        self.setCursor(Qt.CursorShape.PointingHandCursor if main else Qt.CursorShape.ArrowCursor)

    def enterEvent(self, e):
        self.souris_dessus = True
        super().enterEvent(e)

    def hideEvent(self, e):
        """D8 (J6) : une liste cachée (changement d'onglet sans sortie de la souris) n'a ni survol ni gel."""
        self.souris_dessus = False
        if self.survol != -1:
            self.survol = -1
            self.update()
        super().hideEvent(e)

    def leaveEvent(self, e):
        self.souris_dessus = False
        if self.survol != -1:
            self.survol = -1
            self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus()
        x, y = e.position().x(), e.position().y()
        if y < self.h_tete:
            c = self._colonne_a(x)
            if c is not None and c.triable:
                self.tri_demande.emit(c.cle)
            return
        i = self.ligne_a(y)
        if i < 0:
            return
        l = self.lignes[i]
        if self.arbre and l.get("enfants"):
            x0 = 18 * int(l.get("niveau", 0))
            if x0 - 4 <= x <= x0 + 18:
                self.basculer.emit(l["cle"])
                return
        self.choisir(l["cle"])

    def mouseDoubleClickEvent(self, e):
        i = self.ligne_a(e.position().y())
        if i < 0:
            return
        l = self.lignes[i]
        if self.arbre and l.get("enfants"):
            self.basculer.emit(l["cle"])
        else:
            self.active.emit(l["cle"])

    def wheelEvent(self, e):
        if not self.barre.isVisible():
            e.ignore()
            return
        self.barre.setValue(self.barre.value() - int(e.angleDelta().y() / 120 * 3 * self.h_ligne))
        i = self.ligne_a(e.position().y())
        if i != self.survol:
            self.survol = i
        self.update()

    def keyPressEvent(self, e):
        if not self.lignes:
            return super().keyPressEvent(e)
        i = self._index.get(self.selection, -1)
        pas = max(1, (self.height() - self.h_tete) // self.h_ligne - 1)
        k = e.key()
        cible = None
        if k == Qt.Key.Key_Down:
            cible = min(len(self.lignes) - 1, i + 1)
        elif k == Qt.Key.Key_Up:
            cible = max(0, i - 1) if i >= 0 else 0
        elif k == Qt.Key.Key_PageDown:
            cible = min(len(self.lignes) - 1, i + pas)
        elif k == Qt.Key.Key_PageUp:
            cible = max(0, i - pas)
        elif k == Qt.Key.Key_Home:
            cible = 0
        elif k == Qt.Key.Key_End:
            cible = len(self.lignes) - 1
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and i >= 0:
            self.active.emit(self.selection)
            return
        elif self.arbre and k in (Qt.Key.Key_Left, Qt.Key.Key_Right) and i >= 0:
            l = self.lignes[i]
            if l.get("enfants") and bool(l.get("deplie")) == (k == Qt.Key.Key_Left):
                self.basculer.emit(l["cle"])
            return
        if cible is None:
            return super().keyPressEvent(e)
        self.choisir(self.lignes[cible]["cle"])

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:           # texte complet d'une cellule coupée par « … »
            i = self.ligne_a(e.pos().y())
            c = self._colonne_a(e.pos().x())
            t = ""
            if i >= 0 and c is not None:
                l = self.lignes[i]
                t = (l.get("bulles") or {}).get(c.cle) or (l.get("cellules") or {}).get(c.cle, "")
            if t:
                QToolTip.showText(e.globalPos(), t, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

