"""Icônes au trait (style d'Ensemble : trait 1.9, bouts ronds), dessinées depuis du SVG en mémoire et colorées."""
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

TRACES = {
    "ensemble": '<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/>'
                '<rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
    "sites": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"/>',
    "services": '<path d="M12 3 3 7.5 12 12l9-4.5L12 3z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/>',
    "tailscale": '<circle cx="12" cy="5" r="2.2"/><circle cx="5" cy="17" r="2.2"/><circle cx="19" cy="17" r="2.2"/>'
                 '<path d="M10.9 6.9 6.1 15.1M13.1 6.9l4.8 8.2M7.2 17h9.6"/>',
    "serveur": '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/>'
               '<path d="M7 7.5h.01M7 16.5h.01M11 7.5h6M11 16.5h6"/>',
    "batterie": '<rect x="2.5" y="7" width="17" height="10" rx="2.5"/><path d="M22 10.5v3"/><path d="M6 10v4M9.5 10v4"/>',
    "cloud": '<path d="M7 18.5h10.5a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.6 9.1 4.7 4.7 0 0 0 7 18.5z"/>',
    "soleil": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
    "lune": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "reglages": '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/>'
                '<circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    "rafraichir": '<path d="M20 11a8 8 0 0 0-14.7-4.3L3 9"/><path d="M3 4v5h5"/><path d="M4 13a8 8 0 0 0 14.7 4.3L21 15"/><path d="M21 20v-5h-5"/>',
    "terminal": '<rect x="2.5" y="4" width="19" height="16" rx="3"/><path d="m7 9.5 3 2.5-3 2.5M12.5 15H17"/>',
    "cle": '<circle cx="8" cy="15" r="4"/><path d="m10.8 12.2 8.7-8.7M16.5 6.5l2.5 2.5M14 9l2 2"/>',
    "linux": '<rect x="3" y="4" width="18" height="12" rx="2.5"/><path d="M8 20h8M12 16v4"/>',
    "windows": '<rect x="3" y="4" width="18" height="12" rx="2.5"/><path d="M8 20h8M12 16v4M12 4v12M3 10h18"/>',
    "telephone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "cadenas": '<rect x="4.5" y="10.5" width="15" height="10" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
    "alerte": '<path d="M12 3.5 2.5 20h19L12 3.5z"/><path d="M12 10v4.5M12 17.5h.01"/>',
    "horloge": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "thermo": '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/>',
    "eclair": '<path d="M13 2.5 4 14h7l-1 7.5L19 10h-7l1-7.5z"/>',
    "disque": '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "lien": '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>',
    "sauvegarde": '<path d="M5 3.5h11l3.5 3.5v13.5h-14.5z"/><path d="M8 3.5v5h7v-5M8 20.5v-6h8v6"/>',
    "dns": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "chevron": '<path d="m9 5.5 6.5 6.5L9 18.5"/>',
    "croix": '<path d="M6 6l12 12M18 6 6 18"/>',
    "fleche": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    # réseau maillé (appareil sans réseau / Tailscale) : dessin simple à 5 nœuds, pas le logo de Tailscale
    "maille": '<circle cx="12" cy="4.5" r="2"/><circle cx="4.5" cy="12" r="2"/><circle cx="19.5" cy="12" r="2"/>'
              '<circle cx="12" cy="19.5" r="2"/><circle cx="12" cy="12" r="1.6"/>'
              '<path d="M10.6 5.9 5.9 10.6M13.4 5.9l4.7 4.7M5.9 13.4l4.7 4.7M18.1 13.4l-4.7 4.7M6.5 12h4M13.6 12h3.9M12 6.5v3.9M12 13.6v3.9"/>',
    # J10 lot K : toile d'araignée (onglet Monitoring = agents Claude en graphe)
    "toile": '<path d="M12 2.5v19M3.8 7.2l16.4 9.6M3.8 16.8l16.4-9.6"/>'
             '<path d="M12 6.2l5 2.9v5.8l-5 2.9-5-2.9V9.1z"/><path d="M12 9.4l2.3 1.3v2.6L12 14.6l-2.3-1.3v-2.6z"/>',
    "journal": '<rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    "power": '<path d="M12 3v8"/><path d="M6.4 6.6a8 8 0 1 0 11.2 0"/>',
    "play": '<path d="M7 4.5v15l12-7.5z"/>',
    "loupe": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
    "bas": '<path d="M12 4v15M6 13l6 6 6-6"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "bouclier": '<path d="M12 3 4.5 6v5.5c0 4.6 3.2 8.2 7.5 9.5 4.3-1.3 7.5-4.9 7.5-9.5V6L12 3z"/><path d="m8.8 12 2.3 2.3 4.2-4.6"/>',
    "wifi_off": '<path d="M3 3l18 18"/><path d="M8.5 16.5a5 5 0 0 1 7 0M5 13a10 10 0 0 1 5-2.7M14 10.3A10 10 0 0 1 19 13M2 9.5a15 15 0 0 1 5-3M12 5a15 15 0 0 1 10 4.5"/><path d="M12 20h.01"/>',
    "dossier": '<path d="M3 7.5a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "fichier": '<path d="M6 2.5h8l4.5 4.5v14.5H6z"/><path d="M14 2.5V7h4.5"/>',
    "haut": '<path d="M12 20V5M6 11l6-6 6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "dossier_plus": '<path d="M3 7.5a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 11v5M9.5 13.5h5"/>',
    "retour": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    # J8 lot 2 (Admin : coffre des jetons)
    "oeil": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "oeil_barre": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/><path d="M4 4l16 16"/>',
    "copier": '<rect x="8.5" y="8.5" width="12" height="12" rx="2.5"/><path d="M15.5 8.5V6a2.5 2.5 0 0 0-2.5-2.5H6A2.5 2.5 0 0 0 3.5 6v7A2.5 2.5 0 0 0 6 15.5h2.5"/>',
    "crayon": '<path d="M4 20h4L19.5 8.5a2.8 2.8 0 0 0-4-4L4 16v4z"/><path d="m13.5 6.5 4 4"/>',
    "poubelle": '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/><path d="M10 11v5.5M14 11v5.5"/>',
    # Logo Tailscale barré (bandeau « Relais injoignable », 23/12/2026) : 3×3 points, le « T » plein (rangée du
    # milieu + centre du bas), les 5 autres pâles (30 %), barre en diagonale. Points PLEINS : « COULEUR » est
    # remplacé par la couleur dans svg() (le reste des tracés est au trait, fill="none").
    "tailscale_off": ''.join(
        f'<circle cx="{x}" cy="{y}" r="2.6" stroke="none" fill="COULEUR"'
        + ('' if (y == 12 or (x, y) == (12, 19)) else ' fill-opacity="0.3"') + '/>'
        for y in (5, 12, 19) for x in (5, 12, 19)),
}

