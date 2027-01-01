"""Thèmes de Monitoring 3.0 : PÂLE (maquette 11a, verre léger) et VIF (néo-terminal, barre C).

Un seul fichier pour tous les jetons : couleurs, polices, tailles, rayons, espacements (normal / compact).
Les valeurs viennent des maquettes HTML de ~/essais/monitoring_styles/ (pale.html, terminal_C.html, barre_c.py) :
1 px CSS = 1 px Qt (polices en setPixelSize).

Interface :
    appliquer(app, "pale" | "vif")   charge les polices (une fois), règle palette + feuille de style, prévient les widgets
    courant()                        dict des jetons du thème actif (+ "nom")
    c("accent")                      QColor d'un jeton
    police("texte" | "chiffres" | "mono", px, graisse)
    m("gros")                        mesure qui tient compte du mode compact (fenêtre < 820 px de haut)
    definir_compact(bool)            posé par le cadre selon la hauteur de la fenêtre
    notifieur.change                 Signal(str) émis après chaque changement de thème ou de mode compact
    marges_page()                    (gauche, haut, droite, bas) des pages du cadre (cartes.Grille les pose)
    nombre(v, dec)                   nombre à la française (« — » si ce n'est pas un nombre)
Une seule apparence : les composants de cartes.py se colorent eux-mêmes par jetons ; la feuille de style ne règle
que les widgets Qt standard (boutons, champs, bulles d'aide, barres de défilement). PAS de font-weight en QSS : Qt
ajouterait un faux gras aux polices variables ; la graisse passe par police().
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

DOSSIER_POLICES = Path(__file__).resolve().parent / "polices"
# marge intérieure (gauche = droite) des boutons dans la feuille de style ; cartes.bords_bouton en déduit la place
# du texte. « serre_vif » : choix d'un sous-menu (SousOnglets) en vif, où les crochets « [ ] » font déjà la marge.
MARGE_BOUTON = {"": 14, "danger": 12, "serre_vif": 7}
HAUTEUR_COMPACT = 820           # sous cette hauteur de fenêtre : mode compact (âme commune, point 3)

# ------------------------------------------------------------------------------------------------ couleurs
# Noms communs aux deux thèmes : un composant ne demande jamais « bleu », il demande « accent ».
COULEURS = {
    "pale": {
        "fond": "#f4f6fb", "fond_c1": "#e4ebff", "fond_c2": "#fce8f1", "fond_c3": "#e2f6ed",
        "barre_fond": "transparent", "barre_bord": "transparent",
        "surface": "#ffffff", "surface2": "#eef1f8",
        "bord": "rgba(120,130,170,.16)", "carte_bord": "rgba(120,130,170,.13)",
        "carte_fond": "rgba(255,255,255,.62)", "verre_fort": "rgba(255,255,255,.80)",
        "ombre": "rgba(40,55,100,.05)", "seg": "rgba(120,130,170,.08)",
        "texte": "#1e2537", "doux": "#636b88", "discret": "#636b88",
        "accent": "#7f9ff2", "accent2": "#f0a0c0", "accent3": "#c6d5fb", "primaire": "#4563d0",
        "accent_txt": "#4563d0", "eteint_txt": "#767d91", "primaire_survol": "#3a56be",    # D5 (J6) : texte lisible
        "ok": "#6fcaa3", "ok_txt": "#277a55", "attention": "#f0b56d", "att_txt": "#93600f",
        "danger": "#e07080", "danger_txt": "#b4505c", "eteint": "#b8bfce", "sur_accent": "#ffffff",
        "fort": "#1e2537", "titre_carte": "#636b88",
        "bulle_fond": "rgba(255,255,255,.96)", "bulle_bord": "rgba(120,130,170,.16)",
        "grille": "rgba(120,130,170,.16)", "badge_fond": "#ffffff",
        "onglet_actif_fond": "#ffffff", "onglet_texte_actif": "#1e2537",
    },
    "vif": {
        "fond": "#0b0d12", "fond_c1": "#0b0d12", "fond_c2": "#0b0d12", "fond_c3": "#0b0d12",
        "barre_fond": "#0f1218", "barre_bord": "#2a303c",
        "surface": "#0f1218", "surface2": "#1c212b",
        "bord": "#2a303c", "carte_bord": "#2a303c",
        "carte_fond": "#0f1218", "verre_fort": "#0f1218",
        "ombre": "transparent", "seg": "#0b0d12",
        "texte": "#e8ecf3", "doux": "#9aa2b2", "discret": "#8a93a5",
        "accent": "#3aa7ff", "accent2": "#ff4fa3", "accent3": "#1d5d99", "primaire": "#3aa7ff",
        "accent_txt": "#3aa7ff", "eteint_txt": "#6b7385", "primaire_survol": "#3aa7ff",
        "ok": "#2be38a", "ok_txt": "#2be38a", "attention": "#ffa53a", "att_txt": "#ffa53a",
        "danger": "#ff5f5f", "danger_txt": "#ff5f5f", "eteint": "#6b7385", "sur_accent": "#0b0d12",
        "fort": "#ffa53a", "titre_carte": "#3aa7ff",
        "bulle_fond": "rgba(11,13,18,.96)", "bulle_bord": "#3aa7ff",
        "grille": "#2a303c", "badge_fond": "#0b0d12",
        "onglet_actif_fond": "transparent", "onglet_texte_actif": "#3aa7ff",
    },
}

# ------------------------------------------------------------------------------------------------ polices
POLICES = {
    # rôle -> famille. « chiffres » = grands chiffres des cartes ; « mono » = axes, tableaux de nombres.
    "pale": {"texte": "Plus Jakarta Sans", "chiffres": "Plus Jakarta Sans", "mono": "Plus Jakarta Sans"},
    "vif": {"texte": "JetBrains Mono", "chiffres": "JetBrains Mono", "mono": "JetBrains Mono"},
}
REPLI = {"Plus Jakarta Sans": ["Segoe UI Variable Text", "Segoe UI", "Inter", "DejaVu Sans"],
         "JetBrains Mono": ["Cascadia Mono", "Consolas", "DejaVu Sans Mono"]}
FICHIERS_POLICES = ["PlusJakartaSans.ttf", "JetBrainsMono.ttf"]

# ------------------------------------------------------------------------------------------------ mesures
# (normal, compact). Tout ce qui a une taille est ici : les composants n'écrivent aucun nombre « en dur ».
MESURES = {
    "pale": {
        "barre_h": (64, 54), "barre_haut": (0, 8), "barre_marge": (28, 28),
        "capsule_pad": (4, 4), "capsule_rayon": (999, 999), "onglet_h": (34, 34), "onglet_pad": (16, 16),
        "onglet_gap": (7, 7), "onglet_icone": (16, 16), "onglet_px": (13.5, 13.5), "onglet_graisse": (600, 600),
        "onglet_graisse_actif": (600, 600), "onglet_rayon": (999, 999), "capsule_ecart": (2, 2),
        "trait_l": (16, 16), "trait_h": (2, 2), "trait_bas": (3, 3),
        "marque_px": (16, 16), "logo": (22, 22), "etat_px": (13, 13),
        "page_haut": (6, 4), "page_bas": (24, 8), "page_cote": (28, 28), "page_gap": (16, 10),
        "h1_px": (26, 22), "h1_graisse": (700, 700), "sous_px": (13, 13),
        "grille_gap": (14, 10), "carte_rayon": (20, 20), "carte_pad_h": (16, 10), "carte_pad_c": (18, 16),
        "carte_gap": (10, 7), "titre_px": (14, 14), "titre_graisse": (600, 600), "tag_px": (12, 12),
        "gros_px": (40, 34), "gros_graisse": (700, 700), "unite_ratio": (.45, .45), "detail_px": (13, 13),
        "detail_haut": (6, 3), "texte_px": (14, 14), "axe_px": (11.5, 11.5), "bulle_px": (13, 13),
        "bouton_h": (32, 32), "bouton_rayon": (10, 10), "bouton_px": (13, 13), "ligne_h": (42, 38),
        "graph_min": (68, 60), "graph_hist_min": (128, 110), "pastille": (8, 8),
    },
    "vif": {
        "barre_h": (64, 54), "barre_haut": (0, 0), "barre_marge": (28, 28),
        "capsule_pad": (4, 4), "capsule_rayon": (12, 12), "onglet_h": (32, 32), "onglet_pad": (12, 12),
        "onglet_gap": (8, 8), "onglet_icone": (17, 17), "onglet_px": (13.5, 13.5), "onglet_graisse": (500, 500),
        "onglet_graisse_actif": (700, 700), "onglet_rayon": (8, 8), "capsule_ecart": (2, 2),
        "trait_l": (16, 16), "trait_h": (2, 2), "trait_bas": (3, 3),
        "marque_px": (16, 16), "logo": (22, 22), "etat_px": (13, 13),
        "page_haut": (14, 10), "page_bas": (24, 14), "page_cote": (28, 28), "page_gap": (16, 10),
        "h1_px": (20, 20), "h1_graisse": (700, 700), "sous_px": (13, 13),
        "grille_gap": (16, 12), "carte_rayon": (0, 0), "carte_pad_h": (0, 0), "carte_pad_c": (16, 16),
        "carte_gap": (10, 7), "titre_px": (13, 13), "titre_graisse": (700, 700), "tag_px": (12, 12),
        "gros_px": (40, 34), "gros_graisse": (700, 700), "unite_ratio": (.45, .45), "detail_px": (13, 13),
        "detail_haut": (6, 3), "texte_px": (13.5, 13.5), "axe_px": (11.5, 11.5), "bulle_px": (13, 13),
        "bouton_h": (32, 32), "bouton_rayon": (0, 0), "bouton_px": (13, 13), "ligne_h": (42, 38),
        "graph_min": (68, 60), "graph_hist_min": (128, 110), "pastille": (8, 8),
    },
}

# Animation de changement d'onglet (barre_c.py) : une seule horloge, en ms.
ANIM = {"duree": 260, "effacer": 60, "taper": 170, "clignote": 530, "contenu_debut": 30, "contenu_duree": 220,
        "oeil_debut": 40, "oeil_duree": 220, "remonte_px": 6, "opacite_depart": .45}


# ------------------------------------------------------------------------------------------------ état
class _Notifieur(QObject):
    change = Signal(str)


notifieur = _Notifieur()
_etat = {"nom": "pale", "compact": False, "polices": False, "bascule": False}
_cache_couleurs = {}  # type: Dict[tuple, QColor]


def couleur_css(txt):
    """« #rrggbb », « rgba(r,g,b,a) » ou « transparent » -> QColor."""
    txt = txt.strip()
    if txt == "transparent":
        return QColor(0, 0, 0, 0)
    if txt.startswith("rgba("):
        r, g, b, a = [x.strip() for x in txt[5:-1].split(",")]
        q = QColor(int(r), int(g), int(b))
        q.setAlphaF(float(a))
        return q
    return QColor(txt)


