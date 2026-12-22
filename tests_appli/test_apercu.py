"""J8 (lot 4) : aperçu des images et des PDF de la page Cloud (app/apercu.py), hors écran contre le faux Nextcloud
WebDAV : image (zoom molette, déplacement), PDF (pages rendues), précédent / suivant, Échap, clic dehors, plafond
30 Mo, PDF illisible, cache vidé (dossier de config seulement). Captures dans CAPTURES_APERCU si la variable est
posée (sombre et clair)."""
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter, QPageSize, QPdfWriter,  # noqa: E402
                           QRadialGradient)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget  # noqa: E402

import faux_webdav  # noqa: E402
from app import apercu, cloud as page_cloud, cloud_client as cc, config, theme  # noqa: E402
from app.fenetre import creer_application  # noqa: E402
from app.widgets import Fond  # noqa: E402

CAPT = os.environ.get("CAPTURES_APERCU")


def attendre(cond, max_s=8.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def faire_image(chemin, w=1600, h=1000, fmt=None):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor("#203a8f"))
    g.setColorAt(1, QColor("#c2477a"))
    p.fillRect(img.rect(), g)
    r = QRadialGradient(QPointF(w * .3, h * .4), h * .5)
    r.setColorAt(0, QColor(255, 230, 160, 230))
    r.setColorAt(1, QColor(255, 230, 160, 0))
    p.fillRect(img.rect(), r)
    p.setPen(QColor("white"))
    p.setFont(QFont("DejaVu Sans", 64, QFont.Weight.Bold))
    p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, Path(chemin).stem)
    p.end()
    assert img.save(str(chemin), fmt)


def faire_pdf(chemin, pages=3):
    w = QPdfWriter(str(chemin))
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setResolution(96)
    p = QPainter(w)
    for i in range(pages):
        if i:
            w.newPage()
        p.setFont(QFont("DejaVu Sans", 28, QFont.Weight.Bold))
        p.drawText(60, 120, f"Facture d'essai · page {i + 1} / {pages}")
        p.setFont(QFont("DejaVu Sans", 12))
        for j in range(18):
            p.drawText(60, 200 + j * 36, f"Ligne {j + 1} : prestation fictive ........................ {12 * (j + 1)},00 €")
        p.fillRect(60, 900, 300, 8, QColor("#3d6bff"))
    p.end()


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture
def monde(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path / "conf"))
    (tmp_path / "conf").mkdir()
    monkeypatch.setattr(cc, "keyring", None)
    cc._memoire.clear()
    ouverts = []
    monkeypatch.setattr(page_cloud.QDesktopServices, "openUrl", lambda u: ouverts.append(u) or True)
    monkeypatch.setattr(page_cloud, "dossier_telechargements",
                        lambda: Path(tmp_path / "dl").mkdir(exist_ok=True) or tmp_path / "dl")
    racine = tmp_path / "cloud"
    racine.mkdir()
    faire_image(racine / "Coucher de soleil.jpg", fmt="JPG")
    faire_image(racine / "Schéma.png", 900, 1300)
    faire_pdf(racine / "Facture essai.pdf")
    (racine / "Cassé.pdf").write_bytes(b"%PDF-1.4 pas un vrai pdf")
    (racine / "Lisez-moi.md").write_text("bonjour", encoding="utf-8")
    with open(racine / "Gros.png", "wb") as f:          # 31 Mo (creux) : au-dessus du plafond
        f.truncate(31 * 1024 * 1024)
    srv = faux_webdav.demarrer(str(racine))
    cc.garder_mot_de_passe("louis", faux_webdav.MDP)
    conf = dict(config.DEFAUTS, cloud=f"http://127.0.0.1:{srv.server_port}", utilisateur_cloud="louis")
    yield conf, tmp_path, ouverts
    srv.shutdown()


def fenetre(conf, w=1280, h=800):
    fen = Fond()
    v = QVBoxLayout(fen)
    p = page_cloud.PageCloud(conf)
    v.addWidget(p)
    fen.resize(w, h)
    fen.show()
    assert attendre(lambda: p.liste.count() > 0, 8)
    return fen, p


