"""Thèmes sombre / clair au style d'Ensemble (~/Projet/cloud/ensemble/web/style.css).

Sombre = les couleurs d'Ensemble telles quelles (nuit #050816, taches bleue et violette, verre blanc 13 % → 4 %,
liseré spéculaire, texte #eef2ff, bleu #6f9bff, rose #ff7fb0, vert #5ee3a1, rayon 26 px).
Clair = même dessin sur fond lavande, verre blanc laiteux, couleurs foncées d'un cran pour garder le contraste.
"""
from PySide6.QtGui import QColor, QFont

RAYON = 26
POLICES = ["Segoe UI Variable Text", "Segoe UI Variable Display", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"]
POLICES_CHIFFRES = ["Segoe UI Variable Display", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"]
MONO = ["Cascadia Mono", "Consolas", "DejaVu Sans Mono", "monospace"]


def c(texte, alpha=None):
    q = QColor(texte)
    if alpha is not None:
        q.setAlphaF(alpha)
    return q


SOMBRE = {
    "nom": "sombre",
    "fond": c("#050816"), "tache1": c("#3d6bff", .55), "tache2": c("#8c46ff", .45), "tache3": c("#ff7fb0", .10),
    "texte": c("#eef2ff"), "discret": c("#dee6ff", .74), "tres_discret": c("#dee6ff", .68),   # testeur 04/12 n° 11
    "bleu": c("#6f9bff"), "bleu_vif": c("#3d6bff"), "violet": c("#6a3dff"), "rose": c("#ff7fb0"),
    "vert": c("#5ee3a1"), "orange": c("#ffbf69"), "vert_texte": c("#5ee3a1"), "orange_texte": c("#ffbf69"), "rouge": c("#ff6b81"), "gris": c("#9aa3c7"),
    "rouge_texte": c("#ff6b81"), "gris_texte": c("#9aa3c7"),
    "verre_haut": c("#ffffff", .13), "verre_bas": c("#ffffff", .04), "verre_reflet": c("#ffffff", .16),
    "lisere_haut": c("#ffffff", .55), "lisere_milieu": c("#ffffff", .08), "lisere_bas": c("#ffffff", .28),
    "ombre": c("#000014", .55), "piste": c("#ffffff", .10), "survol": c("#ffffff", .08),
    "puce": c("#ffffff", .08), "puce_bord": c("#ffffff", .12), "champ": c("#000014", .30),
    "texte_sur_bleu": c("#ffffff"),
    # pastilles v2 (contrat J2) : violet = un gardien agit, gris = éteint par Louis, icône Tailscale = sans réseau
    "violet_etat": c("#b388ff"), "reseau": c("#8fb0ff"),
}

CLAIR = {
    "nom": "clair",
    "fond": c("#eef1fb"), "tache1": c("#6f9bff", .38), "tache2": c("#b48cff", .32), "tache3": c("#ff7fb0", .16),
    "texte": c("#141a33"), "discret": c("#141a33", .64), "tres_discret": c("#141a33", .62),
    "bleu": c("#2f5bea"), "bleu_vif": c("#3d6bff"), "violet": c("#6a3dff"), "rose": c("#d63d78"),
    "vert": c("#13915a"), "orange": c("#b86e00"), "vert_texte": c("#0e7a4b"), "orange_texte": c("#985a00"), "rouge": c("#d1334f"), "gris": c("#6b7394"),
    # testeur 04/12 n° 11 : textes rouge / gris foncés en clair (≥ 5,6 contre le fond des 5 palettes ; 3,9 avant)
    "rouge_texte": c("#b02240"), "gris_texte": c("#575e7b"),
    "verre_haut": c("#ffffff", .78), "verre_bas": c("#ffffff", .50), "verre_reflet": c("#ffffff", .55),
    "lisere_haut": c("#ffffff", .95), "lisere_milieu": c("#ffffff", .35), "lisere_bas": c("#3d4f99", .14),
    "ombre": c("#28326e", .20), "piste": c("#141a33", .08), "survol": c("#3d6bff", .07),
    "puce": c("#141a33", .05), "puce_bord": c("#141a33", .09), "champ": c("#ffffff", .70),
    "texte_sur_bleu": c("#ffffff"),
    "violet_etat": c("#7a3fe0"), "reseau": c("#3f5fb8"),
}

# J8 (lot 3) : dégradé des boutons / onglet actif (début) et couleurs de l'orbe, propres à chaque palette
for _t in (SOMBRE, CLAIR):
    _t["degrade"] = c("#4f6dff")
    _t["orbe"] = ("#3d6bff", "#1a1f6e", "#ff7fb0")


# ---------------------------------------------------------------------------------------------- palettes (J8, lot 3)
class NomTheme(str):
    """Nom d'un thème : « lavande·sombre »… Unique par palette + mode (clé des caches de Verre, Fond, courbes), mais
    égal à "sombre" / "clair" selon son mode : le code existant (`t["nom"] == "sombre"`) garde son sens.
    Deux NomTheme ne sont égaux que s'ils ont le même texte ; le hachage suit le mode (cohérent avec l'égalité)."""

    def __new__(cls, valeur, mode):
        o = str.__new__(cls, valeur)
        o.mode = mode
        return o

    def __eq__(self, autre):
        if isinstance(autre, NomTheme):
            return str.__eq__(self, autre)
        if isinstance(autre, str) and autre in ("sombre", "clair"):
            return self.mode == autre
        return str.__eq__(self, autre)

    def __ne__(self, autre):
        r = self.__eq__(autre)
        return r if r is NotImplemented else not r

    def __hash__(self):
        return hash(self.mode)

    def __reduce__(self):
        return (NomTheme, (str(self), self.mode))


SOMBRE["nom"] = NomTheme("sombre", "sombre")
CLAIR["nom"] = NomTheme("clair", "clair")

# couleurs d'état : mêmes sens et mêmes teintes dans toutes les palettes (vert ok, orange travaux, violet gardien,
# rouge panne, gris éteint, bleu Tailscale)
_ETATS = ("vert", "orange", "vert_texte", "orange_texte", "rouge", "gris", "rouge_texte", "gris_texte", "violet_etat",
          "reseau")


def _palette(cle, mode, fond, taches, texte, bleu, bleu_vif, degrade, violet, rose, orbe):
    """Thème complet (mêmes clés que SOMBRE / CLAIR) : fond + 3 taches en nuances, accents de la palette."""
    base = SOMBRE if mode == "sombre" else CLAIR
    t = dict(base)
    (t1, a1), (t2, a2), (t3, a3) = taches
    sombre = mode == "sombre"
    t.update({
        "nom": NomTheme(f"{cle}·{mode}", mode),
        "fond": c(fond), "tache1": c(t1, a1), "tache2": c(t2, a2), "tache3": c(t3, a3),
        "texte": c(texte), "discret": c(texte, .74 if sombre else .66), "tres_discret": c(texte, .68 if sombre else .64),
        "bleu": c(bleu), "bleu_vif": c(bleu_vif), "degrade": c(degrade), "violet": c(violet), "rose": c(rose),
        "ombre": c(fond, .55) if sombre else c(texte, .18),
        "survol": c("#ffffff", .08) if sombre else c(bleu_vif, .08),
        "lisere_bas": base["lisere_bas"] if sombre else c(texte, .13),
        "piste": base["piste"] if sombre else c(texte, .08), "puce": base["puce"] if sombre else c(texte, .05),
        "puce_bord": base["puce_bord"] if sombre else c(texte, .10),
        "champ": c(fond, .35) if sombre else base["champ"],
        "orbe": orbe,
    })
    for k in _ETATS:
        t[k] = QColor(base[k])
    return t


# (clé, nom affiché, réglages sombre, réglages clair) ; teintes pâles et modernes, nuances du fond comme « Nuit »
_DEFS = (
    ("brume", "Brume bleue",
     dict(fond="#0a111d", taches=(("#7fa8d9", .44), ("#8fc9d8", .30), ("#c9d8f2", .10)), texte="#eef4fb",
          bleu="#97bde9", bleu_vif="#3c68a0", degrade="#4c7cb8", violet="#4a58a0", rose="#a5dbe6",
          orbe=("#6f9fd8", "#1c3358", "#a5dbe6")),
     dict(fond="#edf3f9", taches=(("#9cc0e6", .42), ("#a8dbe3", .36), ("#d3e0f5", .34)), texte="#12203a",
          bleu="#2b5a90", bleu_vif="#3c68a0", degrade="#4c7cb8", violet="#4a58a0", rose="#2c7f94",
          orbe=("#6f9fd8", "#1c3358", "#a5dbe6"))),
    ("lavande", "Lavande",
     dict(fond="#0f0b1b", taches=(("#a994e0", .42), ("#cfa6da", .28), ("#f0b6cf", .10)), texte="#f3f0fc",
          bleu="#bcaaf2", bleu_vif="#6b4fc2", degrade="#7d64d4", violet="#94479f", rose="#f2acc9",
          orbe=("#9b85e6", "#2d2160", "#f2acc9")),
     dict(fond="#f3f0fa", taches=(("#c4b2ef", .44), ("#e4c0ea", .36), ("#f6c6da", .28)), texte="#1d1638",
          bleu="#5a3fb2", bleu_vif="#6b4fc2", degrade="#7d64d4", violet="#94479f", rose="#ab4680",
          orbe=("#9b85e6", "#2d2160", "#f2acc9"))),
    ("sauge", "Sauge",
     dict(fond="#0b1310", taches=(("#8fbfa4", .38), ("#7fb3a8", .28), ("#e6c3c9", .09)), texte="#eef5f0",
          bleu="#93cbb9", bleu_vif="#36725f", degrade="#3f8474", violet="#3b6680", rose="#e8adb9",
          orbe=("#7fbca4", "#1b3d33", "#e8adb9")),
     dict(fond="#eef4ef", taches=(("#b5d6c2", .48), ("#a9d0cb", .36), ("#ecd0d4", .32)), texte="#13261f",
          bleu="#2c6655", bleu_vif="#36725f", degrade="#3f8474", violet="#3b6680", rose="#a24f66",
          orbe=("#7fbca4", "#1b3d33", "#e8adb9"))),
    ("abricot", "Abricot",
     dict(fond="#160e0b", taches=(("#f0a984", .34), ("#f2c09a", .22), ("#f5a3b0", .10)), texte="#fbf2ee",
          bleu="#f5b496", bleu_vif="#a8563a", degrade="#b96446", violet="#9c4366", rose="#f4a9b8",
          orbe=("#f0a07c", "#5a2416", "#f4a9b8")),
     dict(fond="#fbf2ec", taches=(("#f6c3a8", .50), ("#f8d6bb", .42), ("#f5bcc6", .28)), texte="#2b1712",
          bleu="#994a2c", bleu_vif="#a8563a", degrade="#b96446", violet="#9c4366", rose="#aa4466",
          orbe=("#f0a07c", "#5a2416", "#f4a9b8"))),
    ("sable", "Sable",
     dict(fond="#13110c", taches=(("#d8c49a", .30), ("#c9ab84", .22), ("#a9c4c0", .08)), texte="#f7f3ea",
          bleu="#dcc7a6", bleu_vif="#766048", degrade="#8a6e50", violet="#5d6a6a", rose="#e2bca4",
          orbe=("#cdb38a", "#4a3b26", "#e2bca4")),
     dict(fond="#f6f1e7", taches=(("#e6d5b0", .52), ("#dcc4a2", .40), ("#c9dcd6", .34)), texte="#2a2216",
          bleu="#6a5640", bleu_vif="#766048", degrade="#8a6e50", violet="#5d6a6a", rose="#9c5d48",
          orbe=("#cdb38a", "#4a3b26", "#e2bca4"))),
    ("ardoise", "Ardoise",
     dict(fond="#0d1015", taches=(("#8a9cb2", .34), ("#7d97a6", .24), ("#c3b6cc", .08)), texte="#eef1f5",
          bleu="#adc0d6", bleu_vif="#4b6580", degrade="#5f7c9a", violet="#59597f", rose="#cdb7cf",
          orbe=("#8a9fb8", "#232d3c", "#cdb7cf")),
     dict(fond="#eff1f4", taches=(("#c0cad7", .56), ("#b4c5cd", .44), ("#d9d2e0", .36)), texte="#161c26",
          bleu="#3d546d", bleu_vif="#4b6580", degrade="#5f7c9a", violet="#59597f", rose="#87577f",
          orbe=("#8a9fb8", "#232d3c", "#cdb7cf"))),
)

PALETTE_DEFAUT = "nuit"
PALETTES = {"nuit": ("Nuit Ensemble", SOMBRE, CLAIR)}
# 04/12/2026 : Louis garde 1-2-3-4-7 (Nuit, Brume bleue, Lavande, Sauge, Ardoise) ; Abricot et Sable restent définis
# dans _DEFS mais ne sont plus proposés (une config qui les contient revient à Nuit).
RETENUES = ("brume", "lavande", "sauge", "ardoise")
for _cle, _nom, _s, _c in _DEFS:
    if _cle in RETENUES:
        PALETTES[_cle] = (_nom, _palette(_cle, "sombre", **_s), _palette(_cle, "clair", **_c))
ORDRE_PALETTES = list(PALETTES)

_courant = SOMBRE
_palette_courante = PALETTE_DEFAUT


def courant():
    return _courant


def palette_courante():
    return _palette_courante


def nom_palette(cle):
    return PALETTES.get(cle, PALETTES[PALETTE_DEFAUT])[0]


def theme_de(palette_cle, mode):
    """Dictionnaire de couleurs d'une palette dans un mode (sans le rendre courant) : vignettes, captures."""
    _, s, cl = PALETTES.get(palette_cle, PALETTES[PALETTE_DEFAUT])
    return cl if mode == "clair" else s


def choisir(nom, palette=None):
    """Mode "sombre" / "clair" (bouton soleil / lune) dans la palette `palette` (None : garder la palette courante)."""
    global _courant, _palette_courante
    if palette is not None:
        _palette_courante = palette if palette in PALETTES else PALETTE_DEFAUT
    _courant = theme_de(_palette_courante, "clair" if nom == "clair" else "sombre")
    return _courant


def ton(nom):
    """Couleur d'un état. Pastilles des sites (mots de Louis, J2) : ok vert, travaux orange (Claude), gardien violet,
    panne rouge, eteint gris (éteint par Louis), reseau = icône Tailscale (appareil sans réseau)."""
    t = _courant
    return {
        "ok": t["vert"], "panne": t["rouge"], "vide": t["rouge"], "travaux": t["orange"], "attention": t["orange"],
        "https": t["reseau"], "reseau": t["reseau"], "gardien": t["violet_etat"], "eteint": t["gris"],
        "transition": t["bleu"], "arret": t["gris"], "inconnu": t["gris"], "info": t["bleu"],
    }.get(nom, t["gris"])


def police(px=14, poids=QFont.Weight.Normal, chiffres=False, espacement=None):
    f = QFont()
    f.setFamilies(POLICES_CHIFFRES if chiffres else POLICES)
    f.setPixelSize(px)
    f.setWeight(poids)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if espacement is not None:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, espacement)
    if chiffres:
        try:  # chiffres de même largeur (les valeurs ne « dansent » pas au rafraîchissement)
            f.setFeature(QFont.Tag("tnum"), 1)
        except (AttributeError, TypeError):
            pass
    return f


def police_mono(px=12.5):
    f = QFont()
    f.setFamilies(MONO)
    f.setPixelSize(round(px))
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


def rgba(q):
    return f"rgba({q.red()},{q.green()},{q.blue()},{q.alphaF():.3f})"


# textes : vert / orange plus foncés en clair (contraste ≥ 4,5, testeur 03/12/2026) ; pastilles et barres inchangées
COULEUR_TON = {"ok": "vert_texte", "panne": "rouge_texte", "vide": "rouge_texte", "travaux": "orange_texte",
               "attention": "orange_texte", "arret": "gris_texte", "inconnu": "gris_texte", "eteint": "gris_texte", "gardien": "violet_etat", "reseau": "reseau",
               "info": "bleu"}
COULEUR_ROLE = {"discret": "discret", "tres_discret": "tres_discret", "etiquette": "bleu"}


def couleur_label(lab):
    """Couleur d'une étiquette d'après ses propriétés « ton » (prioritaire) et « role »."""
    t = _courant
    ton, role = lab.property("ton"), lab.property("role")
    if ton in COULEUR_TON:
        return t[COULEUR_TON[ton]]
    if role in COULEUR_ROLE:
        return t[COULEUR_ROLE[role]]
    return t["texte"]


def colorer(lab):
    """03/12/2026 (testeur : changer de thème gelait 0,8-1 s, setStyleSheet repolissait ~1000 widgets) : la couleur
    des étiquettes est posée dans leur palette, plus par la feuille de style ; changer de thème = recolorer."""
    from PySide6.QtGui import QPalette
    pal = lab.palette()
    c = couleur_label(lab)
    if pal.color(QPalette.ColorRole.WindowText) != c:
        pal.setColor(QPalette.ColorRole.WindowText, c)
        lab.setPalette(pal)


def palette():
    """Palette de l'appli : les couleurs que la feuille de style FIXE lit par palette(...)."""
    from PySide6.QtGui import QPalette
    t = _courant
    p = QPalette()
    R = QPalette.ColorRole
    for role, cle in ((R.WindowText, "texte"), (R.Text, "texte"), (R.ButtonText, "texte"), (R.Window, "fond"),
                      (R.Base, "champ"), (R.AlternateBase, "survol"), (R.Button, "puce"), (R.Mid, "piste"),
                      (R.Midlight, "puce_bord"), (R.Dark, "discret"), (R.Highlight, "bleu_vif"),
                      (R.HighlightedText, "texte_sur_bleu"), (R.Link, "bleu"), (R.ToolTipBase, "fond"),
                      (R.ToolTipText, "texte"), (R.PlaceholderText, "discret")):
        p.setColor(role, t[cle])
    return p


def feuille_de_style():
    """QSS global FIXE (03/12/2026) : ne dépend plus du thème (couleurs lues dans la palette) ; la changer
    repolissait tous les widgets. Les couleurs des étiquettes sont posées par colorer()."""
    return """
    QLabel { background: transparent; }
    QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
    QScrollBar:vertical { background: transparent; width: 10px; margin: 6px 2px 6px 0; }
    QScrollBar::handle:vertical { background: palette(mid); border-radius: 4px; min-height: 40px; }
    QScrollBar::handle:vertical:hover { background: palette(dark); }
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }
    QLineEdit {
        background: palette(base); border: 1px solid palette(midlight); border-radius: 14px;
        padding: 10px 14px; selection-background-color: palette(highlight); color: palette(text);
    }
    QLineEdit:focus { border: 1.5px solid palette(link); }
    QPlainTextEdit { background: transparent; border: 0; color: palette(text);
        selection-background-color: palette(highlight); }
    QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 6px 2px 6px; }
    QScrollBar::handle:horizontal { background: palette(mid); border-radius: 4px; min-width: 40px; }
    QListWidget { background: transparent; border: 0; outline: 0; }
    QListWidget::item { border-radius: 12px; padding: 4px 8px; margin: 1px 0; color: palette(text); }
    QListWidget::item:hover { background: palette(alternate-base); }
    QListWidget::item:selected { background: palette(button); border: 1px solid palette(link); color: palette(text); }
    QMenu { background: palette(window); border: 1px solid palette(midlight); border-radius: 10px; padding: 6px; }
    QMenu::item { padding: 6px 18px; border-radius: 6px; }
    QMenu::item:selected { background: palette(alternate-base); }
    QToolTip { background: palette(tooltip-base); color: palette(tooltip-text); border: 1px solid palette(midlight);
        border-radius: 8px; padding: 6px 9px; }
    """


def appliquer(app, fenetres=()):
    """Thème courant sur l'appli : palette + recoloration des étiquettes + repolissage des seuls widgets dont la feuille
    de style lit la palette (barres de défilement, champs, listes, menus)."""
    from PySide6.QtWidgets import QLabel, QLineEdit, QListWidget, QMenu, QPlainTextEdit, QScrollBar, QToolTip
    pal = palette()
    app.setPalette(pal)
    QToolTip.setPalette(pal)
    if not app.styleSheet():
        app.setStyleSheet(feuille_de_style())
    for f in fenetres:
        for lab in f.findChildren(QLabel):
            colorer(lab)
        for typ in (QScrollBar, QLineEdit, QListWidget, QPlainTextEdit, QMenu):
            for w in f.findChildren(typ):
                w.style().unpolish(w)
                w.style().polish(w)
                w.update()
