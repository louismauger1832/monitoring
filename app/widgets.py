"""Composants visuels au style d'Ensemble, dessinés au QPainter (pas de flou d'arrière-plan en Qt : le fond est
fait de grandes taches douces, donc un verre blanc translucide + liseré spéculaire + ombre donne le même rendu).

Courbes d'Ensemble : --rebond cubic-bezier(.34,1.56,.64,1) ≈ OutBack ; --doux cubic-bezier(.22,1,.36,1) ≈ OutQuint.
"""
import math
import time
import weakref

from PySide6.QtCore import (QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal,
                            QPropertyAnimation, QParallelAnimationGroup, QSequentialAnimationGroup, QPauseAnimation,
                            QEvent, QObject, QPoint, QRect)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QFont, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient, QRegion, QTransform)
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import icones, theme

REBOND = QEasingCurve(QEasingCurve.Type.OutBack)
REBOND.setOvershoot(1.35)
DOUX = QEasingCurve(QEasingCurve.Type.OutQuint)


def melange(a: QColor, b: QColor, t: float) -> QColor:
    # Testeur 04/12 n° 1 : les ressorts de survol dépassent 1 (jusqu'à 1,013) → alpha > 1 → couleur invalide = noir
    t = max(0.0, min(1.0, t))
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                           a.blueF() + (b.blueF() - a.blueF()) * t, a.alphaF() + (b.alphaF() - a.alphaF()) * t)


def alpha(q: QColor, a: float) -> QColor:
    q = QColor(q)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


def stopper(a):
    """Arrête une animation qui a pu déjà se supprimer (DeleteWhenStopped)."""
    if a is not None:
        try:
            a.stop()
        except RuntimeError:
            pass


def anim_valeur(parent, debut, fin, duree, courbe, quand, fini=None):
    from .anim import duree_ms           # lot J : durée au rythme commun (anim.VITESSE)
    a = QVariantAnimation(parent)
    a.setStartValue(debut)
    a.setEndValue(fin)
    a.setDuration(duree_ms(duree))
    a.setEasingCurve(courbe)
    a.valueChanged.connect(quand)
    if fini:
        a.finished.connect(fini)
    a.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)
    return a


# ---------------------------------------------------------------------------------------------- textes
def texte(t="", px=14, poids=QFont.Weight.Normal, role=None, chiffres=False, espacement=None, retour=False):
    if chiffres:
        from .anim import ChiffreRoulant   # J4 : les nombres roulent quand ils changent
        lab = ChiffreRoulant(t)
    else:
        lab = QLabel(t)
    lab.setFont(theme.police(px, poids, chiffres, espacement))
    if role:
        lab.setProperty("role", role)
    theme.colorer(lab)
    lab.setWordWrap(retour)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return lab


def etiquette(t):
    """Petit titre en capitales, bleu, espacé (.etiquette d'Ensemble)."""
    return texte(t.upper(), 11, QFont.Weight.Bold, "etiquette", espacement=1.4)


def definir_ton(lab, ton):
    if lab.property("ton") != ton:
        lab.setProperty("ton", ton)
        theme.colorer(lab)          # 03/12/2026 : couleur par palette, plus de repolissage de la feuille de style


def definir_role(lab, role):
    lab.setProperty("role", role)
    theme.colorer(lab)


# ---------------------------------------------------------------------------------------------- fond
class _SuiviSouris(QObject):
    """J8 (lot 4) : filtre posé sur la QWindow de la fenêtre (PAS sur toute l'appli) : il voit chaque mouvement de
    souris de la fenêtre, même au-dessus des textes et des cartes (qui avalent les mouseMoveEvent), et rien d'autre
    qu'un événement de fenêtre par image : coût nul au repos. J10 lot H : il ne dessine plus rien, il note la position
    du curseur et réveille le tic du fond (seul endroit où la lueur bouge)."""

    def __init__(self, fond):
        super().__init__(fond)
        self.fond = fond

    def eventFilter(self, obj, ev):
        typ = ev.type()
        if typ == QEvent.Type.MouseMove:
            self.fond._souris_bouge(ev.position())
        elif typ == QEvent.Type.Leave:
            self.fond._souris_sortie()
        return False


class _Ressort1D:
    """Ressort amorti intégré par le tic du fond (pas par l'Horloge à 60 i/s) : la lueur ne bouge qu'au tic du fond,
    dans le même dessin que lui."""
    __slots__ = ("valeur", "cible", "vitesse", "k", "c")

    def __init__(self, valeur, raideur, amortissement):
        self.valeur = self.cible = float(valeur)
        self.vitesse = 0.0
        self.k, self.c = raideur, amortissement

    def poser(self, v):
        self.valeur = self.cible = float(v)
        self.vitesse = 0.0

    def pas(self, dt):
        n = max(4, int(dt / .006) + 1)                  # sous-pas de 6 ms au plus : stable même après un gel
        h = dt / n
        for _ in range(n):
            self.vitesse += (-self.k * (self.valeur - self.cible) - self.c * self.vitesse) * h
            self.valeur += self.vitesse * h

    def au_repos(self, tol=.3):
        if abs(self.valeur - self.cible) < tol and abs(self.vitesse) < 10 * tol:
            self.valeur, self.vitesse = self.cible, 0.0
            return True
        return False