def element(p, nom):
    return next(e for e in p._elements if e.nom == nom)


def capture(fen, nom):
    if CAPT:
        Path(CAPT).mkdir(parents=True, exist_ok=True)
        attendre(lambda: False, 0.5)
        fen.grab().save(str(Path(CAPT) / f"{nom}.png"))


def test_genre():
    E = cc.Element
    assert apercu.genre(E("a.JPG", "a.JPG", False, 1, None)) == "image"
    assert apercu.genre(E("b.webp", "b.webp", False, 1, None)) == "image"
    assert apercu.genre(E("c.pdf", "c.pdf", False, 1, None)) == "pdf"
    assert apercu.genre(E("d.md", "d.md", False, 1, None)) is None
    assert apercu.genre(E("Photos", "Photos/", True, None, None)) is None


def test_image_zoom_suivant_echap(monde):
    conf, base, _ = monde
    fen, p = fenetre(conf)
    p.liste.setCurrentRow([e.nom for e in p._elements].index("Coucher de soleil.jpg"))
    assert p.b_apercu.isEnabled()
    p._apercu_selection()
    ap = fen._apercu
    assert ap.isVisible()
    assert attendre(lambda: ap.pile.currentWidget() is ap.v_image and ap.v_image.pm is not None, 8)
    assert ap.v_image.pm.width() == 1600
    z0 = ap.v_image.zoom
    assert z0 < 1.0                                      # ajustée à la vue
    assert any(f.name.endswith("Coucher de soleil.jpg") for f in apercu.dossier_cache().iterdir())
    assert apercu.dossier_cache().parent == config.dossier()
    capture(fen, "apercu_image_sombre")
    centre = QPointF(ap.v_image.width() / 2, ap.v_image.height() / 2)
    ap.v_image.zoomer(1.2 ** 3, centre)
    assert attendre(lambda: not ap.v_image._z._actif, 3)
    assert ap.v_image.zoom == pytest.approx(z0 * 1.2 ** 3, rel=.02)
    assert "%" in ap.l_info.text()
    # → : fichier suivant affichable (dans l'ordre de la liste : Cassé.pdf, Coucher…, Facture…, Gros.png, Schéma.png)
    noms = [e.nom for e in ap.elements]
    assert "Lisez-moi.md" not in noms
    QTest.keyClick(ap, Qt.Key.Key_Right)
    assert ap.element.nom == noms[(noms.index("Coucher de soleil.jpg") + 1) % len(noms)]
    QTest.keyClick(ap, Qt.Key.Key_Left)
    assert ap.element.nom == "Coucher de soleil.jpg"
    QTest.keyClick(ap, Qt.Key.Key_Escape)
    assert not ap.isVisible()
    assert not any(apercu.dossier_cache().iterdir())   # cache vidé à la fermeture
    fen.close()


@pytest.mark.skipif(not apercu.pdf_disponible(), reason="pypdfium2 absent")
def test_pdf_pages_et_clic_dehors(monde):
    conf, base, _ = monde
    fen, p = fenetre(conf)
    ap = apercu.ouvrir(p, element(p, "Facture essai.pdf"))
    assert attendre(lambda: len(ap.v_pdf.pages) == 3, 15)
    assert ap.pile.currentWidget() is ap.v_pdf
    assert "3 pages" in ap.l_info.text()
    lab = ap.v_pdf.pages[0]
    assert lab.width() > 300 and lab.height() > lab.width()          # feuille A4 en hauteur
    img = lab.pixmap().toImage()
    assert QColor(img.pixel(5, 5)).lightness() > 240                  # papier blanc
    capture(fen, "apercu_pdf_sombre")
    QTest.mouseClick(ap, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))  # clic dehors
    assert not ap.isVisible()
    fen.close()