def charger_polices():
    """Charge les polices embarquées (une fois). Renvoie les familles chargées."""
    if _etat["polices"]:
        return
    for f in FICHIERS_POLICES:
        chemin = DOSSIER_POLICES / f
        if chemin.exists():
            QFontDatabase.addApplicationFont(str(chemin))
    _etat["polices"] = True


def nom():
    return _etat["nom"]


def est_vif():
    return _etat["nom"] == "vif"


def compact():
    return _etat["compact"]


def courant():
    d = dict(COULEURS[_etat["nom"]])
    d["nom"] = _etat["nom"]
    return d


def c(cle):
    """QColor du jeton `cle` dans le thème actif (copie : on peut la modifier)."""
    k = (_etat["nom"], cle)
    q = _cache_couleurs.get(k)
    if q is None:
        q = couleur_css(COULEURS[_etat["nom"]][cle])
        _cache_couleurs[k] = q
    return QColor(q)


def alpha(q, a):
    """Copie de la couleur avec l'opacité a (0-1), multipliée par la sienne."""
    q = QColor(q)
    q.setAlphaF(max(0.0, min(1.0, q.alphaF() * a)))
    return q


def melange(a, b, k):
    """Couleur entre a (k=0) et b (k=1) : sert au fondu des onglets (color-mix de la maquette)."""
    k = max(0.0, min(1.0, k))
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * k, a.greenF() + (b.greenF() - a.greenF()) * k,
                           a.blueF() + (b.blueF() - a.blueF()) * k, a.alphaF() + (b.alphaF() - a.alphaF()) * k)