class Fond(QWidget):
    """Fond de la fenêtre : nuit + grandes taches (body d'Ensemble), plus une tache rose discrète.

    J8 (lot 4, Louis : « fond plus réactif avec la souris ») : une lueur douce suit le curseur avec un léger retard
    (ressort vif), teinte de la tache 1 (bleu) à gauche à la tache 3 (rose) à droite, couleurs lues dans le thème.

    J10 lot G : les taches dérivent et suivent le curseur (parallaxe) ; le fond affiché est UNE image en cache ; les
    taches sont calculées en basse définition puis agrandies, tuile par tuile.

    J10 lot H (retour de Louis sur la v0.9 : « on voit la lueur de la souris clignoter et il n'y a pas de fond d'écran
    animé ») :
    - CLIGNOTEMENT : la lueur était dessinée à sa position « vivante » (ressorts à 60 i/s) par TOUT dessin du fond,
      alors que seule sa zone était invalidée, à 20 i/s : les reflets des cartes (60 i/s, zone de 380 px coupée au bord
      de la carte) et les tuiles du lot G redessinaient des morceaux de lueur ailleurs que le reste → lueur découpée
      qui scintille au bord des cartes et des tuiles ; elle était aussi coupée net à chaque changement de page
      (ProfondeurVerre). Désormais le dessin ne lit qu'un ÉTAT AFFICHÉ (cache du fond + lueur posée), qui ne change
      qu'au tic du fond, et ce tic redessine en UNE passe tout ce qui a changé (tuiles + ancienne et nouvelle place de
      la lueur) : n'importe quel autre dessin partiel reproduit exactement ce qui est déjà à l'écran. Pendant un
      changement de page ou le fondu de thème, tout est figé (rien ne s'éteint).
    - FOND ANIMÉ VISIBLE : dérive ample (aller-retour de 18 à 28 % de la largeur / 24 à 28 % de la hauteur en
      « Normal », cycles de 21 à 29 s), respiration ± 9-12 %, lente variation de teinte vers la couleur voisine de la
      palette (41-59 s) ; intensité Doux (× 0,6) / Normal / Vif (× 1,35) (Paramètres › Graphismes).
    - COÛT : une dérive ample change tout le fond ; redessiner toute la fenêtre (cartes et textes compris) coûte
      26-46 ms en Full HD sur le PC serveur (AMD 3015e). Le fond est rendu ENTIER en 1/6 de définition à chaque tic
      (~0,5 ms) et comparé (différence de pixels en 1/6, ~0,7 ms) à ce que montre l'écran. Deux modes, choisis par
      la MESURE du coût d'une image entière :
      · image entière (coût ≤ PLEIN_MAX_MS, PC de bureau) : tout le fond avance d'un coup dès que l'écart atteint
        SEUIL_PLEIN, au plus vite que permet le budget BUDGET_MS_S (ms par seconde) : aucune couture ;
      · tuiles (PC lent) : les tuiles de 240 px les plus en retard sont agrandies et redessinées dans le budget (au
        plus BUDGET_MAX_MS par image, coût mesuré tuile par tuile) ; si le dessin ne suit pas, la dérive ralentit
        (jusqu'au quart) plutôt que de laisser des coutures de plus de ~1,5 × SEUIL_NIVEAUX niveaux.
    - pause totale : fenêtre inactive / cachée / réduite (la lueur s'éteint en fondu), ProfondeurVerre, fondu de thème
      (le temps de la dérive n'avance pas : aucun saut à la reprise) ; appli lente → cadence ÷ 2 puis ÷ 4.
    - réglages « fond_anime » / « fond_souris » : tous deux décochés = fond fixe dessiné exactement comme avant
      (lueur comprise) ; « fond_intensite » = doux / normal / vif."""
    # J10 lot M (Louis : « la lueur est trop grosse il y a un peu de trop de latence la lueur est a 30hz je veux du 50
    # minimum ») : rayon 210 → 125 px (−40 %, zone redessinée ÷ 2,8), ressort ~2,5 × plus vif, tic de la lueur 18 ms.
    RAYON_LUEUR = 125.0           # px logiques (lot H : 210)
    FORCE_LUEUR = (.40, .30)      # (thème sombre, thème clair)
    RESSORT_LUEUR = (1600.0, 76.0)    # position : ω = 40 rad/s, presque sans rebond (ζ 0,95) ; lot H (330, 30)
    RESSORT_LUEUR_I = (150.0, 22.0)   # apparition / extinction

    # taches (centre en part de la fenêtre, rayons en px, couleur du thème)
    TACHES = ((.15, .10, 900.0, 600.0, "tache1"), (.90, .80, 800.0, 700.0, "tache2"), (.62, .18, 520.0, 420.0, "tache3"))
    # J10 lot H : (amplitude x en part de la largeur, amplitude y en part de la hauteur, période x, période y (s),
    # phase,
    # respiration ± part du rayon, période de respiration (s), profondeur de parallaxe). Aller-retour = 2 × amplitude.
    DERIVE = ((.11, .13, 26.0, 21.0, 0.0, .10, 23.0, 1.0),
              (.09, .12, 29.0, 23.0, 2.1, .09, 27.0, .6),
              (.13, .14, 22.0, 28.0, 4.2, .12, 19.0, 1.45))
    TEINTE = .5                   # part de la couleur voisine de la palette au plus fort du cycle (opacité gardée)
    PERIODES_TEINTE = (47.0, 59.0, 41.0)
    INTENSITES = {"doux": .6, "normal": 1.0, "vif": 1.35}
    CYCLE = 24.0                  # s : cycle de référence (planches, tests)
    PARALLAXE = 30.0              # px de déplacement des taches quand le curseur est au bord (profondeur 1, Normal)
    RESSORT_PARALLAXE = (14.0, 6.4)   # raideur, amortissement : ~1,2 s pour rejoindre le curseur, sans rebond
    ECHELLE_BAS = 6               # fond rendu en 1/6 de définition, puis agrandi avec lissage
    TUILE = 240                   # px logiques (multiple de ECHELLE_BAS)
    SOUS_BLOCS = 8                # écart mesuré par blocs de TUILE / 8 = 30 px
    SEUIL_NIVEAUX = 3.0           # écart toléré (niveaux sur 255) entre une tuile affichée et le fond du moment
    MARGE_BLOC = 1.5              # l'écart d'un bloc est une moyenne en 1/6 : le pic réel est plus haut (mesuré)
    BUDGET_MS_S = 110.0           # ms de dessin de tuiles par seconde au plus (~11 % d'un cœur du PC serveur)
    BUDGET_MAX_MS = 12.0          # ms de dessin de tuiles par image au plus : aucune image > 33 ms à cause du fond
    TUILES_MAX = 12               # tuiles par image au plus (coût d'une tuile mal estimé : jamais un gros gel)
    PLEIN_MAX_MS = 20.0           # image entière (fond + cartes + textes) au plus chère que ça : mode « image entière »
    SEUIL_PLEIN = 1.5             # écart (niveaux) qui déclenche une image entière (pas de couture : seuil plus bas)
    VITESSE_MIN = .25             # PC trop lent en mode tuiles : la dérive ralentit au plus jusqu'au quart
    PERIODE_LENTE_MS = 80         # 12,5 i/s : dérive seule
    PERIODE_VIVE_MS = 15          # lot M : ~66 i/s visés (≥ 50 réels quand le minuteur glisse sur un PC chargé) :
                                  # lueur ou parallaxe en mouvement (lot H : 40 = 25 i/s)
    PERIODE_PARALLAXE_MS = 40     # lot N : parallaxe en mouvement quand la lueur est coupée (25 i/s, comme le lot H)
    PERIODE_VIVE_HAUTE_MS = 18    # ~55 i/s : écran à plus de 125 % (lueur plus petite : dessin ~2 × moins cher)
    PERIODE_MAX_MS = 320          # appli lente : jusqu'à ~3 i/s
    LENT_MS = 30.0                # tic en retard de plus que ça, plusieurs fois de suite → cadence réduite

    # J10 lot L : forme 3D (dodécaèdre « cristal », app/forme3d.py) dessinée DANS le fond, derrière les cartes de verre.
    # Elle fait partie de l'état affiché (comme la lueur) : posée au tic du fond, dans la même passe ; seule sa zone
    # (ancienne + nouvelle place) est recomposée. Réglage « forme_3d » (Paramètres › Graphismes).
    # J10 lot M : la forme ne reste plus au même endroit : sa place de base suit forme3d.Trajet (u0 → u1 → … en
    # segments droits et paraboliques alternés, gauche ↔ droite, 4-7 s par segment) dans la zone FORME_ZONE, plus un
    # décalage doux vers le curseur (parallaxe, FORME_GLISSE) ; rotation forme3d.angles (plus vive, change de sens).
    FORME_TAILLE = .38            # côté de l'image de la forme (halo compris), en part de la hauteur de la fenêtre
    FORME_CENTRE = (.80, .50)     # lot L : place fixe (gardée pour les essais) ; lot M : départ du trajet
    FORME_ZONE = (.10, .90, .30, .70)          # centre permis : x de 10 à 90 % de la largeur, y de 30 à 70 % de la
                                               # hauteur, puis resserré pour que la forme (halo compris) reste dedans
    FORME_DEF = .5                # rendu à mi-définition puis agrandi (lissage)
    FORME_RESPIRATION = (.035, 9.0)            # ± part de la taille, période (s)
    FORME_GLISSE = 60.0           # px : décalage vers le curseur (curseur au bord, intensité Normal ; lot L : 28)
    FORME_INCLINE = (.32, .40)    # rad : inclinaison vers le curseur (x, y) ; lot M (.55, .70) → (.40, .50) ; lot N (.32, .40)
    RESSORT_FORME = (40.0, 12.0)  # raideur, amortissement au rythme d'origine (pas × anim.VITESSE) : ~0,7 s, sans rebond
    PERIODE_FORME_MS = 20         # lot M : 50 i/s visés fenêtre active, si le budget le permet (lot L : 40)
    PERIODE_FORME_HAUTE_MS = 33   # 30 i/s : écran au-delà de 125 % ou appli lente (lot L : 66)
    PERIODE_FORME_MAX_MS = 100    # 10 i/s au plus lent (budget dépassé : PC très lent)
    BUDGET_FORME_MS_S = 120.0     # ms par seconde au plus pour la forme (rendu + zone recomposée), mesuré : PC serveur
                                  # (AMD 3015e) ~15 i/s pour ~+13 points d'un cœur ; PC de bureau : 25 i/s.
                                  # Lot M : 200 → 120 : une image coûte moins (halo cuit, images seulement déplacées,
                                  # arêtes groupées) ; le CPU suit le nombre d'images : à 170, 19-25 i/s ici = +4 points
                                  # au repos ; à 120, ~12-14 i/s ici (comme le lot L), 50 i/s sur un PC rapide
    FORME_SAUT_MAX = 5.6          # relecteur (lot M) : px logiques au plus entre deux images posées (trajet seul)
    FORME_SAUT_SOURIS = 2.5       # relecteur (lot M) : px logiques au plus par image pour le décalage vers la souris
                                  # (trajet + souris ≤ ~9,6 px d'une image à l'autre)
    FORME_SEUIL_ROTATION = .05    # (ancien seuil en rad, gardé pour compatibilité ; remplacé par FORME_SEUIL_PX)
    FORME_SAUT_SOMMET = 7.0       # relecteur (réserve lot M) : un sommet ne se déplace pas de plus de 7 px logiques
                                  # d'une image rendue à l'autre (rotation + inclinaison + respiration, hors trajet)
    FORME_SEUIL_PX = 2.0          # sommets bougés de moins que ça → image précédente seulement déplacée
    BUDGET_FORME_HAUTE_MS_S = 100.0   # au-delà de 125 % (chaque image coûte aussi plus hors de la mesure : ×1,5 ≈ +1,3
                                      # point au repos à 120, mesuré)
    PERIODE_FORME_MAX_LUEUR_MS = 150  # lot N : pendant que la lueur bouge, la forme peut descendre à ~7 i/s (lot M : 10)
    PART_FORME_LUEUR_HAUTE = .3   # idem au-delà de 125 % (la lueur y coûte ~2 × plus)
    PART_FORME_LUEUR = .6         # lot M : budget de la forme × 0,6 pendant que la lueur bouge (priorité à la lueur)
    PERIODE_TIC_MIN_MS = 18       # tic le plus rapide quand la forme tourne (travaux alternés, lueur à sa cadence)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._suivi = None
        self._lueurs = {}
        # lueur : état simulé (ressorts du tic) et état AFFICHÉ (le seul que lit le dessin)
        self._lx = _Ressort1D(0.0, *self.RESSORT_LUEUR)
        self._ly = _Ressort1D(0.0, *self.RESSORT_LUEUR)
        self._li = _Ressort1D(0.0, *self.RESSORT_LUEUR_I)
        self._souris = None               # dernière position connue du curseur (px logiques de la fenêtre)
        self._qcurseur = None             # dernière position lue par QCursor (Windows : toujours juste)
        self._sortie = False              # Leave reçu : lueur éteinte jusqu'au prochain mouvement dans la fenêtre
        self._lueur_aff = None            # (x, y, intensité, part de rose) posée à l'écran, ou None
        self._zone_lueur = None           # QRect de la lueur posée
        # fond animé
        self._tau = 0.0                   # temps de la dérive (s) : n'avance que quand l'animation tourne
        self._px = self._py = self._vx = self._vy = 0.0    # parallaxe (px) et sa vitesse
        self._cache = None
        self._cache_cle = None
        self._cache_mode = None
        self._bas = None                  # fond du moment en 1/6 de définition
        self._bas_aff = None              # ce que montre chaque tuile, en 1/6 (le cache en est l'agrandissement)
        self._etat_bas = None             # (paramètres, couleurs) de self._bas
        self._tuiles = []                 # QRect des tuiles (px logiques)
        self._grille_dim = (0, 0)         # (colonnes, lignes)
        self._cout_tuile = 1.0            # ms par tuile redessinée (moyenne glissante, mesurée)
        self._couts = []                  # ms par tuile, tuile par tuile (une tuile sur la barre de gauche coûte plus)
        self._tuiles_en_retard = False    # au dernier tic, des tuiles restaient plus loin que SEUIL_NIVEAUX
        self._cout_plein = None           # ms d'une image entière (mesuré ; None = pas encore essayé)
        self._dernier_plein = 0.0
        self._sonde_plein = 0.0
        self._vitesse_derive = 1.0        # < 1 : PC trop lent en mode tuiles, la dérive ralentit
        self._mesures_tuiles = 0
        self._ratio_plein = .4            # image entière / somme des tuiles (mesuré au PC serveur : 0,35-0,4)
        self._cout_lueur = 3.0            # ms par dessin de la lueur seule (mesuré)
        self._facteur = 1                 # 1, 2, 4 : cadence réduite si l'appli est lente
        self._lents = []
        self._calmes = 0
        self._derniere = None
        # J10 lot L : forme 3D (état simulé + état AFFICHÉ, seul lu par le dessin)
        self._forme = None                # forme3d.Dodecaedre (créé au premier besoin)
        self._trajet = None               # forme3d.Trajet (lot M, créé au premier besoin)
        self._tau_trajet = 0.0            # temps du trajet (s) : ralenti si la cadence ne suit pas (_avancer_trajet)
        self._ralenti = 1.0               # part du temps du trajet réellement parcourue (moyenne glissante)
        self._forme_img = None            # (image, bx, by, (N, n, clé), angles, respiration) de la dernière image rendue
        self._tau_pose = 0.0              # temps de rotation de l'image posée
        self._tau_rot = 0.0               # temps de la rotation (s) : ralenti si la cadence ne suit pas (_avancer_rotation)
        self._tau_forme = 0.0             # temps de la forme (s) : n'avance que quand elle est permise
        self._fux = _Ressort1D(0.0, *self.RESSORT_FORME)   # direction du curseur vue de la forme (-1..1), ressort
        self._fuy = _Ressort1D(0.0, *self.RESSORT_FORME)
        self._forme_aff = None            # (solide, x, y, halo, x, y) posés (pixels réels), ou None
        self._zone_forme = None           # QRect (px logiques) du solide posé
        self._zone_halo = None            # QRect (px logiques) du halo posé
        self._forme_etat = None           # état (angles, place…) de l'image posée
        self._dernier_forme = 0.0
        self._prochaine_forme = 0.0       # lot M : échéance de la prochaine image de la forme (perf_counter, s)
        self._dt_forme = 0.0              # temps permis accumulé depuis la dernière image de la forme
        self._dt_lueur = 0.0              # idem pour la lueur (tic plus rapide que sa cadence quand la forme tourne)
        self._dernier_lueur = 0.0
        self._dernier_travail_fond = 0.0
        self._cout_forme_rendu = 5.0      # ms : rendu + agrandissement (moyenne glissante, mesurée)
        self._cout_forme_dessin = 6.0     # ms : zone recomposée (fond + cartes dessus), mesurée
        self.stats_fond = {"tics": 0, "tuiles": 0, "redessins": 0, "max_ms": 0.0, "sup_33ms": 0, "ecart_max": 0.0,
                           "reductions": 0, "dessin_max_ms": 0.0, "lueurs": 0, "formes": 0, "forme_ms_max": 0.0}
        self._t_fond = QTimer(self)
        self._t_fond.setTimerType(Qt.TimerType.PreciseTimer)
        self._t_fond.timeout.connect(self._tic_fond)

    # -------------------------------------------------------------- fenêtre, souris
    def showEvent(self, e):
        super().showEvent(e)
        if self.isWindow() and self._suivi is None and self.windowHandle() is not None:
            self._suivi = _SuiviSouris(self)
            self.windowHandle().installEventFilter(self._suivi)
        self._armer_fond()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.Type.ActivationChange, QEvent.Type.WindowStateChange):
            self._armer_fond()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._li.poser(0.0)                               # cachée : rien à fondre
        self._lueur_aff = self._zone_lueur = None
        self._armer_fond()

    def _souris_bouge(self, pos):
        self._souris = (pos.x(), pos.y())
        self._sortie = False
        if self.isActiveWindow():
            self._reveiller()

    def _souris_sortie(self):
        self._sortie = True
        self._reveiller()

    def _eteindre_lueur(self):
        """Sortie de la fenêtre (compatibilité J8) : la lueur s'efface sur place au fil des tics."""
        self._souris_sortie()

    def _transition_en_cours(self):
        t = getattr(getattr(self, "pile", None), "_profondeur", None)
        try:
            return t is not None and t.en_cours
        except RuntimeError:
            return False

    def _voile_en_cours(self):
        """Fondu de changement de thème (QLabel posé sur la fenêtre avec un effet d'opacité)."""
        for w in self.children():
            if isinstance(w, QLabel) and w.graphicsEffect() is not None and w.isVisible():
                return True
        return False

    # -------------------------------------------------------------- dessin (ne lit QUE l'état affiché)
    def _assurer_cache(self):
        # J4 : fond en cache (redessiné seulement si la taille ou le thème change) : les petites animations
        # posées dessus ne refont plus les grandes taches à chaque image.
        t = theme.courant()
        ratio = self.devicePixelRatioF()
        cle = (self.width(), self.height(), ratio) + tuple(QColor(t[c]).rgba() for c in ("fond", "tache1", "tache2", "tache3"))
        mode = self._fond_vivant()
        if self._cache_cle != cle or self._cache_mode != mode or self._cache is None:
            pm = QPixmap(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
            pm.setDevicePixelRatio(ratio)
            if mode:                                        # J10 lot H : fond entier en 1/6, agrandi
                self._grille()
                self._bas = None
                self._rendre_bas(t, self._etat_courant(t))
                self._bas_aff = self._bas.copy()
                self._tuiles_en_retard = False
                self._poser_bas(pm, None)
            else:                                           # fond fixe : exactement le dessin d'avant
                pp = QPainter(pm)
                self._dessiner_fond(pp, t)
                pp.end()
                self._tuiles = []
                self._bas = self._bas_aff = self._etat_bas = None
            self._cache, self._cache_cle, self._cache_mode = pm, cle, mode
            self._lueurs = {}
            if self._reglage("forme_3d"):                   # J10 lot L : taille / thème changés (fenêtre redessinée
                self._poser_forme(self._etat_forme(), t)    # entière) : forme refaite au même instant
        return t

    def paintEvent(self, e):
        p = QPainter(self)
        self._peindre(p, e.rect())
        p.end()

    def _peindre(self, p, zone):
        """Fond (cache) + lueur POSÉE dans `zone` (coordonnées de la fenêtre)."""
        t = self._assurer_cache()
        ratio = self._cache.devicePixelRatio()
        # J8 : le rectangle source d'un drawPixmap est en pixels de l'image (avant : faux à 125 / 150 %)
        p.drawPixmap(QRectF(zone), self._cache, QRectF(zone.x() * ratio, zone.y() * ratio, zone.width() * ratio,
                                                      zone.height() * ratio))
        if self._forme_aff is not None and self._zone_halo.intersects(zone):      # J10 lot L : forme posée
            img, fx, fy, halo, hx, hy = self._forme_aff
            p.save()
            p.setClipRect(zone)
            p.setWorldTransform(QTransform.fromScale(1 / ratio, 1 / ratio), True)     # repère en pixels réels
            if halo is not None:                                                  # lot M : halo cuit (None)
                p.drawImage(QPoint(hx, hy), halo)
            if self._zone_forme.intersects(zone):
                p.drawImage(QPoint(fx, fy), img)
            p.restore()
        if self._lueur_aff is not None:
            self._dessiner_lueur(p, t, zone)

    def dessiner_sous(self, p, widget):
        """Dessine le fond (et la lueur) qui est sous `widget`, dans le repère de `widget` (transition de pages)."""
        o = widget.mapTo(self, QPoint(0, 0))
        p.save()
        p.translate(-o.x(), -o.y())
        self._peindre(p, QRect(o, widget.size()))
        p.restore()

    def _sprite_lueur(self, t, cle_coul):
        """Lueur pré-dessinée (une par couleur et par thème) : la poser coûte une copie, pas un dégradé."""
        pm = self._lueurs.get(cle_coul)
        if pm is None:
            ratio = self.devicePixelRatioF()
            d = 2 * self.RAYON_LUEUR
            pm = QPixmap(round(d * ratio), round(d * ratio))
            pm.setDevicePixelRatio(ratio)
            pm.fill(Qt.GlobalColor.transparent)
            c = QColor(t[cle_coul])
            sombre = QColor(t["fond"]).lightnessF() < .5
            force = self.FORCE_LUEUR[0 if sombre else 1]
            g = QRadialGradient(QPointF(d / 2, d / 2), d / 2)
            for pos, a in ((0, 1.0), (.25, .62), (.5, .26), (.75, .07), (1, 0)):
                cc = QColor(c)
                cc.setAlphaF(force * a)
                g.setColorAt(pos, cc)
            pp = QPainter(pm)
            pp.fillRect(QRectF(0, 0, d, d), QBrush(g))
            pp.end()
            pm.setDevicePixelRatio(1.0)        # posée en pixels réels : chemin rapide de la transparence à 150 %
            self._lueurs[cle_coul] = pm
        return pm

    def _dessiner_lueur(self, p, t, zone):
        x, y, i, k = self._lueur_aff
        r = self.RAYON_LUEUR
        cible = QRectF(x - r, y - r, 2 * r, 2 * r)
        if not cible.intersects(QRectF(zone)):
            return
        # teinte : bleu (tache1) à gauche → rose (tache3) à droite, deux couches fondues (pas de dégradé par image)
        ratio = self.devicePixelRatioF()
        p.save()
        p.setClipRect(zone)
        p.setWorldTransform(QTransform.fromScale(1 / ratio, 1 / ratio), True)     # repère en pixels réels
        coin = QPoint(round(cible.left() * ratio), round(cible.top() * ratio))
        for cle_coul, poids in (("tache1", 1 - k), ("tache3", k)):
            if poids * i > .01:
                p.setOpacity(poids * i)
                p.drawPixmap(coin, self._sprite_lueur(t, cle_coul))
        p.restore()

    def _zone_de(self, x, y):
        r = self.RAYON_LUEUR + 2
        return QRect(math.floor(x - r), math.floor(y - r), math.ceil(2 * r) + 1, math.ceil(2 * r) + 1)

    def _dessiner_fond(self, p, t):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        w, h = r.width(), r.height()
        self._dessiner_taches(p, t, r, [(w * cx, h * cy, rx, ry) for (cx, cy, rx, ry, _) in self.TACHES])

    def _dessiner_taches(self, p, t, r, params, couleurs=None):
        """Nuit + 3 taches (dégradés radiaux elliptiques, nuls au-delà de 0,6 rayon) aux positions `params`, couleurs
        `couleurs` (QColor par tache ; par défaut celles du thème)."""
        p.fillRect(r, t["fond"])
        for n, ((cx, cy, rx, ry), (_, _, _, _, cle)) in enumerate(zip(params, self.TACHES)):
            coul = couleurs[n] if couleurs is not None else t[cle]
            g = QRadialGradient(QPointF(cx, cy), 1.0)
            g.setColorAt(0, coul)
            g.setColorAt(.6, alpha(coul, 0))
            g.setColorAt(1, alpha(coul, 0))
            p.save()
            p.translate(cx, cy)
            p.scale(rx, ry)
            p.translate(-cx, -cy)
            p.fillRect(QRectF(cx - 1, cy - 1, 2, 2), QBrush(g))
            p.restore()

    # -------------------------------------------------------------- réglages
    def _reglage(self, cle):
        conf = getattr(self, "conf", None)
        return bool(conf.get(cle, True)) if isinstance(conf, dict) else True

    def _intensite(self):
        conf = getattr(self, "conf", None)
        nom = conf.get("fond_intensite", "normal") if isinstance(conf, dict) else "normal"
        return self.INTENSITES.get(nom, 1.0)

    def _fond_vivant(self):
        """Dérive ou parallaxe demandée (réglages) : sinon, fond fixe comme avant le J10."""
        return self._reglage("fond_anime") or self._reglage("fond_souris")

    def regler_fond(self):
        """Réglages « fond_anime » / « fond_souris » / « fond_intensite » changés (Paramètres) : tout de suite."""
        if not self._reglage("fond_anime"):
            self._tau = 0.0                                  # retour à la place d'origine
        if not self._reglage("fond_souris"):
            self._px = self._py = self._vx = self._vy = 0.0
            self._fux.poser(0.0)                             # J10 lot L : la forme ne suit plus le curseur
            self._fuy.poser(0.0)
        if not self._reglage("lueur_souris"):                # lot N : lueur coupée → effacée tout de suite
            self._li.poser(0.0)
            self._lueur_aff = self._zone_lueur = None
        if not self._reglage("forme_3d"):                    # J10 lot L : forme retirée (fond exactement d'avant)
            self._forme_aff = self._zone_forme = self._zone_halo = self._forme_etat = None
        self._cache_cle = None                               # fond refait d'un coup avec les nouvelles positions
        self.update()
        self._armer_fond()

    def _fenetre_active(self):
        return self.isVisible() and not self.isMinimized() and self.isActiveWindow()

    def _fond_permis(self):
        return self._fond_vivant() and self._fenetre_active()

    def _forme_permise(self):
        """J10 lot L : la forme tourne / bouge (réglage coché, fenêtre active, visible, pas réduite)."""
        return self._reglage("forme_3d") and self._fenetre_active()

    def _armer_fond(self):
        """(Re)lance le tic s'il a quelque chose à faire (dérive permise, forme 3D, lueur à faire bouger / éteindre)."""
        if self._fond_permis() or self._forme_permise() or self._lueur_a_bouger():
            if not self._t_fond.isActive():
                self._derniere = None
                self._t_fond.start(self._periode(self._lueur_a_bouger()))
        elif self._t_fond.isActive():
            self._t_fond.stop()

    def _reveiller(self):
        """Mouvement de souris : tic vif tout de suite (sans relancer un minuteur déjà vif : sinon des mouvements plus
        rapprochés que la période repousseraient le tic indéfiniment)."""
        vif = self._periode(True)
        if not self._t_fond.isActive():
            self._derniere = None
            self._t_fond.start(vif)
        elif self._t_fond.interval() > vif:
            self._t_fond.start(vif)

    def _periode_fond(self, vive=False):
        """Période du fond seul (dérive, lueur, parallaxe), comme au lot H."""
        if vive and not self._reglage("lueur_souris"):
            base = self.PERIODE_PARALLAXE_MS               # lot N : sans lueur, pas de minuteur rapide
        elif vive:
            base = self.PERIODE_VIVE_HAUTE_MS if self.devicePixelRatioF() > 1.25 else self.PERIODE_VIVE_MS
        else:
            base = self.PERIODE_LENTE_MS
        return min(self.PERIODE_MAX_MS, base * self._facteur)

    def _periode(self, vive=False):
        p = self._periode_fond(vive)
        if self._forme_permise():
            # J10 lot L : le tic bat deux fois plus vite que le plus pressé des travaux (forme / fond), chacun gardant
            # sa cadence : jamais la forme et les tuiles dans la même image (pas de gel qui additionne les deux).
            # Lot M : jamais plus lent que la lueur quand elle bouge (≥ 50 i/s).
            p = max(self.PERIODE_TIC_MIN_MS, min(p, self._intervalle_forme()) // 2)
            if vive:
                p = min(p, self._periode_fond(True))
        return p

    def _intervalle_forme(self):
        """ms entre deux images de la forme : 50 i/s (30 au-delà de 125 % ou appli lente), moins si son coût mesuré
        (rendu + zone recomposée) dépasse BUDGET_FORME_MS_S par seconde ; jamais moins de 10 i/s."""
        if self._facteur >= 4:
            base = self.PERIODE_FORME_MAX_MS
        elif self._facteur > 1 or self.devicePixelRatioF() > 1.25:
            base = self.PERIODE_FORME_HAUTE_MS
        else:
            base = self.PERIODE_FORME_MS
        cout = self._cout_forme_rendu + self._cout_forme_dessin
        budget = self.BUDGET_FORME_MS_S if self.devicePixelRatioF() <= 1.25 else self.BUDGET_FORME_HAUTE_MS_S
        plus_lent = self.PERIODE_FORME_MAX_MS
        if self._lueur_aff is not None and self._lueur_a_bouger():
            budget *= self.PART_FORME_LUEUR if self.devicePixelRatioF() <= 1.25 else self.PART_FORME_LUEUR_HAUTE
            # la lueur d'abord (≥ 50 i/s visés) ; la forme ralentit sans sauter (trajet et rotation plafonnés par image)
            plus_lent = self.PERIODE_FORME_MAX_LUEUR_MS
        return int(min(plus_lent, max(base, 1000.0 * cout / budget)))

    # -------------------------------------------------------------- forme 3D (J10 lot L)
    def _cote_forme(self):
        """(côté logique, côté réel N (pair), côté rendu n = N / 2) de l'image de la forme."""
        r = self.devicePixelRatioF()
        cote = max(40, round(max(1, self.height()) * self.FORME_TAILLE))
        N = 2 * max(4, round(cote * r / 2))               # pair : rendu en 1/2 agrandi exactement × 2
        return cote, N, N // 2

    def poser_temps_forme(self, tau):
        """Essais et planches : rotation ET trajet au temps `tau` (le trajet a son propre temps, ralenti si besoin)."""
        self._tau_forme = self._tau_trajet = self._tau_rot = float(tau)

    def _etat_forme(self, tau_rot=None):
        """État de la forme (rotation au temps self._tau_rot ou `tau_rot`, respiration au temps self._tau_forme, place
        au temps self._tau_trajet, direction du curseur
        par ressorts) : (angles, respiration, x, y (pixels réels, entiers), fraction de pixel x, y (1/8), côté réel N,
        côté rendu n, clé des couleurs)."""
        from .forme3d import angles as angles_forme
        from .forme3d import cle_couleurs
        w, h = float(max(1, self.width())), float(max(1, self.height()))
        r = self.devicePixelRatioF()
        k = self._intensite()
        tau = self._tau_forme
        deux_pi = 2 * math.pi
        _, N, n = self._cote_forme()
        ux, uy = self._fux.valeur, self._fuy.valeur
        g = self.FORME_GLISSE * k
        bx, by = self._base_forme(self._tau_trajet, w, h, N / r)
        cx = bx + g * ux
        cy = by + g * uy
        a_resp, t_resp = self.FORME_RESPIRATION
        resp = 1.0 + a_resp * min(1.0, k) * math.sin(deux_pi * tau / t_resp)
        ix, iy = self.FORME_INCLINE
        a0, a1, a2 = angles_forme(self._tau_rot if tau_rot is None else tau_rot)
        angles = (round(.3 + a0 - uy * ix * min(1.0, k), 5),
                  round(a1 + ux * iy * min(1.0, k), 5),
                  round(a2, 5))
        X, Y = cx * r - N / 2.0, cy * r - N / 2.0
        xi, yi = math.floor(X), math.floor(Y)
        fx, fy = round((X - xi) * 8) / 8.0, round((Y - yi) * 8) / 8.0
        if fx >= 1.0:
            xi, fx = xi + 1, 0.0
        if fy >= 1.0:
            yi, fy = yi + 1, 0.0
        return (angles, round(resp, 4), xi, yi, fx, fy, N, n, cle_couleurs(theme.courant()))

    def _bornes_forme(self, w, h, cote):
        """(x min, x max, y min, y max) du centre de la forme (px logiques) : FORME_ZONE, resserrée pour que l'image
        (côté `cote` = N / ratio, + 2 px d'arrondi) plus le décalage maximal vers le curseur restent dans la fenêtre."""
        x0, x1, y0, y1 = self.FORME_ZONE
        m = cote / 2.0 + 2.0 + self.FORME_GLISSE * max(self.INTENSITES.values())
        bx0, bx1 = max(w * x0, m), min(w * x1, w - m)
        by0, by1 = max(h * y0, m), min(h * y1, h - m)
        if bx0 > bx1:
            bx0 = bx1 = w / 2.0
        if by0 > by1:
            by0 = by1 = h / 2.0
        return bx0, bx1, by0, by1

    def _base_forme(self, tau, w, h, cote):
        """Place de base (px logiques) du centre de la forme au temps `tau` : forme3d.Trajet dans _bornes_forme."""
        if self._trajet is None:
            from .forme3d import Trajet
            self._trajet = Trajet()
        u, v = self._trajet.position(tau)
        bx0, bx1, by0, by1 = self._bornes_forme(w, h, cote)
        return bx0 + (bx1 - bx0) * u, by0 + (by1 - by0) * v

    def _avancer_trajet(self, dt):
        """Correction du relecteur (lot M) : le temps du trajet avance de `dt`, mais la place de base ne se déplace
        jamais de plus de FORME_SAUT_MAX px logiques d'une image à l'autre : sur un PC lent (peu d'images par seconde)
        la forme va moins vite au lieu de sauter ; sur un PC rapide, le trajet garde sa vitesse."""
        if dt <= 0:
            return
        w, h = float(max(1, self.width())), float(max(1, self.height()))
        cote = self._cote_forme()[1] / self.devicePixelRatioF()
        x0, y0 = self._base_forme(self._tau_trajet, w, h, cote)
        pas = dt
        for _ in range(3):                                 # la vitesse varie le long du segment : 3 essais suffisent
            x1, y1 = self._base_forme(self._tau_trajet + pas, w, h, cote)
            d = math.hypot(x1 - x0, y1 - y0)
            if d <= self.FORME_SAUT_MAX:
                break
            pas *= .97 * self.FORME_SAUT_MAX / d
        self._tau_trajet += pas
        # part du temps réellement parcourue (moyenne sur ~4 s) : < 1 sur un PC lent → segments suivants raccourcis
        self._ralenti += (pas / dt - self._ralenti) * min(1.0, dt / 4.0)
        self._trajet.longueur = self._ralenti

    def _poser_forme(self, etat, t, rendre=True):
        """POSE la forme (état affiché). `rendre` : solide (halo cuit dedans) rendu pour `etat` (mi-définition,
        recadré sur ses sommets, agrandi × 2) ; sinon (lot M, rotation presque inchangée) la dernière image rendue est
        seulement déplacée : l'image ne coûte que la zone recomposée."""
        if self._forme is None:
            from .forme3d import Dodecaedre
            self._forme = Dodecaedre()
        angles, resp, xi, yi, fx, fy, N, n, cle = etat
        if rendre or self._forme_img is None or self._forme_img[3] != (N, n, cle):
            img, bx, by = self._forme.image_solide(angles, n, t, resp, (fx * .5, fy * .5), halo_cuit=True)
            img = img.scaled(img.width() * 2, img.height() * 2, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
            self._forme_img = (img, bx, by, (N, n, cle), angles, resp)
            self._tau_pose = self._tau_rot               # lot M : temps de la rotation affichée (essais)
            pose = etat
        else:
            img, bx, by = self._forme_img[:3]
            pose = (self._forme_img[4], self._forme_img[5], xi, yi, fx, fy, N, n, cle)
        px, py = xi + 2 * bx, yi + 2 * by
        r = self.devicePixelRatioF()
        self._forme_aff = (img, px, py, None, px, py)
        self._zone_forme = QRect(math.floor(px / r) - 1, math.floor(py / r) - 1, math.ceil(img.width() / r) + 3,
                                 math.ceil(img.height() / r) + 3)
        self._zone_halo = self._zone_forme               # lot M : halo cuit dans l'image du solide
        self._forme_etat = pose

    def _sommets_px(self, angles, resp, n):
        """Sommets projetés (px logiques, repère du centre de la forme) pour ces angles / cette respiration."""
        if self._forme is None:
            from .forme3d import Dodecaedre
            self._forme = Dodecaedre()
        k = 2.0 / self.devicePixelRatioF()               # image rendue en 1/2 puis agrandie × 2
        c = n / 2.0
        return [((q.x() - c) * k, (q.y() - c) * k) for q in self._forme.projeter(angles, n, resp)[2]]

    def saut_sommets(self, a, b):
        """Plus grand déplacement d'un sommet (px logiques, hors trajet) entre deux états (angles, resp, …, n)."""
        pa, pb = self._sommets_px(a[0], a[1], a[7]), self._sommets_px(b[0], b[1], b[7])
        return max(math.hypot(x1 - x0, y1 - y0) for (x0, y0), (x1, y1) in zip(pa, pb))

    def _avancer_rotation(self, dt):
        """Correction du relecteur (réserve lot M) : même principe que _avancer_trajet pour la rotation : son temps
        avance de `dt`, mais aucun sommet ne se déplace de plus de FORME_SAUT_SOMMET px logiques depuis la dernière
        image rendue ; PC lent → la forme tourne moins vite au lieu de sauter ; PC rapide → vitesse entière."""
        im = self._forme_img
        if dt <= 0:
            return
        if im is None:
            self._tau_rot += dt
            return
        ref = (im[4], im[5], 0, 0, 0, 0, im[3][0], im[3][1])
        e0 = self._etat_forme(self._tau_rot)
        if e0[7] != ref[7]:
            self._tau_rot += dt
            return
        j0 = self.saut_sommets(ref, e0)
        cap = self.FORME_SAUT_SOMMET
        if j0 >= cap:
            return                                         # l'inclinaison seule remplit déjà la marge de cette image
        pas = dt
        for _ in range(4):
            j = self.saut_sommets(ref, self._etat_forme(self._tau_rot + pas))
            if j <= cap:
                break
            pas *= max(.05, .95 * (cap - j0) / max(1e-6, j - j0))
        self._tau_rot += pas

    def _a_rendre(self, etat):
        """Faut-il refaire l'image (sommets bougés d'au moins FORME_SEUIL_PX, taille ou couleurs changées) ?"""
        im = self._forme_img
        if im is None or im[3] != (etat[6], etat[7], etat[8]):
            return True
        return self.saut_sommets((im[4], im[5], 0, 0, 0, 0, im[3][0], im[3][1]), etat) >= self.FORME_SEUIL_PX

    def _avancer_forme(self, dt, permise):
        """Temps de la forme + trajet + ressorts du suivi du curseur ; pose la nouvelle image si l'état a changé.
        Rend la région à redessiner (ancienne + nouvelle place) ou None."""
        if not self._reglage("forme_3d") or self.width() < 60 or self.height() < 60:
            if self._forme_aff is None:
                return None
            avant = QRegion(self._zone_forme).united(QRegion(self._zone_halo))
            self._forme_aff = self._zone_forme = self._zone_halo = self._forme_etat = None
            return avant
        if permise:
            self._tau_forme += dt
            self._avancer_trajet(dt)
            ux = uy = 0.0
            if self._reglage("fond_souris") and self._curseur_dedans():
                x, y = self._souris
                w, h = max(1.0, float(self.width())), max(1.0, float(self.height()))
                # lot M : parallaxe par rapport au centre de la fenêtre (la forme se déplace : un décalage mesuré
                # depuis sa propre place changerait sans que la souris bouge)
                ux = max(-1.0, min(1.0, (x - w * .5) / (w * .5)))
                uy = max(-1.0, min(1.0, (y - h * .5) / (h * .5)))
            self._fux.cible, self._fuy.cible = ux, uy
            if dt > 0:
                from .anim import VITESSE                  # ressort au rythme commun de l'interface (lot J)
                g = max(1e-6, self.FORME_GLISSE * self._intensite())
                lim = self.FORME_SAUT_SOURIS / g           # relecteur : décalage souris ≤ FORME_SAUT_SOURIS px / image
                for res in (self._fux, self._fuy):
                    v0 = res.valeur
                    res.pas(dt * VITESSE)
                    if abs(res.valeur - v0) > lim:         # cadence basse : le ressort sauterait ; il est retenu
                        res.valeur = v0 + math.copysign(lim, res.valeur - v0)
                        res.vitesse = (res.valeur - v0) / dt
            self._fux.au_repos(.0005)
            self._fuy.au_repos(.0005)
            self._avancer_rotation(dt)
        etat = self._etat_forme()
        if self._forme_aff is not None and etat == self._forme_etat:
            return None
        rendre = self._a_rendre(etat)
        if not rendre and self._forme_etat is not None and self._forme_etat[2:4] == etat[2:4]:
            return None                                    # ni rotation visible ni déplacement d'un pixel
        avant = self._zone_forme
        d0 = time.perf_counter()
        self._poser_forme(etat, theme.courant(), rendre)
        ms = (time.perf_counter() - d0) * 1000
        self._cout_forme_rendu = .8 * self._cout_forme_rendu + .2 * ms     # coût moyen PAR IMAGE (rendue ou non)
        self.stats_fond["formes_rendues"] = self.stats_fond.get("formes_rendues", 0) + (1 if rendre else 0)
        region = QRegion(self._zone_forme)
        if avant is not None:
            region = region.united(QRegion(avant))
        return region

    # -------------------------------------------------------------- motif
    def _params(self, tau=None, px=None, py=None):
        """[(cx, cy, rx, ry)] des 3 taches (px logiques) au temps `tau` de la dérive, parallaxe (px, py) comprise.
        Trajectoires de Lissajous décalées pour passer par la place d'origine à tau = 0 (aucun saut à l'activation)."""
        tau = self._tau if tau is None else tau
        px = self._px if px is None else px
        py = self._py if py is None else py
        w, h = float(self.width()), float(self.height())
        deux_pi = 2 * math.pi
        k = self._intensite()
        res = []
        for (cx, cy, rx, ry, _), (ax, ay, tx, ty, ph, resp, tr, prof) in zip(self.TACHES, self.DERIVE):
            ph2 = ph * 1.37 + .9
            dx = ax * k * w * (math.sin(deux_pi * tau / tx + ph) - math.sin(ph))
            dy = ay * k * h * (math.sin(deux_pi * tau / ty + ph2) - math.sin(ph2))
            s = 1.0 + resp * min(1.0, k) * (math.sin(deux_pi * tau / tr + ph) - math.sin(ph))
            res.append((w * cx + dx + prof * px, h * cy + dy + prof * py, rx * s, ry * s))
        return res

    def _couleurs(self, t, tau=None):
        """Couleur de chaque tache au temps `tau` : sa teinte glisse lentement vers celle de la tache voisine de la
        palette (rouge / vert / bleu seulement : l'opacité de la tache est gardée) ; tau = 0 : couleurs du thème."""
        tau = self._tau if tau is None else tau
        part = min(.65, self.TEINTE * self._intensite())
        base = [QColor(t[c]) for (_, _, _, _, c) in self.TACHES]
        res = []
        for n, c in enumerate(base):
            v = base[(n + 1) % len(base)]
            m = part * (.5 - .5 * math.cos(2 * math.pi * tau / self.PERIODES_TEINTE[n]))
            q = QColor.fromRgbF(c.redF() + (v.redF() - c.redF()) * m, c.greenF() + (v.greenF() - c.greenF()) * m,
                                c.blueF() + (v.blueF() - c.blueF()) * m, c.alphaF())
            res.append(q)
        return res

    def _etat_courant(self, t):
        return (self._params(), self._couleurs(t))

    def poser_fond(self, tau=0.0, px=0.0, py=0.0):
        """Essais et planches : place la dérive au temps `tau` et la parallaxe à (px, py), fond refait d'un coup."""
        self._tau, self._px, self._py, self._vx, self._vy = float(tau), float(px), float(py), 0.0, 0.0
        self._cache_cle = None
        self.update()

    # -------------------------------------------------------------- basse définition et tuiles
    def _grille(self):
        T = self.TUILE
        cols, lignes = max(1, -(-self.width() // T)), max(1, -(-self.height() // T))
        self._grille_dim = (cols, lignes)
        self._tuiles = [QRect(x * T, y * T, T, T) for y in range(lignes) for x in range(cols)]
        self._couts = [self._cout_tuile] * len(self._tuiles)

    def _rendre_bas(self, t, etat):
        """Fond entier en 1/6 de définition (Full HD : 320 × 180, ~1 ms), couvrant toute la grille de tuiles."""
        e = self.ECHELLE_BAS
        cols, lignes = self._grille_dim
        lw, lh = cols * self.TUILE // e, lignes * self.TUILE // e
        if self._bas is None or self._bas.width() != lw or self._bas.height() != lh:
            self._bas = QImage(lw, lh, QImage.Format.Format_RGB32)
        params, couleurs = etat
        p = QPainter(self._bas)
        p.scale(1.0 / e, 1.0 / e)
        self._dessiner_taches(p, t, QRectF(0, 0, lw * e, lh * e), params, couleurs)
        p.end()
        self._etat_bas = etat
        return self._bas

    def _poser_bas(self, pm, rects):
        """Agrandit ce que montrent les tuiles (lissage bilinéaire) dans l'image `pm`, seulement dans `rects`."""
        e = self.ECHELLE_BAS
        bas = self._bas_aff
        cible = QRectF(0, 0, bas.width() * e, bas.height() * e)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        for r in (rects if rects is not None else [None]):
            if r is not None:
                p.setClipRect(r)
            p.drawImage(cible, bas)
        p.end()

    def _ecarts_tuiles(self):
        """Écart (niveaux sur 255) entre le fond du moment et ce que montre chaque tuile : différence de pixels en 1/6
        de définition, moyennée par blocs de 30 px (Qt, ~0,3 ms), maximum des blocs de la tuile × MARGE_BLOC."""
        d = self._bas.copy()
        p = QPainter(d)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
        p.drawImage(0, 0, self._bas_aff)
        p.end()
        cols, lignes = self._grille_dim
        sb = self.SOUS_BLOCS
        petit = d.scaled(cols * sb, lignes * sb, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
        octets = bytes(petit.constBits())[:petit.sizeInBytes()]
        bpl = petit.bytesPerLine()
        res = []
        for ty in range(lignes):
            for tx in range(cols):
                m = 0
                for yy in range(ty * sb, ty * sb + sb):
                    a = yy * bpl + tx * sb * 4
                    ligne = octets[a:a + sb * 4]
                    m = max(m, max(ligne[0::4]), max(ligne[1::4]), max(ligne[2::4]))
                res.append(m * self.MARGE_BLOC + (1.0 if m else 0.0))      # + 1 : arrondis du rendu en 1/6
        return res

    def _copier_tuiles(self, choisies):
        """Ce que montrent les tuiles `choisies` = fond du moment (en 1/6), puis agrandi dans le cache."""
        e = self.ECHELLE_BAS
        p = QPainter(self._bas_aff)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        rects = []
        for i in choisies:
            r = self._tuiles[i]
            rb = QRect(r.x() // e, r.y() // e, r.width() // e, r.height() // e)
            p.drawImage(rb.topLeft(), self._bas, rb)
            rects.append(r)
        p.end()
        self._poser_bas(self._cache, rects)
        return rects

    # -------------------------------------------------------------- le tic : seul endroit où l'affiché change
    def _lueur_a_bouger(self):
        """La lueur posée n'est pas encore là où elle doit être (mouvement, apparition, extinction)."""
        on = self._lueur_voulue()
        if self._lueur_aff is None:
            return on
        return (not on) or abs(self._lx.valeur - self._lx.cible) > .3 or abs(self._ly.valeur - self._ly.cible) > .3 \
            or abs(self._li.valeur - self._li.cible) > .002 or abs(self._lx.vitesse) + abs(self._ly.vitesse) > 3

    def _lueur_voulue(self):
        """Lueur à montrer : réglage « lueur_souris » (Paramètres › Graphismes, lot N) et curseur dans la fenêtre."""
        return self._reglage("lueur_souris") and self._curseur_dedans()

    def _curseur_dedans(self):
        """Curseur dans la fenêtre active (suivi de la souris par le fond et la forme, lueur)."""
        if self._sortie or self._souris is None or not self._fenetre_active():
            return False
        x, y = self._souris
        return 0 <= x < self.width() and 0 <= y < self.height()

    def _lire_curseur(self):
        """Position du curseur par QCursor (les cartes et les textes avalent les mouvements de souris) ; une position
        qui a changé depuis le tic précédent fait foi (hors écran, seuls les événements de la QWindow la donnent)."""
        try:
            from PySide6.QtGui import QCursor
            q = self.mapFromGlobal(QCursor.pos())
        except RuntimeError:
            return
        q = (q.x(), q.y())
        if q != self._qcurseur:
            premier = self._qcurseur is None
            self._qcurseur = q
            if premier and self._souris is not None:
                return                                     # première lecture : les événements font déjà foi
            if 0 <= q[0] < self.width() and 0 <= q[1] < self.height():
                self._souris = (float(q[0]), float(q[1]))
                self._sortie = False
            else:
                self._sortie = True                        # curseur sorti de la fenêtre

    def _avancer_lueur(self, dt):
        """Ressorts de la lueur ; rend la région à redessiner (ancienne + nouvelle place) ou None."""
        voulue = self._lueur_voulue()
        if voulue:
            x, y = self._souris
            if self._li.valeur < .03 and self._li.cible < .5:      # lueur éteinte : elle naît sous le curseur
                self._lx.poser(x)
                self._ly.poser(y)
            else:
                self._lx.cible, self._ly.cible = float(x), float(y)
            self._li.cible = 1.0
        else:
            self._li.cible = 0.0
        if dt > 0:
            self._lx.pas(dt)
            self._ly.pas(dt)
            self._li.pas(dt)
        self._lx.au_repos(.2)
        self._ly.au_repos(.2)
        if self._li.au_repos(.002) and self._li.valeur <= 0.0:
            self._li.valeur = 0.0
        i = max(0.0, min(1.0, self._li.valeur))
        avant_zone, avant = self._zone_lueur, self._lueur_aff
        if i <= .004:
            nouveau, zone = None, None
        else:
            x, y = self._lx.valeur, self._ly.valeur
            k = max(0.0, min(1.0, x / max(1.0, self.width())))
            nouveau = (round(x * 4) / 4, round(y * 4) / 4, round(i * 256) / 256, round(k * 64) / 64)
            zone = self._zone_de(nouveau[0], nouveau[1])
        if nouveau == avant:
            return None
        self._lueur_aff, self._zone_lueur = nouveau, zone
        region = QRegion()
        for z in (avant_zone, zone):          # deux carrés (ancienne et nouvelle place), pas leur rectangle englobant
            if z is not None:
                region = region.united(QRegion(z))
        return region

    def _suivre_curseur_fond(self, dt):
        """Parallaxe : cible = curseur (dernière position connue) ; ressort amorti. Rend True si elle bouge."""
        cx = cy = 0.0
        if self._reglage("fond_souris") and self._curseur_dedans():
            x, y = self._souris
            w2, h2 = max(1.0, self.width() / 2), max(1.0, self.height() / 2)
            p = self.PARALLAXE * min(1.0, self._intensite())
            cx = max(-1.0, min(1.0, (x - w2) / w2)) * p
            cy = max(-1.0, min(1.0, (y - h2) / h2)) * p
        k, c = self.RESSORT_PARALLAXE
        for _ in range(4):
            h = dt / 4
            self._vx += (-k * (self._px - cx) - c * self._vx) * h
            self._vy += (-k * (self._py - cy) - c * self._vy) * h
            self._px += self._vx * h
            self._py += self._vy * h
        if abs(self._px - cx) < .05 and abs(self._py - cy) < .05 and abs(self._vx) < .05 and abs(self._vy) < .05:
            self._px, self._py, self._vx, self._vy = cx, cy, 0.0, 0.0
            return False
        return True

    def _tic_fond(self):
        debut = time.perf_counter()
        st = self.stats_fond
        if self._transition_en_cours() or self._voile_en_cours():
            # changement de page / fondu de thème : TOUT est figé (lueur comprise, rien ne s'éteint), aucun dessin ;
            # la dérive n'avance pas : aucun saut à la reprise
            self._derniere = debut
            if self._t_fond.interval() != self._periode():
                self._t_fond.setInterval(self._periode())
            return
        attendu = self._t_fond.interval()
        retard = 0.0 if self._derniere is None else (debut - self._derniere) * 1000 - attendu
        dt = 0.0 if self._derniere is None else min(.25, debut - self._derniere)
        self._derniere = debut
        self._lire_curseur()
        permis = self._fond_permis()
        if permis and self._reglage("fond_anime"):
            self._tau += dt * self._vitesse_derive
        vive = self._suivre_curseur_fond(dt) if permis else False
        st["tics"] += 1
        # J10 lot L : quand la forme tourne, le tic bat plus vite (voir _periode) ; lueur, forme et fond gardent chacun
        # leur cadence, et la forme et le fond (tuiles) ne sont jamais faits dans le même tic
        forme_on = self._forme_permise()
        if forme_on:
            self._dt_lueur += dt
            if (debut - self._dernier_lueur) * 1000 >= self._periode_fond(True) - 5:
                self._dernier_lueur = debut
                region = self._avancer_lueur(self._dt_lueur)
                self._dt_lueur = 0.0
            else:
                region = None
        else:
            self._dt_lueur = 0.0
            region = self._avancer_lueur(dt)
        lueur = region is not None
        region_forme = None
        if forme_on:
            self._dt_forme += dt
        fond_actif = bool(self._cache_mode and self._cache is not None and self._cache_cle is not None and self._tuiles)
        # lot M (relecteur) : pendant que la lueur bouge, le fond (tuiles de la parallaxe) passe à la cadence lente :
        # les tics restent libres pour la lueur (≥ 50 i/s visés) ; la parallaxe (ressort de ~1,2 s, ≤ 30 px) suit
        # toujours, par pas plus espacés
        lueur_bouge = self._lueur_aff is not None and self._lueur_a_bouger()
        per_fond = self._periode_fond(False) if lueur_bouge else self._periode_fond(vive)
        ecoule_fond = (debut - self._dernier_travail_fond) * 1000
        ecoule_forme = (debut - self._dernier_forme) * 1000
        i_forme = self._intervalle_forme()
        # lot M (correction du relecteur) : échéancier qui rattrape les tics en retard (appli chargée : le minuteur
        # glisse et « une image tous les deux tics » perdait jusqu'à 40 % des images permises par le budget). La
        # moyenne reste bornée par i_forme ; jamais deux images à moins d'une demi-période l'une de l'autre.
        if ecoule_forme > 3 * i_forme:
            self._prochaine_forme = debut                  # reprise après une pause : pas de rafale de rattrapage
        demi_tic = .5 * self._t_fond.interval() / 1000.0
        forme_due = (forme_on and debut >= self._prochaine_forme - demi_tic
                     and ecoule_forme >= .5 * i_forme) or \
            (self._forme_aff is not None and not self._reglage("forme_3d"))
        faire_fond = fond_actif and ((not forme_on and not lueur_bouge) or ecoule_fond >= per_fond - 5)
        if forme_on and forme_due and faire_fond:
            if ecoule_fond / per_fond >= ecoule_forme / max(1, i_forme):   # le plus en retard d'abord, l'autre au tic suivant
                forme_due = False
            else:
                faire_fond = False
        if forme_due:
            self._prochaine_forme = max(self._prochaine_forme + i_forme / 1000.0, debut + .5 * i_forme / 1000.0)
            self._dernier_forme = debut
            region_forme = self._avancer_forme(min(.25, self._dt_forme), forme_on)
            self._dt_forme = 0.0
            if region_forme is not None:
                region = region_forme if region is None else region.united(region_forme)
        if forme_on:
            periode_fond_s = max(per_fond, min(2 * per_fond, ecoule_fond)) / 1000.0
        else:
            periode_fond_s = self._t_fond.interval() / 1000.0
        reste = False
        choisies = []
        plein = False
        if faire_fond:
            self._dernier_travail_fond = debut
            t = theme.courant()
            etat = self._etat_courant(t)
            change = self._etat_bas is None or etat[0] != self._etat_bas[0] or \
                [c.rgba() for c in etat[1]] != [c.rgba() for c in self._etat_bas[1]]
            if change:
                self._rendre_bas(t, etat)
            if change or self._tuiles_en_retard:           # rien n'a bougé et tout est à jour : aucune mesure
                ecarts = self._ecarts_tuiles()
                emax = max(ecarts)
                st["ecart_max"] = max(st["ecart_max"], emax)
                if self._mode_plein(debut):
                    # image ENTIÈRE (PC assez rapide) : tout le fond avance d'un coup, aucune couture entre tuiles
                    self._tuiles_en_retard = emax >= self.SEUIL_PLEIN
                    if self._tuiles_en_retard and (debut - self._dernier_plein) * 1000 >= self._intervalle_plein() - 5:
                        plein = True
                        choisies = list(range(len(self._tuiles)))
                        self._bas_aff = self._bas.copy()
                        self._poser_bas(self._cache, None)
                        self._dernier_plein = debut
                        region = QRegion(self.rect())
                        self._vitesse_derive = 1.0
                    reste = self._tuiles_en_retard
                else:
                    candidates = sorted(((e, i) for i, e in enumerate(ecarts) if e >= self.SEUIL_NIVEAUX),
                                        reverse=True)
                    self._tuiles_en_retard = bool(candidates)
                    ecart_restant = 0.0
                    if candidates:
                        periode_s = periode_fond_s
                        budget = min(self.BUDGET_MAX_MS, self.BUDGET_MS_S / self._facteur * periode_s)
                        if lueur:
                            budget -= self._cout_lueur
                        # les plus en retard d'abord, tant que leur coût mesuré (par tuile) tient dans le budget
                        prevu = 0.0
                        for e, i in candidates:
                            c = self._couts[i] if i < len(self._couts) else self._cout_tuile
                            if choisies and (prevu + c > budget or len(choisies) >= self.TUILES_MAX):
                                ecart_restant = e
                                st["reste_max"] = max(st.get("reste_max", 0.0), e)
                                reste = True
                                break
                            choisies.append(i)
                            prevu += c
                        rects = self._copier_tuiles(choisies)
                        if region is None:
                            region = QRegion()
                        for r in rects:
                            region = region.united(QRegion(r))
                    # PC trop lent pour suivre : la dérive ralentit (jusqu'au quart) plutôt que de laisser des
                    # coutures visibles entre tuiles ; elle reprend sa vitesse dès que le dessin suit
                    cible = 1.0 if ecart_restant <= 1.5 * self.SEUIL_NIVEAUX else \
                        max(self.VITESSE_MIN, 1.5 * self.SEUIL_NIVEAUX / ecart_restant)
                    self._vitesse_derive += (cible - self._vitesse_derive) * .15
                st["vitesse_somme"] = st.get("vitesse_somme", 0.0) + self._vitesse_derive
        if region is not None and not region.isEmpty():
            # UNE passe : tuiles (ou image entière) + ancienne et nouvelle place de la lueur, dessinées maintenant
            # (repaint : coût mesuré ici, budget des images suivantes ajusté)
            d0 = time.perf_counter()
            self.repaint(region)
            ms = (time.perf_counter() - d0) * 1000
            st["dessin_max_ms"] = max(st["dessin_max_ms"], ms)
            st["redessins"] += 1
            if plein:
                total_plein = (time.perf_counter() - debut) * 1000
                self._cout_plein = total_plein if self._cout_plein is None else .7 * self._cout_plein + .3 * total_plein
                if self._mesures_tuiles >= 20:     # coût des tuiles connu : le rapport réel affine l'estimation
                    self._ratio_plein = max(.2, min(2.0, total_plein / (self._cout_tuile * len(self._tuiles))))
                st["pleins"] = st.get("pleins", 0) + 1
            elif choisies:
                mesure = max(.1, ms - (self._cout_lueur if lueur else 0.0))
                if len(self._couts) != len(self._tuiles):
                    self._couts = [self._cout_tuile] * len(self._tuiles)
                prevu = sum(self._couts[i] for i in choisies) or 1.0
                for i in choisies:                         # coût mesuré réparti au prorata des coûts prévus
                    self._couts[i] = .6 * self._couts[i] + .4 * self._couts[i] * mesure / prevu
                self._cout_tuile = .7 * self._cout_tuile + .3 * mesure / len(choisies)
                self._mesures_tuiles += 1
            elif lueur and region_forme is None:
                self._cout_lueur = .7 * self._cout_lueur + .3 * ms
            elif region_forme is not None:                     # J10 lot L : zone de la forme (sans tuiles)
                self._cout_forme_dessin = .8 * self._cout_forme_dessin + .2 * max(.1, ms - (self._cout_lueur
                                                                                         if lueur else 0.0))
            if region_forme is not None:
                st["formes"] += 1
                st["forme_ms_max"] = max(st["forme_ms_max"], ms + self._cout_forme_rendu)
            st["tuiles"] += len(choisies)
            if lueur:
                st["lueurs"] += 1
        total = (time.perf_counter() - debut) * 1000
        st["max_ms"] = max(st["max_ms"], total)
        st["total_ms"] = st.get("total_ms", 0.0) + total
        if total > 33:
            st["sup_33ms"] += 1
        bouge = vive or self._lueur_a_bouger()
        if not (permis or bouge or reste or forme_on):
            self._t_fond.stop()                            # plus rien à faire : rien ne tourne au repos
            return
        self._adapter_cadence(retard > self.LENT_MS, bouge)

    def _mode_plein(self, maintenant):
        """Image entière si elle coûte au plus PLEIN_MAX_MS (mesuré) ; inconnu → on essaie une fois. En mode tuiles,
        nouvel essai toutes les 30 s seulement si l'estimation (coût d'une tuile) le laisse espérer."""
        if self._cout_plein is None:
            return True
        if self._cout_plein <= self.PLEIN_MAX_MS:
            return True
        estime = self._cout_tuile * len(self._tuiles) * self._ratio_plein
        if estime <= .8 * self.PLEIN_MAX_MS and maintenant - self._sonde_plein > 30.0:
            self._sonde_plein = maintenant
            self._cout_plein = None
            return True
        return False

    def _intervalle_plein(self):
        """ms entre deux images entières : budget BUDGET_MS_S par seconde, jamais plus vite que PERIODE_LENTE_MS."""
        cout = self._cout_plein if self._cout_plein is not None else 0.0
        return max(self.PERIODE_LENTE_MS, 1000.0 * cout * self._facteur / self.BUDGET_MS_S)

    def _adapter_cadence(self, lent, vive):
        """Appli lente (tic en retard sur 4 des 8 derniers) → cadence ÷ 2 (jusqu'à ÷ 4) ; ~20 s de calme → × 2."""
        self._lents = (self._lents + [lent])[-8:]
        if sum(self._lents) >= 4 and self._facteur < 4:
            self._facteur *= 2
            self._lents = []
            self._calmes = 0
            self.stats_fond["reductions"] += 1
        elif not lent:
            self._calmes += 1
            if self._facteur > 1 and self._calmes >= 160:
                self._facteur //= 2
                self._calmes = 0
        else:
            self._calmes = 0
        p = self._periode(vive)
        if self._t_fond.interval() != p:
            self._t_fond.setInterval(p)


# ---------------------------------------------------------------------------------------------- verre
class Verre(QFrame):
    """Carte de verre : dégradé blanc translucide, reflet qui suit la souris, liseré spéculaire, ombre portée.

    `teinte` (QColor ou None) : lueur colorée dans le coin haut gauche (état de la carte).
    `marge_ombre` : espace laissé autour pour l'ombre (le contenu est placé à l'intérieur).
    """
    OMBRE = (10, 6, 10, 18)
    _toutes = weakref.WeakSet()      # testeur 04/12 n° 5 : pour vider_caches() au changement de thème / palette

    def __init__(self, parent=None, rayon=theme.RAYON, padding=(22, 18, 22, 18), survol=True, teinte=None):
        super().__init__(parent)
        self.rayon = rayon
        self.teinte = teinte
        self._survol = 0.0
        self._souris = None
        self.avec_survol = survol
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, survol)
        self.setMouseTracking(survol)
        o = self.OMBRE
        self.setContentsMargins(o[0] + padding[0], o[1] + padding[1], o[2] + padding[2], o[3] + padding[3])
        self._anim = None
        # J4 : retour au toucher (cartes cliquables seulement : cliquable = True)
        self.cliquable = False
        from .anim import Ondes, Ressort
        self._ondes = Ondes(self)
        self._appui = 0.0
        self._r_appui = Ressort(self, 0.0, 420, 20, quand=self._maj_appui)
        # 03/12/2026 (fluidité, retour de Louis : reflet saccadé, qui se téléporte en sortant) : le reflet est une
        # couche légère au-dessus de la carte en cache ; il suit la souris par ressort et s'efface SUR PLACE.
        self._rx = Ressort(self, 0.0, 240, 30, quand=self._maj_reflet)
        self._ry = Ressort(self, 0.0, 240, 30, quand=self._maj_reflet)
        self._ri = Ressort(self, 0.0, 160, 24, quand=self._maj_reflet)
        self._caches = {}
        self._caches_theme = None
        Verre._toutes.add(self)

    @classmethod
    def vider_caches(cls):
        """Testeur 04/12 n° 5 : thème / palette changés → images en cache de TOUTES les cartes oubliées (sinon celles
        des anciennes palettes s'accumulent : +190 Mo à 150 % après 50 changements)."""
        for v in list(cls._toutes):
            try:
                v._caches = {}
            except RuntimeError:
                pass

    def _maj_reflet(self, v):
        # seule la zone du reflet (rayon visible ~180 px) est redessinée, ancienne et nouvelle position : les jauges,
        # courbes et textes de la carte hors de cette zone ne sont pas refaits à chaque image.
        from PySide6.QtCore import QRect
        x, y = round(self._rx.valeur), round(self._ry.valeur)
        zone = QRect(x - 190, y - 190, 380, 380)
        avant = getattr(self, "_zone_reflet", None)
        self._zone_reflet = zone
        self.update(zone.united(avant) if avant is not None else zone)

    def _survol_q(self):
        return round(self._survol * 16) / 16          # pas de 1/16 : 17 images en cache au plus

    def corps(self):
        o = self.OMBRE
        lever = 3.0 * self._survol_q()
        return QRectF(self.rect()).adjusted(o[0], o[1] - lever, -o[2], -o[3] - lever)

    def definir_teinte(self, q):
        if (q is None) != (self.teinte is None) or (q is not None and q.rgba() != self.teinte.rgba()):
            self.teinte = q
            self.update()

    def _animer_survol(self, cible):
        stopper(self._anim)
        self._anim = anim_valeur(self, self._survol, cible, 600 if cible else 450, REBOND if cible else DOUX,
                                 self._maj_survol)

    def _maj_survol(self, v):
        self._survol = float(v)
        if self._survol == 0.0 and len(self._caches) > 2:
            # au repos : on ne garde que l'image de repos (testeur : 17-18 images par carte gardées sinon)
            self._caches = {k: v for k, v in self._caches.items() if k[-1] == 0.0}
        self.update()

    def _suivre_curseur(self, dt):
        """Chaque image pendant le survol : position RÉELLE du curseur (les textes de la carte avalent les mouvements
        de souris) ; curseur sorti sans événement de sortie : on éteint (filet de sécurité)."""
        from .anim import curseur_dans
        dedans, pos = curseur_dans(self)
        if dedans is None:
            return                                  # essais sans écran : mouseMoveEvent fait le travail
        if not dedans:
            self._fin_survol()
            return
        if self._ri.valeur < 0.05 and self._ri.cible < 0.5:
            self._rx.poser(pos.x())
            self._ry.poser(pos.y())
            self._ri.vers(1.0)
        elif abs(pos.x() - self._rx.cible) > .5 or abs(pos.y() - self._ry.cible) > .5:
            self._rx.vers(pos.x())
            self._ry.vers(pos.y())

    def _fin_survol(self):
        from .anim import Horloge
        Horloge.get().desabonner(self._suivre_curseur)
        self._ri.vers(0.0)                     # s'efface là où il est : plus de saut vers le coin
        self._animer_survol(0.0)

    def hideEvent(self, e):
        from .anim import Horloge
        Horloge.get().desabonner(self._suivre_curseur)
        if self._survol or self._ri.valeur:
            stopper(self._anim)
            self._survol = 0.0
            self._ri.poser(0.0)
        super().hideEvent(e)

    def enterEvent(self, e):
        if self.avec_survol:
            from .anim import Horloge
            Horloge.get().abonner(self._suivre_curseur)
            self._animer_survol(1.0)
            pos = e.position() if hasattr(e, "position") else None
            if pos is not None and self._ri.valeur < 0.05:
                self._rx.poser(pos.x())
                self._ry.poser(pos.y())
            self._ri.vers(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        if self.avec_survol:
            self._fin_survol()
        super().leaveEvent(e)

    def _maj_appui(self, v):
        self._appui = v
        self.update()

    def mousePressEvent(self, e):
        if self.cliquable and e.button() == Qt.MouseButton.LeftButton:
            self._ondes.lancer(e.position())
            self._r_appui.vers(1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self.cliquable:
            self._r_appui.vers(0.0, vitesse=-6.0)
        super().mouseReleaseEvent(e)

    def mouseMoveEvent(self, e):
        if self.avec_survol:
            pos = e.position()
            if self._ri.valeur < 0.05 and self._ri.cible < 0.5:
                self._rx.poser(pos.x())
                self._ry.poser(pos.y())
                self._ri.vers(1.0)
            else:
                self._rx.vers(pos.x())
                self._ry.vers(pos.y())
        super().mouseMoveEvent(e)

    def paintEvent(self, e):
        # 03/12/2026 : la carte (ombres, verre, teinte, liseré) vient TOUJOURS d'une image en cache, une par pas de survol
        # (lever et ombre) ; par-dessus : enfoncement (échelle), reflet qui suit la souris, ondes. Avant, chaque
        # mouvement de souris refaisait les 9 couches d'ombre : saccades.
        t = theme.courant()
        q = self._survol_q()
        ratio = self.devicePixelRatioF()
        cle = (self.width(), self.height(), t["nom"], self.teinte.rgba() if self.teinte is not None else None, ratio, q)
        if self._caches_theme != t["nom"]:             # testeur 04/12 n° 5 : jamais les images d'une autre palette
            self._caches, self._caches_theme = {}, t["nom"]
        pm = self._caches.get(cle)
        if pm is None:
            if len(self._caches) > 40:
                self._caches.clear()
            from PySide6.QtGui import QPixmap
            pm = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            pm.setDevicePixelRatio(ratio)
            pm.fill(Qt.GlobalColor.transparent)
            pp = QPainter(pm)
            self._dessiner(pp)
            pp.end()
            self._caches[cle] = pm
        p = QPainter(self)
        r = self.corps()
        if self._appui:
            ech = 1 - .02 * self._appui                       # enfoncement à ressort vers le centre
            p.translate(r.center())
            p.scale(ech, ech)
            p.translate(-r.center())
        p.drawPixmap(0, 0, pm)
        ri = self._ri.valeur
        if ri > 0.004 or self._ondes.liste:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            rayon = min(self.rayon, r.height() / 2)
            chemin = QPainterPath()
            chemin.addRoundedRect(r, rayon, rayon)
            if ri > 0.004:
                rg = QRadialGradient(QPointF(self._rx.valeur, self._ry.valeur), 360)
                rg.setColorAt(0, alpha(t["verre_reflet"], t["verre_reflet"].alphaF() * .75 * min(1.0, ri)))
                rg.setColorAt(.5, alpha(t["verre_reflet"], 0))
                p.fillPath(chemin, QBrush(rg))
            self._ondes.dessiner(p, chemin, t["bleu"], .16)
        p.end()

    def _dessiner(self, p):
        t = theme.courant()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.corps()
        rayon = min(self.rayon, r.height() / 2)
        sv = self._survol_q()
        # ombre douce (plusieurs couches : flou approché), plus ample au survol
        ombre = t["ombre"]
        couches = 9
        for i in range(couches):
            k = (i + 1) / couches
            etendue = 2 + 16 * k + 6 * sv
            rr = r.adjusted(-etendue * .55, -etendue * .25 + 8, etendue * .55, etendue * .7 + 4 * sv)
            chemin = QPainterPath()
            chemin.addRoundedRect(rr, rayon + etendue * .5, rayon + etendue * .5)
            p.fillPath(chemin, alpha(ombre, ombre.alphaF() * 0.16 * (1 - k) ** 1.6))
        chemin = QPainterPath()
        chemin.addRoundedRect(r, rayon, rayon)
        # verre : linear-gradient(160deg, 13 %, 4 % à 45 %, 7 %)
        ang = math.radians(160 - 90)
        dx, dy = math.cos(ang) * r.height() * .6, math.sin(ang) * r.height() * .6
        g = QLinearGradient(r.center() - QPointF(dx, dy), r.center() + QPointF(dx, dy))
        g.setColorAt(0, t["verre_haut"])
        g.setColorAt(.45, t["verre_bas"])
        g.setColorAt(1, melange(t["verre_bas"], t["verre_haut"], .35))
        p.fillPath(chemin, QBrush(g))
        # lueur d'état (teinte) en haut à gauche
        if self.teinte is not None:
            lg = QRadialGradient(r.topLeft() + QPointF(r.width() * .12, 0), max(160.0, r.width() * .55))
            lg.setColorAt(0, alpha(self.teinte, .22 if t["nom"] == "sombre" else .16))
            lg.setColorAt(1, alpha(self.teinte, 0))
            p.fillPath(chemin, QBrush(lg))
        # reflet : radial-gradient(420px at souris, blanc 16 %, transparent 45 %)
        centre = QPointF(r.left() + r.width() * .3, r.top())          # reflet de repos (fixe, dans le cache)
        rg = QRadialGradient(centre, 420)
        rg.setColorAt(0, alpha(t["verre_reflet"], t["verre_reflet"].alphaF() * (0.7 + 0.2 * sv)))
        rg.setColorAt(.45, alpha(t["verre_reflet"], 0))
        p.fillPath(chemin, QBrush(rg))
        # liseré spéculaire 135° : clair en haut à gauche, presque rien au milieu, un peu en bas à droite
        lg = QLinearGradient(r.topLeft(), r.bottomRight())
        lg.setColorAt(0, t["lisere_haut"])
        lg.setColorAt(.35, t["lisere_milieu"])
        lg.setColorAt(.6, alpha(t["lisere_milieu"], t["lisere_milieu"].alphaF() * .3))
        lg.setColorAt(1, t["lisere_bas"])
        p.setPen(QPen(QBrush(lg), 1.0))
        p.drawPath(chemin.translated(0, 0))
        # inset 0 1px 0 blanc 35 % : fine lumière sur le bord haut
        p.setPen(QPen(alpha(t["lisere_haut"], t["lisere_haut"].alphaF() * .45), 1.0))
        p.setClipPath(chemin)
        p.drawLine(QPointF(r.left() + rayon * .6, r.top() + 1.2), QPointF(r.right() - rayon * .6, r.top() + 1.2))


# ---------------------------------------------------------------------------------------------- pastille
class Pastille(QWidget):
    """Point d'état lumineux : couleur animée au changement + onde qui s'élargit une fois ; `vivant` = respire."""

    def __init__(self, ton="inconnu", taille=10, vivant=False, parent=None):
        super().__init__(parent)
        self.taille = taille
        self.ton = ton
        self._couleur = theme.ton(ton)
        self._onde = 0.0
        self._respire = 0.0
        self.setFixedSize(taille + 14, taille + 14)
        self.vivant = None
        if vivant:
            self.vivant = QTimer(self)
            self.vivant.timeout.connect(self._souffle)
            self.vivant.start(2600)
        self._abonne = False   # J4 : respiration continue (halo qui gonfle doucement) via l'horloge partagée

    RESPIRENT = ("ok", "gardien", "travaux", "attention", "panne")

    def showEvent(self, e):
        super().showEvent(e)
        if not self._abonne:
            from .anim import HorlogeLente as Horloge
            self._abonne = True
            Horloge.get().abonner(self._tic)

    def hideEvent(self, e):
        super().hideEvent(e)
        if self._abonne:
            from .anim import HorlogeLente as Horloge
            self._abonne = False
            Horloge.get().desabonner(self._tic)

    def _tic(self, dt):
        try:
            if self.ton in self.RESPIRENT:
                # « ok » respire lentement : une image sur deux suffit (7,5 i/s) ; les alertes à 15 i/s
                self._n_tic = getattr(self, "_n_tic", 0) + 1
                if self.ton != "ok" or self._n_tic % 2 == 0:
                    self.update()
        except RuntimeError:
            from .anim import HorlogeLente as Horloge
            Horloge.get().desabonner(self._tic)

    def _souffle(self):
        if self.isVisible():
            anim_valeur(self, 0.0, 1.0, 1500, DOUX, self._maj_onde)

    def set_ton(self, ton, animer=True):
        cible = theme.ton(ton)
        if ton == self.ton and cible.rgba() == self._couleur.rgba():
            return
        depart = QColor(self._couleur)
        self.ton = ton
        if not animer:
            self._couleur = cible
            self.update()
            return
        anim_valeur(self, 0.0, 1.0, 700, DOUX, lambda v: self._maj_couleur(depart, cible, v))
        anim_valeur(self, 0.0, 1.0, 1100, DOUX, self._maj_onde)

    def rafraichir_theme(self):
        self._couleur = theme.ton(self.ton)
        self.update()

    def _maj_couleur(self, a, b, v):
        self._couleur = melange(a, b, float(v))
        self.update()

    def _maj_onde(self, v):
        self._onde = float(v)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self.taille / 2
        if self.ton == "reseau":
            # appareil sans réseau : petit réseau maillé (dessin simple, pas le logo de Tailscale) au lieu du point
            halo = QRadialGradient(c, r * 2.2)
            halo.setColorAt(0, alpha(self._couleur, .30))
            halo.setColorAt(1, alpha(self._couleur, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(halo))
            p.drawEllipse(c, r * 2.2, r * 2.2)
            s = self.taille + 8
            icones.dessiner(p, "maille", QRectF(c.x() - s / 2, c.y() - s / 2, s, s), self._couleur, 2.2)
            p.end()
            return
        if 0 < self._onde < 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(self._couleur, .45 * (1 - self._onde)))
            rr = r + 6 * self._onde
            p.drawEllipse(c, rr, rr)
        # J4 : respiration (rythme plus rapide pour une panne, lent quand tout va bien)
        if self.ton in self.RESPIRENT:
            from .anim import phase
            periode = {"panne": 1.1, "gardien": 1.6, "travaux": 2.0, "attention": 2.0}.get(self.ton, 3.2)
            b = (math.sin(phase() * 2 * math.pi / periode + hash(id(self)) % 7) + 1) / 2
        else:
            b = 0.0
        halo = QRadialGradient(c, r * (2.0 + .7 * b))
        halo.setColorAt(0, alpha(self._couleur, .45 + .25 * b))
        halo.setColorAt(1, alpha(self._couleur, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(c, r * (2.0 + .7 * b), r * (2.0 + .7 * b))
        p.setBrush(self._couleur)
        p.drawEllipse(c, r * (1 + .08 * b), r * (1 + .08 * b))
        p.setBrush(QColor(255, 255, 255, 90))
        p.drawEllipse(c + QPointF(-r * .3, -r * .3), r * .32, r * .32)
        p.end()


# ---------------------------------------------------------------------------------------------- orbe
class Orbe(QWidget):
    """L'orbe d'Ensemble (bleu, reflet blanc, touche rose), teinté selon l'état global."""

    def __init__(self, taille=26, parent=None):
        super().__init__(parent)
        self.setFixedSize(round(taille * 1.55) + 4, round(taille * 1.55) + 4)
        self.taille = taille
        self.ton = "ok"
        self._mix = 0.0
        self._de = None
        self._vers = None
        self._tour = 0.0

    def set_ton(self, ton):
        if ton == self.ton:
            return
        self._de, self._vers, self.ton = self._couleurs(self.ton), self._couleurs(ton), ton
        anim_valeur(self, 0.0, 1.0, 900, DOUX, self._maj)
        anim_valeur(self, 0.0, 1.0, 1100, REBOND, self._maj_tour)

    def _maj(self, v):
        self._mix = float(v)
        self.update()

    def _maj_tour(self, v):
        self._tour = math.sin(float(v) * math.pi) * 18
        self.update()

    @staticmethod
    def _couleurs(ton):
        if ton == "panne":
            return QColor("#ff5c7a"), QColor("#6e1a2e"), QColor("#ffb36b")
        if ton in ("attention", "travaux"):
            return QColor("#ffb347"), QColor("#7a3d0a"), QColor("#ff7fb0")
        if ton in ("hors_ligne", "inconnu"):
            return QColor("#8a93b8"), QColor("#262b45"), QColor("#b9c0dd")
        return tuple(QColor(x) for x in theme.courant()["orbe"])     # J8 lot 3 : couleurs de la palette

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cible = self._couleurs(self.ton)
        if self._de is not None and self._mix < 1:
            coul = [melange(a, b, self._mix) for a, b in zip(self._de, cible)]
        else:
            coul = cible
        coeur, bord, touche = coul
        s = self.taille
        c = QPointF(self.width() / 2, self.height() / 2 - 2)
        p.translate(c)
        p.rotate(self._tour)
        p.translate(-c)
        r = QRectF(c.x() - s / 2, c.y() - s / 2, s, s)
        # ombre colorée sous l'orbe (0 4px 14px bleu 55 %)
        rl = min(s * .72, self.width() / 2 - s * .18 - 1)
        lueur = QRadialGradient(c + QPointF(0, s * .16), rl)
        lueur.setColorAt(0, alpha(coeur, .5))
        lueur.setColorAt(1, alpha(coeur, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(lueur))
        p.drawEllipse(c + QPointF(0, s * .16), rl, rl)
        base = QRadialGradient(QPointF(r.left() + s * .3, r.top() + s * .7), s * .8)
        base.setColorAt(0, coeur)
        base.setColorAt(1, bord)
        p.setBrush(QBrush(base))
        p.drawEllipse(r)
        rose = QRadialGradient(QPointF(r.left() + s * .7, r.top() + s * .75), s * .55)
        rose.setColorAt(0, alpha(touche, .9))
        rose.setColorAt(1, alpha(touche, 0))
        p.setBrush(QBrush(rose))
        p.drawEllipse(r)
        # ombre interne en bas à droite
        dedans = QRadialGradient(QPointF(r.left() + s * .35, r.top() + s * .35), s * .75)
        dedans.setColorAt(.6, QColor(0, 0, 30, 0))
        dedans.setColorAt(1, QColor(0, 0, 30, 120))
        p.setBrush(QBrush(dedans))
        p.drawEllipse(r)
        reflet = QRadialGradient(QPointF(r.left() + s * .32, r.top() + s * .28), s * .32)
        reflet.setColorAt(0, QColor(255, 255, 255, 242))
        reflet.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(reflet))
        p.drawEllipse(r)
        p.end()


# ---------------------------------------------------------------------------------------------- jauge
class Jauge(QWidget):
    """Anneau de progression (bleu → rose, orange / rouge si chargé), valeur animée, texte au centre."""

    def __init__(self, titre, diametre=104, seuils=(.75, .9), parent=None):
        super().__init__(parent)
        self.titre = titre
        self.diametre = diametre
        self.seuils = seuils
        self.valeur = None
        self._affiche = 0.0
        self.centre = "—"
        self.dessous = ""
        self.setMinimumSize(diametre + 8, diametre + 44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._anim = None

    def sizeHint(self):
        return QSize(self.diametre + 30, self.diametre + 44)

    def set(self, fraction, centre, dessous=""):
        self.centre, self.dessous = centre, dessous
        if fraction is None:
            self.valeur = None
            self.update()
            return
        if self.valeur is not None and abs(fraction - self.valeur) < 1e-4:
            self.update()
            return
        self.valeur = fraction
        stopper(self._anim)
        self._anim = anim_valeur(self, self._affiche, float(fraction), 900, DOUX, self._maj)

    def _maj(self, v):
        self._affiche = float(v)
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = self.diametre
        ep = 9.0
        r = QRectF((self.width() - d) / 2 + ep / 2, ep / 2 + 2, d - ep, d - ep)
        p.setPen(QPen(t["piste"], ep, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 0, 360 * 16)
        if self.valeur is not None and self._affiche > 0.002:
            v = self._affiche
            if v >= self.seuils[1]:
                c1, c2 = t["orange"], t["rouge"]
            elif v >= self.seuils[0]:
                c1, c2 = t["bleu"], t["orange"]
            else:
                c1, c2 = t["bleu"], t["rose"]
            # le dégradé conique part du haut dans le sens inverse des aiguilles, l'arc dans le sens des aiguilles :
            # position f de l'arc = paramètre 1 - f du dégradé (le bout rond du départ, vers 0, reste en c1)
            g = QConicalGradient(r.center(), 90)
            g.setColorAt(0, c1)
            g.setColorAt(max(.001, 1 - min(.995, v)), c2)
            g.setColorAt(1, c1)
            pen = QPen(QBrush(g), ep, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(r, 90 * 16, -round(v * 360 * 16))
        p.setPen(t["texte"])
        p.setFont(theme.police(round(d * .2), QFont.Weight.Bold, chiffres=True))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.centre)
        p.setPen(t["discret"])
        p.setFont(theme.police(13, QFont.Weight.DemiBold))
        bas = QRectF(0, d + 8, self.width(), 18)
        p.drawText(bas, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.titre)
        if self.dessous:
            p.setPen(t["tres_discret"])
            p.setFont(theme.police(11.5))
            p.drawText(QRectF(0, d + 25, self.width(), 16), Qt.AlignmentFlag.AlignHCenter, self.dessous)
        p.end()


# ---------------------------------------------------------------------------------------------- barre
class Barre(QWidget):
    """Barre de remplissage arrondie, animée (bleu → rose ; orange / rouge au-delà des seuils)."""

    def __init__(self, hauteur=7, seuils=(.75, .9), parent=None):
        super().__init__(parent)
        self.setFixedHeight(hauteur)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.seuils = seuils
        self.valeur = None
        self._affiche = 0.0
        self._anim = None
        self.couleur_fixe = None

    def set(self, fraction):
        if fraction is None:
            self.valeur = None
            self.update()
            return
        fraction = max(0.0, min(1.0, float(fraction)))
        if self.valeur is not None and abs(fraction - self.valeur) < 1e-4:
            return
        self.valeur = fraction
        stopper(self._anim)
        self._anim = anim_valeur(self, self._affiche, fraction, 900, DOUX, self._maj)

    def _maj(self, v):
        self._affiche = float(v)
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        h = r.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t["piste"])
        p.drawRoundedRect(r, h / 2, h / 2)
        if self.valeur is not None and self._affiche > 0:
            w = max(h, r.width() * self._affiche)
            v = self._affiche
            if self.couleur_fixe is not None:
                c1 = c2 = self.couleur_fixe
            elif v >= self.seuils[1]:
                c1, c2 = t["orange"], t["rouge"]
            elif v >= self.seuils[0]:
                c1, c2 = t["bleu"], t["orange"]
            else:
                c1, c2 = t["bleu"], t["rose"]
            g = QLinearGradient(r.left(), 0, r.left() + w, 0)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(QRectF(r.left(), r.top(), w, h), h / 2, h / 2)
        p.end()


# ---------------------------------------------------------------------------------------------- puce
class Puce(QWidget):
    """Pilule (.present d'Ensemble) : petit point coloré facultatif + texte."""

    def __init__(self, texte_="", ton=None, mono=False, parent=None):
        super().__init__(parent)
        self.mono = mono
        self.ton = ton
        self._texte = texte_
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._police()

    def _police(self):
        self.f = theme.police_mono(12) if self.mono else theme.police(12.5, QFont.Weight.DemiBold)
        self.updateGeometry()

    def set(self, texte_, ton=None):
        if texte_ != self._texte or ton != self.ton:
            self._texte, self.ton = texte_, ton
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(self.f)
        w = fm.horizontalAdvance(self._texte) + 24 + (12 if self.ton else 0)
        return QSize(math.ceil(w), 26)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        fond = t["puce"]
        bord = t["puce_bord"]
        if self.ton:
            tc = theme.ton(self.ton)
            fond = alpha(tc, .14 if t["nom"] == "sombre" else .10)
            bord = alpha(tc, .30)
        p.setBrush(fond)
        p.setPen(QPen(bord, 1))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        x = 12.0
        if self.ton:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.ton(self.ton))
            p.drawEllipse(QPointF(x + 3, r.center().y()), 3.5, 3.5)
            x += 12
        p.setPen(t["texte"] if not self.ton else melange(theme.ton(self.ton), t["texte"], .35))
        p.setFont(self.f)
        p.drawText(QRectF(x, 0, r.width() - x, self.height()), Qt.AlignmentFlag.AlignVCenter, self._texte)
        p.end()


# ---------------------------------------------------------------------------------------------- bouton
class Bouton(QAbstractButton):
    """Bouton pilule : 'principal' (dégradé bleu → violet, ombre bleue), 'normal' (verre), 'fantome' (contour)."""

    def __init__(self, texte_, genre="normal", icone=None, parent=None, petit=False):
        super().__init__(parent)
        self.setText(texte_)
        self.genre = genre          # principal | normal | fantome | danger
        self.icone = icone
        self.petit = petit
        self._survol = 0.0
        self._appui = 0.0
        from .anim import Ondes, Ressort
        self._ondes = Ondes(self)
        self._r_appui = Ressort(self, 0.0, 500, 18, quand=self._ma)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.police(12.5 if petit else 14, QFont.Weight.DemiBold))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        from PySide6.QtGui import QFontMetricsF
        marge = 28 if self.petit else 40
        w = QFontMetricsF(self.font()).horizontalAdvance(self.text()) + marge + ((20 if self.petit else 24) if self.icone else 0)
        return QSize(math.ceil(w), 38 if self.petit else 46)

    def minimumSizeHint(self):
        return self.sizeHint()

    # 03/12/2026 : UN seul ressort pour le survol (deux animations entrée / sortie lancées sans s'arrêter
    # pouvaient finir dans le désordre : élément resté allumé, retour de Louis).
    def _ressort_survol(self):
        if getattr(self, '_r_survol', None) is None:
            from .anim import Ressort
            self._r_survol = Ressort(self, self._survol, 300, 26, quand=self._ms)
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

    def mousePressEvent(self, e):
        if self.isEnabled():
            self._ondes.lancer(e.position())
            self._r_appui.vers(1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._r_appui.vers(0.0, vitesse=-9.0)          # relâché : rebond de ressort
        super().mouseReleaseEvent(e)

    def _ms(self, v):
        self._survol = float(v)
        self.update()

    def _ma(self, v):
        self._appui = float(v)
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 4, -3, -6)
        ech = 1 - .06 * self._appui
        p.translate(r.center())
        p.scale(ech, ech)
        p.translate(-r.center() + QPointF(0, -2 * self._survol))
        rayon = r.height() / 2
        genre = self.genre
        if not self.isEnabled():
            p.setOpacity(.45)
            if genre in ("principal", "danger"):
                genre = "normal"   # B6 : désactivé = bouton neutre (en clair, le blanc sur dégradé restait trop vif)
        if genre in ("principal", "danger"):
            base = t["bleu_vif"] if genre == "principal" else t["rouge"]
            for i in range(5):
                k = (i + 1) / 5
                rr = r.adjusted(-4 * k, 3 + 2 * k, 4 * k, 5 + 6 * k)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha(base, (.10 + .06 * self._survol) * (1 - k)))
                p.drawRoundedRect(rr, rr.height() / 2, rr.height() / 2)
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            if genre == "principal":
                g.setColorAt(0, t["degrade"])           # J8 lot 3 : selon la palette
                g.setColorAt(.5, t["bleu_vif"])
                g.setColorAt(1, t["violet"])
            else:
                g.setColorAt(0, QColor("#ff7a8f"))
                g.setColorAt(.55, QColor("#e5485f"))
                g.setColorAt(1, QColor("#c2337f"))
            p.setBrush(QBrush(g))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, rayon, rayon)
            p.setPen(QPen(QColor(255, 255, 255, 128), 1))
            p.drawLine(QPointF(r.left() + rayon, r.top() + .8), QPointF(r.right() - rayon, r.top() + .8))
            couleur = QColor("#ffffff")
        elif genre == "fantome":
            p.setBrush(alpha(t["survol"], t["survol"].alphaF() * self._survol))
            p.setPen(QPen(t["puce_bord"], 1))
            p.drawRoundedRect(r, rayon, rayon)
            couleur = melange(t["discret"], t["texte"], self._survol)
        else:
            p.setBrush(alpha(t["puce"], t["puce"].alphaF() * (1.2 + .8 * self._survol)))
            p.setPen(QPen(t["puce_bord"], 1))
            p.drawRoundedRect(r, rayon, rayon)
            couleur = t["texte"] if self.isEnabled() else t["tres_discret"]   # B6 : texte nettement éteint
        p.setFont(self.font())
        from PySide6.QtGui import QFontMetricsF
        lt = QFontMetricsF(self.font()).horizontalAdvance(self.text())
        pas_ic = 20 if self.petit else 24
        ti = 14 if self.petit else 16
        x = r.center().x() - (lt + (pas_ic if self.icone else 0)) / 2
        if self.icone:
            icones.dessiner(p, self.icone, QRectF(x, r.center().y() - ti / 2, ti, ti), couleur, 2.1)
            x += pas_ic
        p.setPen(couleur)
        p.drawText(QRectF(x, r.top(), lt + 2, r.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        forme = QPainterPath()
        forme.addRoundedRect(r, rayon, rayon)
        self._ondes.dessiner(p, forme, QColor("#ffffff") if genre in ("principal", "danger") else t["bleu"], .30)
        p.end()


class BoutonRond(QAbstractButton):
    """Bouton rond avec icône (.rond d'Ensemble) : grossit un peu au survol."""

    def __init__(self, icone, taille=38, infobulle="", parent=None):
        super().__init__(parent)
        self.icone = icone
        self.setFixedSize(taille, taille)
        self._survol = 0.0
        self._appui = 0.0
        from .anim import Ondes, Ressort
        self._ondes = Ondes(self)
        self._r_appui = Ressort(self, 0.0, 500, 16, quand=self._ma)
        self.setToolTip(infobulle)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _ma(self, v):
        self._appui = v
        self.update()

    def mousePressEvent(self, e):
        if self.isEnabled():
            self._ondes.lancer(e.position())
            self._r_appui.vers(1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._r_appui.vers(0.0, vitesse=-9.0)
        super().mouseReleaseEvent(e)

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

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self.width() / 2 - 1
        p.setPen(QPen(t["puce_bord"], 1))
        p.setBrush(alpha(t["survol"], t["survol"].alphaF() * (0.8 + 1.2 * self._survol)))
        rr = r * (1 + .06 * self._survol - .10 * self._appui)
        p.drawEllipse(c, rr, rr)
        rond = QPainterPath()
        rond.addEllipse(c, rr, rr)
        self._ondes.dessiner(p, rond, t["bleu"], .35)
        coul = melange(t["discret"], t["texte"], self._survol)
        icones.dessiner(p, self.icone, QRectF(c.x() - 9, c.y() - 9, 18, 18), coul)
        p.end()


# ---------------------------------------------------------------------------------------------- grille souple
class GrilleSouple(QWidget):
    """Grille qui choisit son nombre de colonnes selon la largeur (largeur mini d'une colonne)."""

    def __init__(self, largeur_min=300, espace=6, max_colonnes=4, parent=None, permises=None):
        super().__init__(parent)
        self.permises = permises      # ex. (4, 2, 1) : jamais 3 tuiles + 1 orpheline
        self.largeur_min = largeur_min
        self.max_colonnes = max_colonnes
        self.grille = QGridLayout(self)
        self.grille.setContentsMargins(0, 0, 0, 0)
        self.grille.setSpacing(espace)
        self.elements = []
        self._colonnes = 0

    def vider(self):
        for w in self.elements:
            self.grille.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self.elements = []
        self._colonnes = 0

    def ajouter(self, w):
        self.elements.append(w)
        self._placer(force=True)

    def retirer(self, w):
        if w in self.elements:
            self.elements.remove(w)
            self.grille.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
            self._placer(force=True)

    def _placer(self, force=False):
        n = max(1, min(self.max_colonnes, (self.width() + self.grille.spacing()) // (self.largeur_min + self.grille.spacing())))
        n = min(n, max(1, len(self.elements)))
        # jamais plus de colonnes que la largeur mini des cartes ne le permet (pas de débordement à droite)
        mini = max([w.minimumSizeHint().width() for w in self.elements] + [1])
        n = max(1, min(n, (self.width() + self.grille.spacing()) // (mini + self.grille.spacing())))
        if self.permises:
            n = max([k for k in self.permises if k <= n] or [1])
        if n == self._colonnes and not force:
            return
        self._colonnes = n
        for w in self.elements:
            self.grille.removeWidget(w)
        for i in range(self.grille.columnCount()):
            self.grille.setColumnStretch(i, 0)
        for i, w in enumerate(self.elements):
            self.grille.addWidget(w, i // n, i % n)
        for i in range(n):
            self.grille.setColumnStretch(i, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer()


# ---------------------------------------------------------------------------------------------- apparition
def apparaitre(widgets, delai=0, pas=55, duree=650):
    """Fondu en cascade (data-apparition d'Ensemble). L'effet est retiré à la fin (rendu normal ensuite).
    Délai, pas et durée donnés au rythme d'origine, ramenés au rythme commun (anim.VITESSE, lot J)."""
    from .anim import duree_ms
    delai = duree_ms(delai) if delai else 0
    pas = duree_ms(pas) if pas else 0
    duree = duree_ms(duree)
    for i, w in enumerate(widgets):
        eff = QGraphicsOpacityEffect(w)
        eff.setOpacity(0.0)
        w.setGraphicsEffect(eff)
        a = QPropertyAnimation(eff, b"opacity", w)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setDuration(duree)
        a.setEasingCurve(DOUX)
        seq = QSequentialAnimationGroup(w)
        seq.addPause(delai + i * pas)
        seq.addAnimation(a)

        def fin(w=w):
            try:
                w.setGraphicsEffect(None)
            except RuntimeError:
                pass
        seq.finished.connect(fin)
        seq.start(QSequentialAnimationGroup.DeletionPolicy.DeleteWhenStopped)


# ---------------------------------------------------------------------------------------------- textes longs
class LabelElide(QLabel):
    """Texte sur une ligne, coupé proprement par « … » si la place manque (adresses, IP, routes publiées)."""

    def __init__(self, t="", parent=None):
        super().__init__(parent)
        self._plein = t
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        super().setText(t)

    def setText(self, t):
        self._plein = t
        self.setToolTip(t)
        self._couper()

    def text(self):
        return self._plein

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def sizeHint(self):
        from PySide6.QtGui import QFontMetrics
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self._plein) + 2, super().sizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._couper()

    def _couper(self):
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self.font())
        super().setText(fm.elidedText(self._plein, Qt.TextElideMode.ElideRight, max(10, self.width())))


# ---------------------------------------------------------------------------------------------- disposition en flot
from PySide6.QtWidgets import QLayout  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402


class Flot(QLayout):
    """Disposition qui passe à la ligne (puces de services)."""

    def __init__(self, parent=None, espace=6):
        super().__init__(parent)
        self._items = []
        self._espace = espace
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._placer(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._placer(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        t = QSize()
        for it in self._items:
            t = t.expandedTo(it.minimumSize())
        return t

    def _placer(self, r, essai):
        x, y, haut = r.x(), r.y(), 0
        for it in self._items:
            h = it.sizeHint()
            if x + h.width() > r.right() + 1 and haut > 0:
                x = r.x()
                y += haut + self._espace
                haut = 0
            if not essai:
                it.setGeometry(QRect(x, y, h.width(), h.height()))
            x += h.width() + self._espace
            haut = max(haut, h.height())
        return y + haut - r.y()


# ---------------------------------------------------------------------------------------------- segments
class Segments(QWidget):
    """Choix exclusif en pilule (6 h · 12 h · 24 h…) : la pastille glisse sous l'option choisie (courbe rebond)."""
    choisi = Signal(int)

    def __init__(self, options, choix=0, largeur=58, hauteur=38, parent=None):
        super().__init__(parent)
        self.options = list(options)
        self.choix = choix
        self.lc = largeur
        self.setFixedSize(largeur * len(self.options) + 8, hauteur)
        self._x = self._cible(choix)
        self._anim = None
        self._survol = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.police(13, QFont.Weight.DemiBold))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)   # testeur 04/12 n° 8 : atteint par Tab, ← / → pour choisir
        self.anneau_focus = True                           # anim.AnneauFocus le suit comme un bouton

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.choisir(self.choix + (1 if e.key() == Qt.Key.Key_Right else -1))
            return
        super().keyPressEvent(e)

    def _cible(self, i):
        return 4 + i * self.lc

    def choisir(self, i, emettre=True, animer=True):
        i = max(0, min(len(self.options) - 1, i))
        if i == self.choix:
            return
        self.choix = i
        stopper(self._anim)
        if animer and self.isVisible():
            depart = self._x
            self._anim = anim_valeur(self, 0.0, 1.0, 420, REBOND,
                                     lambda k: self._glisse(depart + (self._cible(i) - depart) * float(k)))
        else:
            self._glisse(self._cible(i))
        if emettre:
            self.choisi.emit(i)

    def _glisse(self, x):
        self._x = x
        self.update()

    def mouseMoveEvent(self, e):
        i = int((e.position().x() - 4) // self.lc)
        if i != self._survol:
            self._survol = i
            self.update()

    def leaveEvent(self, e):
        self._survol = -1
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.choisir(int((e.position().x() - 4) // self.lc))

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(QPen(t["puce_bord"], 1))
        p.setBrush(t["puce"])
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        pil = QRectF(self._x, 4, self.lc, self.height() - 8)
        for i in range(4):
            k = (i + 1) / 4
            rr = pil.adjusted(-2 * k, 2 + k, 2 * k, 3 + 4 * k)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(t["bleu_vif"], .12 * (1 - k)))
            p.drawRoundedRect(rr, rr.height() / 2, rr.height() / 2)
        g = QLinearGradient(pil.topLeft(), pil.bottomRight())
        g.setColorAt(0, t["degrade"])                   # J8 lot 3 : selon la palette
        g.setColorAt(.5, t["bleu_vif"])
        g.setColorAt(1, t["violet"])
        p.setBrush(QBrush(g))
        p.drawRoundedRect(pil, pil.height() / 2, pil.height() / 2)
        p.setFont(self.font())
        for i, nom in enumerate(self.options):
            zone = QRectF(self._cible(i), 0, self.lc, self.height())
            dedans = zone.center().x() > pil.left() and zone.center().x() < pil.right()
            if dedans:
                p.setPen(QColor("#ffffff"))
            else:
                p.setPen(t["texte"] if i == self._survol else t["discret"])
            p.drawText(zone, Qt.AlignmentFlag.AlignCenter, nom)
        p.end()


# ---------------------------------------------------------------------------------------------- interrupteur
class Interrupteur(QAbstractButton):
    """Petit interrupteur pilule + libellé (auto-défilement…), bille qui glisse avec rebond."""

    def __init__(self, libelle, coche=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(coche)
        self.setText(libelle)
        self._k = 1.0 if coche else 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.police(13, QFont.Weight.DemiBold))
        self.toggled.connect(self._bascule)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        from PySide6.QtGui import QFontMetricsF
        return QSize(math.ceil(QFontMetricsF(self.font()).horizontalAdvance(self.text())) + 54, 34)

    def _bascule(self, v):
        anim_valeur(self, self._k, 1.0 if v else 0.0, 380, REBOND, self._m)

    def _m(self, v):
        self._k = float(v)
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        piste = QRectF(1, (self.height() - 20) / 2, 36, 20)
        p.setPen(QPen(t["puce_bord"], 1))
        p.setBrush(melange(t["piste"], t["bleu_vif"], max(0.0, min(1.0, self._k))))
        p.drawRoundedRect(piste, 10, 10)
        x = piste.left() + 10 + 16 * self._k
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(x, piste.center().y()), 7.5, 7.5)
        p.setPen(t["texte"] if self.isChecked() else t["discret"])
        p.setFont(self.font())
        p.drawText(QRectF(46, 0, self.width() - 46, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()
