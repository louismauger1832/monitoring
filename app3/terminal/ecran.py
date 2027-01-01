"""Écran du terminal (pyte), couleurs ANSI accordées aux thèmes pâle / vif, traduction des touches (repris de la 2.0).

    Ecran(cols, lignes)          pyte.Screen + historique (défilement) + écran alternatif (?47 / ?1047 / ?1049)
    PALETTES["pale" | "vif"]     fond, texte, 16 couleurs ANSI
    couleur(nom, defaut, theme)  QColor d'une couleur pyte (« red », « brightred », « ff8700 », « default »)
    touche_vers_octets(...)      touche Qt -> octets xterm
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
from collections import defaultdict, deque
from copy import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

try:
    import pyte
    from pyte.screens import Margins, StaticDefaultDict
except Exception:   # noqa: BLE001  (paquet absent : la vue le dit)
    pyte = None

HISTORIQUE = 5000             # lignes gardées pour le défilement (claude écrit beaucoup)

if pyte is not None:
    class Ecran(pyte.Screen):
        """pyte.Screen + historique des lignes sorties par le haut + écran alternatif (pyte 0.8 l'ignore)."""

        def __init__(self, cols, lignes, historique=HISTORIQUE):
            super().__init__(cols, lignes)
            self.historique = deque(maxlen=historique)
            self.alterne = None             # (buffer, curseur) de l'écran principal pendant l'écran alternatif
            self.repondre = None            # fonction(str) : réponses du terminal (position du curseur, attributs)
            self.sur_titre = None           # fonction(str) : titre de fenêtre posé par le shell (OSC 0 / 2)
            self.titre = ""
            self._partages = {}             # caractères partagés de l'historique
            self.alterne_permis = True      # faux sous tmux : son écran alternatif reste l'écran principal

        def index(self):
            m = self.margins
            if self.alterne is None and self.cursor.y == (m.bottom if m else self.lines - 1) and (m is None or m.top == 0):
                ligne = self.buffer[0]
                if ligne:
                    # ligne pour l'historique : tuple coupé après la dernière case écrite, caractères partagés (un
                    # « a » rouge n'existe qu'une fois) : 5000 lignes d'un gros `cat` tiennent en quelques Mo
                    cases = list(map(ligne.__getitem__, range(min(max(ligne) + 1, self.columns))))
                    p = self._partages
                    if len(p) > 20000:
                        p.clear()
                    self.historique.append(tuple(map(p.setdefault, cases, cases)))
                else:
                    self.historique.append(())
            super().index()

        def ligne_historique(self, i):
            """Ligne i de l'historique, à la largeur actuelle (complétée par des cases vides)."""
            l = self.historique[i]
            n = self.columns
            return list(l[:n]) + [self.default_char] * (n - len(l)) if len(l) < n else list(l[:n])

        def _alterner(self, oui):
            if not self.alterne_permis:
                return
            if oui and self.alterne is None:
                self.alterne = (self.buffer, copy(self.cursor))
                self.buffer = defaultdict(lambda: StaticDefaultDict(self.default_char))
                self.dirty.update(range(self.lines))
            elif not oui and self.alterne is not None:
                self.buffer, curseur = self.alterne
                self.alterne = None
                self.cursor.x, self.cursor.y = min(curseur.x, self.columns - 1), min(curseur.y, self.lines - 1)
                self.dirty.update(range(self.lines))

        def set_mode(self, *modes, **kwargs):
            if kwargs.get("private") and any(m in (47, 1047, 1049) for m in modes):
                self._alterner(True)
                modes = tuple(m for m in modes if m not in (47, 1047, 1049))
                if not modes:
                    return
            super().set_mode(*modes, **kwargs)

        def reset_mode(self, *modes, **kwargs):
            if kwargs.get("private") and any(m in (47, 1047, 1049) for m in modes):
                self._alterner(False)
                modes = tuple(m for m in modes if m not in (47, 1047, 1049))
                if not modes:
                    return
            super().reset_mode(*modes, **kwargs)

        def write_process_input(self, data):
            if self.repondre is not None:
                self.repondre(data)

        def set_title(self, param):
            if param == self.titre:
                return                      # même titre (claude le répète) : aucune repeinte
            self.titre = param
            if self.sur_titre is not None:
                self.sur_titre(param)

        def mode_prive(self, n):
            return (n << 5) in self.mode

        def sauver_curseur(self, *_a, **_k):
            """CSI s (pyte passe un paramètre 0 que save_cursor n'accepte pas)."""
            self.save_cursor()

        def remettre_curseur(self, *_a, **_k):
            """CSI u."""
            self.restore_cursor()

        def scroll_up(self, n=1, **_k):
            """CSI S : le contenu de la zone de défilement monte de n lignes (pyte 0.8 ne le gère pas)."""
            haut, bas = self.margins or Margins(0, self.lines - 1)
            x, y = self.cursor.x, self.cursor.y
            self.cursor.y = bas
            for _ in range(max(1, min(int(n or 1), self.lines))):
                self.index()
            self.cursor.x, self.cursor.y = x, y

        def scroll_down(self, n=1, **_k):
            """CSI T : le contenu descend de n lignes."""
            haut, bas = self.margins or Margins(0, self.lines - 1)
            x, y = self.cursor.x, self.cursor.y
            self.cursor.y = haut
            for _ in range(max(1, min(int(n or 1), self.lines))):
                self.reverse_index()
            self.cursor.x, self.cursor.y = x, y

        def ligne(self, y):
            """Liste des pyte.Char de la ligne y de l'écran (longueur = colonnes)."""
            l = self.buffer[y]
            return [l[x] for x in range(self.columns)]

    class Flux(pyte.ByteStream):
        """pyte.ByteStream + CSI s / CSI u (sauver / remettre le curseur, comme xterm) et CSI S / CSI T (défiler) :
        sans eux, un programme qui écrit ailleurs puis revient laisse la suite au mauvais endroit."""
        csi = dict(pyte.ByteStream.csi, s="sauver_curseur", u="remettre_curseur", S="scroll_up", T="scroll_down")

        # Règle : une séquence que l'écran ne comprend pas n'a AUCUN effet (ni réponse, ni dessin, ni curseur).
        # pyte 0.8 saute le préfixe d'une séquence CSI « < = > » et l'exécute comme la commande sans préfixe :
        # ESC[>c (identité secondaire, demandée par tmux) recevait la réponse de ESC[c, que tmux tapait alors dans le
        # shell (« ^[[?6c … 6c ») ; ESC[>4;1m (vim, claude) aurait mis souligné + gras, ESC[>1u déplacé le curseur.
        # Ces séquences sont donc retirées ENTIÈRES avant pyte, même coupées entre deux morceaux (état gardé).
        PREFIXES_IGNORES = b"<=>"

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._attente = b""     # « ESC » ou « ESC [ » gardés tant qu'on ne sait pas si la séquence est ignorée
            self._ignore = False    # dans une séquence ignorée : tout est jeté jusqu'à l'octet final (0x40 à 0x7E)

        def feed(self, data):
            """Saute d'un ESC au suivant (bytes.find, en C) : le texte entre deux séquences passe sans être examiné."""
            sortie = []
            i, n = 0, len(data)
            att = self._attente
            while i < n:
                if self._ignore:                        # jeter jusqu'à l'octet final (0x40 à 0x7E) ou un nouvel ESC
                    o = data[i]
                    i += 1
                    if o == 0x1B:
                        self._ignore, att = False, b"\x1b"
                    elif 0x40 <= o <= 0x7E:
                        self._ignore = False
                    continue
                if att:                                 # « ESC » ou « ESC [ » gardé du morceau précédent
                    o = data[i]
                    if att == b"\x1b":
                        if o == 0x5B:
                            att = b"\x1b["
                            i += 1
                            continue
                        sortie.append(att)
                        att = b""
                        continue                        # cet octet est relu normalement
                    att = b""                           # att == ESC [
                    if o in self.PREFIXES_IGNORES:
                        self._ignore = True
                        i += 1
                        continue
                    sortie.append(b"\x1b[")
                    continue
                j = data.find(b"\x1b", i)
                if j < 0:
                    sortie.append(data[i:])
                    break
                if j > i:
                    sortie.append(data[i:j])
                att = b"\x1b"
                i = j + 1
            self._attente = att
            if sortie:
                super().feed(b"".join(sortie))

    def _prive_sans_effet(methode):
        """Même règle pour les séquences privées « ESC [ ? … » : pyte 0.8 appelle la commande avec private=True, et
        celles qui ne le prévoient pas levaient TypeError (ESC[?6n, envoyé par certains tmux, faisait planter
        l'écran ; vu sur GitHub Actions le 01/01/2027). Une séquence privée inconnue n'a donc aucun effet."""
        def f(self, *a, **k):
            if k.pop("private", False):
                return None
            return methode(self, *a, **k)
        f.__name__, f.__doc__ = methode.__name__, methode.__doc__
        return f

    import inspect as _inspect
    for _nom in sorted(set(Flux.csi.values())):
        _m = getattr(Ecran, _nom, None)
        if _m is None:
            continue
        _p = _inspect.signature(_m).parameters
        # À envelopper : ce qui ne connaît pas « private » ; et nos commandes ajoutées (CSI s / u / S / T), dont le
        # **_k avalait private : ESC[?u, question du protocole clavier de kitty, remettait le curseur. set_mode /
        # reset_mode (ESC[?…h / l) passent private à pyte, qui le lit : pas touchés.
        if "private" not in _p and (_nom in ("sauver_curseur", "remettre_curseur", "scroll_up", "scroll_down")
                                    or not any(x.kind == x.VAR_KEYWORD for x in _p.values())):
            setattr(Ecran, _nom, _prive_sans_effet(_m))
else:   # pragma: no cover
    Ecran = Flux = None


# ------------------------------------------------------------------------------------------------ couleurs
NOMS = ["black", "red", "green", "brown", "blue", "magenta", "cyan", "white"]
# Pâle : encre sur papier clair, couleurs un cran plus foncées (lisibles sur blanc) ; « blanc » = gris doux, « blanc
# vif » = l'encre (un texte blanc serait invisible). Vif : couleurs du néo-terminal (accent #3aa7ff, ok #2be38a…).
PALETTES = {
    "pale": {"fond": "#fbfcff", "texte": "#1e2537", "ansi": [
        "#1e2537", "#c0394f", "#1f8a5b", "#a5670b", "#3f63d0", "#9b4fc4", "#13839a", "#8a91a8",
        "#636b88", "#d9506a", "#27a06c", "#c07d10", "#5577e0", "#b065d8", "#1a9bb3", "#1e2537"]},
    "vif": {"fond": "#07090d", "texte": "#e8ecf3", "ansi": [
        "#3b4252", "#ff5f5f", "#2be38a", "#ffa53a", "#3aa7ff", "#ff4fa3", "#39d5e6", "#c9d0dc",
        "#6b7385", "#ff8585", "#6bf0ad", "#ffc078", "#7cc4ff", "#ff85c0", "#7ae6f2", "#ffffff"]},
}
_cache = {}


def couleur(nom, defaut, theme_nom):
    """QColor d'une couleur pyte, ou `defaut` (« default », nom inconnu)."""
    if nom == "default" or not nom:
        return defaut
    k = (theme_nom, nom)
    q = _cache.get(k)
    if q is None:
        table = PALETTES.get(theme_nom, PALETTES["pale"])["ansi"]
        if nom.startswith("bright") and nom[6:] in NOMS:
            q = QColor(table[8 + NOMS.index(nom[6:])])
        elif nom in NOMS:
            q = QColor(table[NOMS.index(nom)])
        elif len(nom) == 6:
            q = QColor("#" + nom)
            if not q.isValid():
                q = None
        if q is None:
            return defaut
        _cache[k] = q
    return q


# ------------------------------------------------------------------------------------------------ clavier
def touche_vers_octets(touche, mods, texte_, appli_curseur=False):
    """Traduit une touche Qt en octets xterm (flèches, F1-F12, Ctrl+lettre, Alt+touche…)."""
    K = Qt.Key
    ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
    alt = bool(mods & Qt.KeyboardModifier.AltModifier)
    maj = bool(mods & Qt.KeyboardModifier.ShiftModifier)
    n_mod = 1 + (1 if maj else 0) + (2 if alt else 0) + (4 if ctrl else 0)
    fleches = {K.Key_Up: "A", K.Key_Down: "B", K.Key_Right: "C", K.Key_Left: "D", K.Key_Home: "H", K.Key_End: "F"}
    if touche in fleches:
        f = fleches[touche]
        if n_mod > 1:
            return f"\x1b[1;{n_mod}{f}".encode()
        return (f"\x1bO{f}" if appli_curseur else f"\x1b[{f}").encode()
    tilde = {K.Key_Insert: 2, K.Key_Delete: 3, K.Key_PageUp: 5, K.Key_PageDown: 6, K.Key_F5: 15, K.Key_F6: 17,
             K.Key_F7: 18, K.Key_F8: 19, K.Key_F9: 20, K.Key_F10: 21, K.Key_F11: 23, K.Key_F12: 24}
    if touche in tilde:
        return (f"\x1b[{tilde[touche]};{n_mod}~" if n_mod > 1 else f"\x1b[{tilde[touche]}~").encode()
    pf = {K.Key_F1: "P", K.Key_F2: "Q", K.Key_F3: "R", K.Key_F4: "S"}
    if touche in pf:
        return (f"\x1b[1;{n_mod}{pf[touche]}" if n_mod > 1 else f"\x1bO{pf[touche]}").encode()
    if touche in (K.Key_Return, K.Key_Enter):
        return b"\x1b\r" if alt else b"\r"
    if touche == K.Key_Backspace:
        return b"\x08" if ctrl else (b"\x1b\x7f" if alt else b"\x7f")
    if touche == K.Key_Tab:
        return b"\t"
    if touche == K.Key_Backtab:
        return b"\x1b[Z"
    if touche == K.Key_Escape:
        return b"\x1b"
    if ctrl and not alt:
        if K.Key_A <= touche <= K.Key_Z:
            return bytes([touche - K.Key_A + 1])
        speciaux = {K.Key_Space: 0, K.Key_At: 0, K.Key_BracketLeft: 27, K.Key_Backslash: 28,
                    K.Key_BracketRight: 29, K.Key_AsciiCircum: 30, K.Key_Underscore: 31, K.Key_Minus: 31}
        if touche in speciaux:
            return bytes([speciaux[touche]])
    if texte_:
        d = texte_.encode("utf-8")
        return (b"\x1b" + d) if alt and not ctrl else d
    return b""