# Icônes barrées : (x1, y1, x2, y2) dans la grille 24×24, épaisseur de la barre, largeur ajoutée du liseré. Dans
# pixmap(), la barre est dessinée APRÈS le tracé, avec un liseré transparent qui la détache des points pleins (sinon
# elle se fond dans le point central de même couleur). Barre fine et liseré étroit : le point central du « T » reste
# visible à 17 px (23/12/2026, relecteur).
BARRES = {"tailscale_off": ((3.5, 3.5, 20.5, 20.5), 1.5, 0.8)}


def svg(nom, couleur, epaisseur=1.9, barre=True):
    """SVG autonome. barre=True : barre comprise si l'icône est barrée, mais SANS liseré (aperçu, ou dessin repris
    ailleurs, ex. pastille des sites) ; le rendu de l'appli passe par pixmap(), qui appelle svg(barre=False) puis
    dessine barre et liseré lui-même."""
    corps = TRACES.get(nom, TRACES["ensemble"]).replace("COULEUR", couleur)
    if barre and nom in BARRES:
        (x1, y1, x2, y2), ep, _ = BARRES[nom]
        corps += f'<path d="M{x1} {y1}L{x2} {y2}" stroke-width="{ep}"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{couleur}" '
            f'stroke-width="{epaisseur}" stroke-linecap="round" stroke-linejoin="round">{corps}</svg>')


_cache = {}


def pixmap(nom, couleur, taille=20, ratio=2.0, epaisseur=1.9):
    """couleur : QColor. Rendu net sur écran haute densité (ratio)."""
    cle = (nom, couleur.rgba(), taille, ratio, epaisseur)
    if cle in _cache:
        return _cache[cle]
    hexa = couleur.name(couleur.NameFormat.HexRgb)
    rendu = QSvgRenderer(QByteArray(svg(nom, hexa, epaisseur, barre=False).encode()))
    pm = QPixmap(round(taille * ratio), round(taille * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setOpacity(couleur.alphaF())
    rendu.render(p, QRectF(0, 0, pm.width(), pm.height()))
    if nom in BARRES:
        k = pm.width() / 24.0
        coords, ep, lisere = BARRES[nom]
        x1, y1, x2, y2 = (v * k for v in coords)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.setPen(QPen(QColor(0, 0, 0, 0), (ep + lisere) * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(QPen(QColor(hexa), ep * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    p.end()
    pm.setDevicePixelRatio(ratio)
    _cache[cle] = pm
    return pm


def dessiner(p, nom, rect, couleur, epaisseur=1.9):
    """Dessine l'icône dans rect (QRectF) avec un QPainter déjà ouvert."""
    taille = round(min(rect.width(), rect.height()))
    pm = pixmap(nom, couleur, taille, max(2.0, p.device().devicePixelRatioF() if p.device() else 2.0), epaisseur)
    p.drawPixmap(rect.topLeft(), pm)
