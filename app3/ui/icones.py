"""Icônes SVG 24 × 24, trait 1,5 (jeu unique des deux thèmes, planche_icones.png du 24/12/2026).

Seule touche « hacking » : l'œil de Vue d'ensemble (repères d'angle + pupille carrée), qui sait s'ouvrir
(`ouverture` 0-1, animation de changement d'onglet). Rendu par QSvgRenderer, mis en cache par
(nom, couleur, taille, rapport de pixels, ouverture, lueur).

    pixmap(nom, couleur, taille_px, ratio=1.0, ouverture=1.0, lueur=0.0) -> QPixmap
    dessiner(painter, rect, nom, couleur, ouverture=1.0, lueur=0.0)
    NOMS : ensemble, batterie, processus, sites, tailscale, terminal, claude, notes, systeme, reglages (+ alias)
Un nom inconnu donne l'icône de repli neutre (carré arrondi pointillé) : jamais d'exception dans un paintEvent.
"""
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Corps des icônes (repris tels quels de barre_c.py ; Sites = « </> » dans une fenêtre, choix de Louis).
CORPS = {
    "ensemble": '<g class="oeil" transform="{oeil}"><path d="M2.5 12C5 7.6 8.3 5.5 12 5.5s7 2.1 9.5 6.5C19 16.4 15.7 '
                '18.5 12 18.5S5 16.4 2.5 12Z"/><circle cx="12" cy="12" r="3.2"/><rect x="11.1" y="11.1" width="1.8" '
                'height="1.8" fill="currentColor" stroke="none"/></g><path d="M1.5 5V2.5H4M22.5 5V2.5H20M1.5 '
                '19v2.5H4M22.5 19v2.5H20" stroke-linecap="square" opacity=".6"/>',
    "batterie": '<rect x="2.5" y="7" width="17" height="10" rx="2.5"/><path d="M21.5 10.5v3"/><rect x="5" y="9.5" '
                'width="9" height="5" rx="1" fill="currentColor" stroke="none" opacity=".85"/>',
    "processus": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5"/><rect x="9.5" y="9.5" width="5" height="5" '
                 'rx=".8"/><path d="M9.5 3.5v3M14.5 3.5v3M9.5 17.5v3M14.5 17.5v3M3.5 9.5h3M3.5 14.5h3M17.5 '
                 '9.5h3M17.5 14.5h3"/>',
    "sites": '<rect x="2.5" y="4.5" width="19" height="15" rx="2"/><path d="M2.5 8.5h19"/><path d="M9.5 11.5l-2.5 '
             '2.5 2.5 2.5M14.5 11.5l2.5 2.5-2.5 2.5M12.8 11l-1.6 6"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.6 2.4 3.6 5.4 3.6 8.5s-1 6.1-3.6 8.5M12 '
             '3.5C9.4 5.9 8.4 8.9 8.4 12s1 6.1 3.6 8.5"/>',
    "tailscale": "".join(
        f'<circle cx="{x}" cy="{y}" r="2.3" stroke="none" fill="currentColor"'
        + ('' if (y == 12 or (x, y) == (12, 19)) else ' fill-opacity="0.3"') + '/>'
        for y in (5, 12, 19) for x in (5, 12, 19)),
    "terminal": '<path d="M4 6.5l5.5 5.5L4 17.5" stroke-linecap="square" stroke-linejoin="miter"/><path d="M12.5 '
                '17.5h7.5" stroke-linecap="square"/>',
    "claude": '<rect x="3" y="7.5" width="13" height="10" rx="2.5"/><path d="M9.5 7.5V4.5M8 3.5h3"/><circle cx="7" '
              'cy="12.5" r="1.1" fill="currentColor" stroke="none"/><circle cx="12" cy="12.5" r="1.1" '
              'fill="currentColor" stroke="none"/><path d="M1.5 11v3M17.5 11v3" opacity=".6"/><path d="M16.6 '
              '22l2.4-6.2 2.4 6.2M17.6 20h2.8" stroke-width="1.3"/>',
    "notes": '<path d="M6 3.5h8.5l3.5 3.5v13.5H6Z"/><path d="M14.5 3.5V7H18M8.8 11h6.4M8.8 14.5h6.4M8.8 18h4"/>',
    "systeme": '<path d="M12 2.8l7.5 2.8v5.9c0 4.4-3.1 7.9-7.5 9.4-4.4-1.5-7.5-5-7.5-9.4V5.6Z"/><path d="M8.8 '
               '12l2.2 2.2 4.2-4.6"/>',
    "reglages": '<path d="M3 7h10M18 7h3M3 17h3M11 17h10"/><circle cx="15.5" cy="7" r="2.3"/><circle cx="8.5" '
                'cy="17" r="2.3"/>',
    # petites icônes d'interface
    "actualiser": '<path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 4v4.5h-4.5"/>',
    "alerte": '<path d="M12 3.5l9 16H3Z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.3" r=".6" fill="currentColor"/>',
    "ok": '<circle cx="12" cy="12" r="8.5"/><path d="M8.3 12.2l2.6 2.6 4.8-5.2"/>',
}
# Repli d'un nom inconnu (onglet ajouté sans icône) : neutre, ne ressemble à aucune autre.
REPLI = '<rect x="4.5" y="4.5" width="15" height="15" rx="3" stroke-dasharray="2.5 2.5"/>'
ALIAS = {"vue": "ensemble", "agents": "claude", "bloc-notes": "notes", "blocnotes": "notes", "systeme_": "systeme",
         "reglage": "reglages", "processeur": "processus"}