def m(cle):
    """Mesure du thème actif, compacte si la fenêtre est basse."""
    v = MESURES[_etat["nom"]][cle]
    return v[1] if _etat["compact"] else v[0]


def police(role="texte", px=None, graisse=500, espacement=None):
    """QFont du rôle (texte | chiffres | mono), taille en px CSS, graisse 100-900 (polices variables)."""
    fam = POLICES[_etat["nom"]].get(role, POLICES[_etat["nom"]]["texte"])
    f = QFont()
    f.setFamilies([fam] + REPLI.get(fam, []))
    f.setPixelSize(max(1, int(round(px if px is not None else m("texte_px")))))
    if px is not None and abs(px - round(px)) > .01:
        # 13,5 px : Qt n'accepte que des px entiers ; le point flottant donne la même taille
        f.setPointSizeF(px * 0.75)
    # Polices variables : la graisse passe par l'axe « wght » SEULEMENT. Avec setWeight en plus, Qt croit la
    # famille sans gras (un seul style « Regular ») et ajoute un faux gras par-dessus (vérifié le 24/12/2026).
    axe = False
    if hasattr(f, "setVariableAxis") and fam in REPLI:
        try:
            f.setVariableAxis(QFont.Tag("wght"), float(graisse))
            axe = True
        except Exception:
            axe = False
    if not axe:
        f.setWeight(QFont.Weight(int(graisse)))
    f.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    if espacement is not None:
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100 + espacement)
    elif _etat["nom"] == "pale" and role == "texte":
        f.setWordSpacing((px or m("texte_px")) * .12)       # body{word-spacing:.12em} de la maquette 11a
    return f