def test_pdf_casse_et_plafond(monde):
    conf, base, ouverts = monde
    fen, p = fenetre(conf)
    ap = apercu.ouvrir(p, element(p, "Gros.png"))
    assert ap.pile.currentWidget() is ap.v_msg and "trop gros" in ap.l_msg.text().lower()
    assert not apercu.dossier_cache().exists() or not any(apercu.dossier_cache().iterdir())   # rien téléchargé
    ap._ouvrir_windows()                                 # « Ouvrir avec l'appli Windows » : téléchargé puis ouvert
    assert attendre(lambda: (base / "dl" / "Gros.png").exists() and ouverts, 15)
    if apercu.pdf_disponible():
        ap = apercu.ouvrir(p, element(p, "Cassé.pdf"))
        assert attendre(lambda: "impossible" in ap.l_msg.text().lower(), 10)
        assert ap.isVisible()
    ap.fermer()
    fen.close()


def test_plafond_pendant_le_telechargement(monde, monkeypatch):
    """Taille inconnue dans la liste : le téléchargement s'arrête au-delà du plafond."""
    conf, base, _ = monde
    monkeypatch.setattr(apercu, "PLAFOND", 10 * 1024)
    fen, p = fenetre(conf)
    e = element(p, "Coucher de soleil.jpg")
    e2 = cc.Element(e.nom, e.chemin, False, None, None)
    p._elements = [e2]
    ap = apercu.ouvrir(p, e2)
    assert attendre(lambda: "plus de 30 mo" in ap.l_msg.text().lower(), 8)
    ap.fermer()
    fen.close()


def test_captures_clair(monde):
    if not CAPT:
        pytest.skip("captures seulement avec CAPTURES_APERCU")
    conf, base, _ = monde
    theme.choisir("clair")
    try:
        fen, p = fenetre(conf)
        ap = apercu.ouvrir(p, element(p, "Schéma.png"))
        assert attendre(lambda: ap.v_image.pm is not None, 8)
        capture(fen, "apercu_image_clair")
        if apercu.pdf_disponible():
            ap = apercu.ouvrir(p, element(p, "Facture essai.pdf"))
            assert attendre(lambda: len(ap.v_pdf.pages) == 3, 15)
            capture(fen, "apercu_pdf_clair")
        ap = apercu.ouvrir(p, element(p, "Gros.png"))
        capture(fen, "apercu_trop_gros_clair")
        ap.fermer()
        fen.close()
    finally:
        theme.choisir("sombre")


def _rss_mo():
    with open("/proc/self/status", encoding="ascii") as f:
        for ligne in f:
            if ligne.startswith("VmRSS:"):
                return int(ligne.split()[1]) / 1024
    return 0.0


@pytest.mark.skipif(not apercu.pdf_disponible() or not os.path.exists("/proc/self/status"),
                    reason="pypdfium2 absent ou mesure RSS impossible (Linux seulement)")
def test_pdf_60_pages_memoire(monde):
    """J8 correcteur (C4) : un PDF de 60 pages ne rend que PAGES_PDF_MAX (≤ 20) pages ; mémoire ≤ +250 Mo (RSS)."""
    conf, base, _ = monde
    assert apercu.PAGES_PDF_MAX <= 20
    faire_pdf(base / "cloud" / "Long.pdf", pages=60)
    fen, p = fenetre(conf)
    assert attendre(lambda: any(e.nom == "Long.pdf" for e in p._elements), 8)
    attendre(lambda: False, 0.5)
    avant = _rss_mo()
    ap = apercu.ouvrir(p, element(p, "Long.pdf"))
    assert attendre(lambda: len(ap.v_pdf.pages) == apercu.PAGES_PDF_MAX, 60)
    attendre(lambda: False, 1.0)
    largeur = ap.v_pdf.pages[0].pixmap().width()
    apres = _rss_mo()
    print(f"\nPDF 60 pages : {len(ap.v_pdf.pages)} pages de {largeur} px rendues ; RSS {avant:.0f} → {apres:.0f} Mo "
          f"(+{apres - avant:.0f} Mo)")
    assert "60 pages" in ap.l_info.text() and "20 premières" in ap.l_info.text()
    assert apres - avant <= 250
    ap.fermer()
    fen.close()