NOMS = [k for k in CORPS]

_cache = {}


def _svg(nom, couleur, ouverture):
    corps = CORPS.get(ALIAS.get(nom, nom), REPLI)
    if "{oeil}" in corps:
        k = .08 + .92 * max(0.0, min(1.0, ouverture))
        corps = corps.replace("{oeil}", f"translate(0 {12 - 12 * k:.3f}) scale(1 {k:.3f})")
    coul = couleur.name(QColor.NameFormat.HexRgb)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{coul}" '
            f'color="{coul}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
            + corps.replace("currentColor", coul) + "</svg>")


def existe(nom):
    return ALIAS.get(nom, nom) in CORPS


def pixmap(nom, couleur, taille, ratio=1.0, ouverture=1.0, lueur=0.0):
    """Icône rendue à `taille` px logiques (QPixmap au bon ratio). `lueur` 0-1 : halo d'accent (néo-terminal actif)."""
    couleur = QColor(couleur)
    ouv = round(ouverture, 2)
    lu = round(lueur, 2)
    cle = (nom, couleur.rgba(), round(taille, 2), round(ratio, 2), ouv, lu)
    pm = _cache.get(cle)
    if pm is not None:
        return pm
    marge = 6 if lu > 0 else 0               # place pour le halo
    cote = int(round((taille + 2 * marge) * ratio))
    img = QImage(cote, cote, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    opaque = QColor(couleur)
    opaque.setAlpha(255)
    rendu = QSvgRenderer(QByteArray(_svg(nom, opaque, ouv).encode("utf-8")))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    zone = QRectF(marge * ratio, marge * ratio, taille * ratio, taille * ratio)
    if lu > 0:
        # halo : l'icône floutée par superposition de copies décalées (drop-shadow 0 0 4px de la maquette)
        halo = QImage(cote, cote, QImage.Format.Format_ARGB32_Premultiplied)
        halo.fill(Qt.GlobalColor.transparent)
        ph = QPainter(halo)
        ph.setRenderHint(QPainter.RenderHint.Antialiasing)
        rendu.render(ph, zone)
        ph.end()
        pas = [(dx, dy) for dx in (-3, -2, -1, 0, 1, 2, 3) for dy in (-3, -2, -1, 0, 1, 2, 3) if dx * dx + dy * dy <= 10]
        p.setOpacity(min(1.0, .6 * lu * 2.4 / len(pas)))
        for dx, dy in pas:
            p.drawImage(QPointF(dx * ratio, dy * ratio), halo)
        p.setOpacity(1.0)
    rendu.render(p, zone)
    p.end()
    if couleur.alpha() < 255:
        img2 = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img2.fill(Qt.GlobalColor.transparent)
        p = QPainter(img2)
        p.setOpacity(couleur.alphaF())
        p.drawImage(0, 0, img)
        p.end()
        img = img2
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    if len(_cache) > 600:
        _cache.clear()
    _cache[cle] = pm
    return pm


def dessiner(p, rect, nom, couleur, ouverture=1.0, lueur=0.0):
    """Dessine l'icône centrée dans `rect` (QRectF, px logiques) avec le painter `p`."""
    taille = min(rect.width(), rect.height())
    ratio = p.device().devicePixelRatioF() if p.device() is not None else 1.0
    pm = pixmap(nom, couleur, taille, ratio, ouverture, lueur)
    marge = 6 if round(lueur, 2) > 0 else 0
    x = rect.center().x() - taille / 2 - marge
    y = rect.center().y() - taille / 2 - marge
    p.drawPixmap(QPointF(x, y), pm)