APRES_BASCULE = []                            # fonctions appelées à la fin de appliquer() (cartes : polices)


def definir_compact(oui):
    oui = bool(oui)
    if oui != _etat["compact"]:
        _etat["compact"] = oui
        notifieur.change.emit(_etat["nom"])


def _feuille():
    t = {k: c(k) for k in COULEURS[_etat["nom"]]}

    def rgba(q):
        return f"rgba({q.red()},{q.green()},{q.blue()},{q.alpha()})"
    vif = est_vif()
    r = MESURES[_etat["nom"]]["bouton_rayon"][0]
    return f"""
QWidget {{ color: {rgba(t['texte'])}; }}
QLabel[role="doux"], QLabel[role="sous"] {{ color: {rgba(t['doux'])}; }}
QLabel[role="discret"] {{ color: {rgba(t['discret'])}; }}
QPushButton {{ background: {rgba(t['verre_fort'] if not vif else QColor(0, 0, 0, 0))};
  border: 1px solid {rgba(t['carte_bord'])}; border-radius: {r}px; color: {rgba(t['texte'])};
  padding: 0 {MARGE_BOUTON['']}px; min-height: {m('bouton_h') - 2}px; max-height: {m('bouton_h') - 2}px; }}
QPushButton:hover {{ border-color: {rgba(t['accent'])}; }}
QPushButton:pressed {{ background: {rgba(t['surface2'])}; }}
QPushButton:checked {{ border-color: {rgba(t['accent'])}; color: {rgba(t['accent_txt'])};
  background: {rgba(alpha(t['accent'], .14) if not vif else QColor(0, 0, 0, 0))}; }}
QPushButton:focus {{ outline: none; border-color: {rgba(t['accent'])}; }}
QPushButton[genre="primaire"] {{ background: {rgba(t['primaire'])}; border-color: {rgba(t['primaire'])};
  color: {rgba(t['sur_accent'])}; }}
QPushButton[genre="primaire"]:hover {{ background: {rgba(t['primaire_survol'])}; }}
QPushButton[genre="danger"] {{ color: {rgba(t['danger_txt'])}; padding: 0 {MARGE_BOUTON['danger']}px; }}
QPushButton[serre="true"] {{ padding: 0 {MARGE_BOUTON['serre_vif'] if vif else MARGE_BOUTON['']}px; }}
QPushButton[genre="danger"]:hover {{ border-color: {rgba(t['danger'])}; }}
QPushButton:disabled {{ color: {rgba(t['eteint_txt'])}; }}
QToolTip {{ background: {rgba(t['bulle_fond'])}; color: {rgba(t['texte'])}; border: 1px solid {rgba(t['bulle_bord'])};
  padding: 4px 8px; border-radius: {0 if vif else 8}px; }}
QMenu {{ background: {rgba(t['surface'])}; color: {rgba(t['texte'])}; border: 1px solid {rgba(t['bord'])};
  border-radius: {0 if vif else 8}px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px 6px 14px; border-radius: {0 if vif else 6}px; color: {rgba(t['texte'])};
  background: transparent; }}
QMenu::item:selected {{ background: {rgba(t['accent'])}; color: {rgba(t['sur_accent'])}; }}
QMenu::item:disabled {{ color: {rgba(t['eteint_txt'])}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {rgba(t['bord'])}; margin: 4px 8px; }}
QLineEdit, QPlainTextEdit, QTextEdit {{ background: {rgba(t['surface'])}; color: {rgba(t['texte'])};
  border: 1px solid {rgba(t['carte_bord'])}; border-radius: {0 if vif else 8}px; padding: 5px 8px;
  selection-background-color: {rgba(t['accent'])}; selection-color: {rgba(t['sur_accent'])}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {rgba(t['accent'])}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {rgba(alpha(t['doux'], .35))}; border-radius: {0 if vif else 3}px;
  min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {rgba(alpha(t['doux'], .6))}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {rgba(alpha(t['doux'], .35))}; border-radius: {0 if vif else 3}px;
  min-width: 30px; }}
"""


def appliquer(app, nom_theme, compact_=None):
    """Applique le thème « pale » ou « vif » à toute l'application. Sans effet visible si déjà actif."""
    if nom_theme not in COULEURS:
        raise ValueError(f"thème inconnu : {nom_theme!r} (pale | vif)")
    charger_polices()
    _etat["nom"] = nom_theme
    if compact_ is not None:
        _etat["compact"] = bool(compact_)
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, c("fond"))
    pal.setColor(QPalette.ColorRole.WindowText, c("texte"))
    pal.setColor(QPalette.ColorRole.Base, c("surface"))
    pal.setColor(QPalette.ColorRole.AlternateBase, c("surface2"))
    pal.setColor(QPalette.ColorRole.Text, c("texte"))
    pal.setColor(QPalette.ColorRole.Button, c("surface"))
    pal.setColor(QPalette.ColorRole.ButtonText, c("texte"))
    pal.setColor(QPalette.ColorRole.Highlight, c("accent"))
    pal.setColor(QPalette.ColorRole.HighlightedText, c("sur_accent"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, c("discret"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, c("surface"))
    pal.setColor(QPalette.ColorRole.ToolTipText, c("texte"))
    # C5 v5 : pendant la bascule, la feuille de style repolit TOUS les widgets (police d'appli remise aux boutons) ;
    # la garde de police des boutons (cartes.GardePolice) se tait jusqu'au signal de thème, où chaque bouton repose
    # sa police UNE fois (son _theme). Sans cela : ~800 corrections de police inutiles par changement de thème.
    _etat["bascule"] = True
    try:
        if app is not None:
            app.setPalette(pal)
            app.setFont(police("texte", m("texte_px"), 500))
            app.setStyleSheet(_feuille())
        notifieur.change.emit(nom_theme)
    finally:
        _etat["bascule"] = False
    for f in APRES_BASCULE:                   # filet : ce qu'un slot aurait repoli après le _theme d'un bouton
        f()


def basculer(app):
    appliquer(app, "vif" if _etat["nom"] == "pale" else "pale")


class _Relai(QObject):
    """Enfant du widget : la connexion au signal de thème disparaît avec lui (pas d'appel après destruction)."""

    def __init__(self, parent, slot):
        super().__init__(parent)
        self._slot = slot

    def recu(self, nom_theme):
        self._slot(nom_theme)


def coller(widget, slot):
    """Relie `slot(nom_theme)` au changement de thème tant que `widget` existe."""
    r = _Relai(widget, slot)
    notifieur.change.connect(r.recu)
    return r


def marges_page():
    """Marges d'une page du cadre (gauche, haut, droite, bas) : la pile occupe toute la fenêtre, la page se
    décale elle-même ; l'ombre des cartes tient dans ces marges (28 px de côté, 24 / 8 px en bas)."""
    return (m("page_cote"), 0, m("page_cote"), m("page_bas"))


# Alignements combinés une fois (un « | » d'énumérations Qt coûte ~50 µs en Python, à chaque peinture sinon)
AL_G = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
AL_D = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def nombre(v, dec=0):
    """Nombre à la française : virgule décimale, espace fine pour les milliers ; « — » si v n'est pas un nombre."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return "—"
    s = f"{v:,.{dec}f}".replace(",", "\u202f").replace(".", ",")
    return s


def duree_txt(s):
    """Durée lisible : « 42 s », « 12 min », « 3 h 05 », « 2 j 4 h » ; « — » si s n'est pas un nombre positif."""
    if not isinstance(s, (int, float)) or isinstance(s, bool) or s < 0:
        return "—"
    s = int(s)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d}"
    return f"{s // 86400} j {s % 86400 // 3600} h"


def pluriel(n, mot, mots=None):
    """« 1 agent », « 3 agents », « 0 agent » (accord français : pluriel à partir de 2)."""
    if not isinstance(n, (int, float)) or isinstance(n, bool):
        return f"— {mot}"
    return f"{nombre(n)} {mot if n < 2 else (mots or mot + 's')}"


def taille_police_px(f):
    # type: (QFont) -> Optional[float]
    return f.pixelSize() if f.pixelSize() > 0 else f.pointSizeF() / .75
