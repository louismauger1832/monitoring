"""Temps de réponse des sites dans le temps + certificats HTTPS (v0.9, J10 lot D, add-ons 6 et 12 de Louis).

Dans chaque carte de la page Sites : mini-courbe 24 h / 7 j du temps de réponse (HTTPS bleu, local vert) et ligne
« Certificat valable jusqu'au … » (orange sous 14 jours, rouge sous 3 jours ou certificat refusé).
Données : GET /v2/latence?h=24|168 (lu seulement quand la page Sites est affichée, toutes les 2 min) et
GET /v2/certificats (toutes les heures, même page cachée : il nourrit l'alerte certificat ; le relais garde 6 h).
Chaque lecture dans un fil ; jamais deux lectures de la même route à la fois.
"""
import bisect
import threading
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import client, formats as F, icones, theme
from .widgets import Segments, alpha, definir_ton, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
LATENCE_MS = 2 * 60 * 1000
CERTIFICATS_MS = 60 * 60 * 1000
PREMIERS_CERTIFICATS_MS = 4000
# J10 (correction transition) : première lecture de /v2/latence APRÈS la transition de page (profondeur verre 0,35 s) :
# la lecture + normalisation (Python, ~0,1-0,2 s de calcul) prenait le GIL pendant le rendu des bandes de la page.
PREMIERE_LATENCE_MS = 600
PERIODES = [("24 h", 24), ("7 j", 168)]
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
NIVEAUX = ("ok", "attention", "panne", "inconnu")


# ---------------------------------------------------------------------------------------------- client
def _stats(x):
    x = client._d(x)
    return {k: client._n(x.get(k)) for k in ("derniere_ms", "moyenne_ms", "max_ms", "p95_ms")}


def normaliser_latence(brut, h=24):
    b = client._d(brut)
    sites = {}
    for s in client._l(b.get("sites")):
        s = client._d(s)
        sid = client._s(s.get("id"))
        if not sid:
            continue
        pts = []
        for p in client._l(s.get("points")):
            p = client._d(p)
            t = F.iso(client._s(p.get("t")))
            if t is not None:
                pts.append((t.timestamp(), client._n(p.get("local")), client._n(p.get("https"))))
        pts.sort(key=lambda p: p[0])
        sites[sid] = {"id": sid, "nom": client._s(s.get("nom")) or sid, "local": _stats(s.get("local")),
                      "https": _stats(s.get("https")), "nb": client._n(s.get("nb")) or 0,
                      "sans_reponse_https": client._n(s.get("sans_reponse_https")) or 0,
                      "sans_reponse_local": client._n(s.get("sans_reponse_local")) or 0, "points": pts}
    heure = F.iso(client._s(b.get("heure")))
    return {"heure": heure.timestamp() if heure else None, "h": client._n(b.get("h")) or h,
            "pas_s": client._n(b.get("pas_s")) or 120, "depuis": client._s(b.get("depuis")), "sites": sites}


def lire_latence(relais, jeton, h=24, delai=client.DELAI_S):
    brut, _ = client._requete(relais, jeton, f"/v2/latence?h={int(h)}", delai, quoi="/v2/latence")
    return normaliser_latence(brut, h)


def normaliser_certificats(brut):
    b = client._d(brut)
    sites = {}
    for s in client._l(b.get("sites")):
        s = client._d(s)
        sid = client._s(s.get("id"))
        if not sid:
            continue
        niveau = s.get("niveau") if s.get("niveau") in NIVEAUX else "inconnu"
        sites[sid] = {"id": sid, "nom": client._s(s.get("nom")) or sid, "domaine": client._s(s.get("domaine")),
                      "expire_le": client._s(s.get("expire_le")), "jours_restants": client._n(s.get("jours_restants")),
                      "emetteur": client._s(s.get("emetteur")), "valide": client._b(s.get("valide")),
                      "niveau": niveau, "erreur": client._s(s.get("erreur"))}
    r = client._d(b.get("resume"))
    return {"heure": client._s(b.get("heure")), "verifie": client._s(b.get("verifie")),
            "resume": {"niveau": r.get("niveau") if r.get("niveau") in NIVEAUX else "inconnu",
                       "texte": client._s(r.get("texte")) or ""}, "sites": sites}


def lire_certificats(relais, jeton, delai=client.DELAI_S):
    brut, _ = client._requete(relais, jeton, "/v2/certificats", delai, quoi="/v2/certificats")
    return normaliser_certificats(brut)


# ---------------------------------------------------------------------------------------------- textes (purs)
def ms_texte(ms):
    if ms is None:
        return "—"
    return f"{F.nombre(ms / 1000, 1)} s" if ms >= 1000 else f"{int(round(ms))} ms"


def date_longue(iso):
    d = F.iso(iso)
    if d is None:
        return "—"
    return f"{d.day} {MOIS[d.month - 1]} {d.year}"


def texte_certificat(c):
    """(texte, ton) de la ligne « certificat » d'une carte de site."""
    if c is None:
        return "Certificat : lecture en attente", None
    if c["valide"] is False:
        return f"Certificat refusé : {(c['erreur'] or 'invalide').replace('Certificat refusé : ', '')}", "panne"
    if c["expire_le"] is None or c["jours_restants"] is None:
        return f"Certificat illisible ({c['erreur'] or 'pas de réponse'})", "inconnu"
    j = c["jours_restants"]
    reste = "expire aujourd'hui" if j < 1 else f"{int(j)} j"
    ton = c["niveau"] if c["niveau"] in ("attention", "panne") else "ok"
    return f"Certificat valable jusqu'au {date_longue(c['expire_le'])} ({reste})", ton


def resume_latence(s):
    """Ligne sous la mini-courbe : « HTTPS moy. 210 ms · max 1,2 s · local 15 ms »."""
    if s is None or not s["points"]:
        return "Pas encore de mesures sur la période."
    h, l = s["https"], s["local"]
    morceaux = [f"HTTPS moy. {ms_texte(h['moyenne_ms'])}", f"max {ms_texte(h['max_ms'])}",
                f"local {ms_texte(l['moyenne_ms'])}"]
    if s["sans_reponse_https"]:
        morceaux.append(f"{s['sans_reponse_https']} sans réponse")
    return " · ".join(morceaux)


def plafond_ms(v):
    """Plafond « rond » de l'axe (100, 200, 250, 500 ms, 1 s, 2 s, 5 s…), 100 ms au moins."""
    for p in (100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000):
        if v <= p:
            return p
    return 20000


# ---------------------------------------------------------------------------------------------- suivi
class SuiviLatence(QObject):
    """Lit /v2/latence (page Sites affichée seulement) et /v2/certificats (toutes les heures, toujours)."""
    latence_recue = Signal(dict)
    certificats_recus = Signal(dict)
    echec = Signal(str, str)        # (quoi, message)
    _relire = Signal()              # J10 correction 8

    def __init__(self, connexion_de, parent=None):
        super().__init__(parent)
        self._relire.connect(self.lire_latence, Qt.ConnectionType.QueuedConnection)
        self.connexion_de = connexion_de
        self.h = 24
        self.en_cours = set()
        self._tl = QTimer(self)
        self._tl.setInterval(LATENCE_MS)
        self._tl.timeout.connect(self.lire_latence)
        self._tc = QTimer(self)
        self._tc.setInterval(CERTIFICATS_MS)
        self._tc.timeout.connect(self.lire_certificats)

    def demarrer(self):
        if not self._tl.isActive():
            self._tl.start()
            QTimer.singleShot(PREMIERE_LATENCE_MS, self, self._premiere)

    def _premiere(self):
        if self._tl.isActive():      # page encore affichée
            self.lire_latence()

    def arreter(self):
        self._tl.stop()

    def demarrer_certificats(self):
        if not self._tc.isActive():
            self._tc.start()
            QTimer.singleShot(PREMIERS_CERTIFICATS_MS, self.lire_certificats)

    def changer_h(self, h):
        if h != self.h:
            self.h = h
            self.lire_latence()

    def _lancer(self, quoi, fonction, signal):
        cnx = self.connexion_de()
        if quoi in self.en_cours or cnx is None or not getattr(cnx, "relais", ""):
            return
        self.en_cours.add(quoi)
        relais, jeton = cnx.relais, cnx.jeton

        def travail():
            try:
                d = fonction(relais, jeton)
                self.en_cours.discard(quoi)
                if d is not None:          # None : lecture périmée, relue (J10 correction 8)
                    signal.emit(d)
            except client.ErreurRelais as e:
                self.en_cours.discard(quoi)
                self.echec.emit(quoi, e.message)
            except Exception as e:  # noqa: BLE001
                self.en_cours.discard(quoi)
                self.echec.emit(quoi, f"Erreur inattendue : {type(e).__name__}")
        threading.Thread(target=travail, daemon=True).start()

    def lire_latence(self):
        h = self.h

        def lire(r, j):
            d = lire_latence(r, j, h)
            if self.h != h:      # J10 correction 8 : période changée pendant la lecture : on relit la bonne période
                self.en_cours.discard("latence")   # avant le signal : la relecture ne doit pas être sautée
                self._relire.emit()   # (signal : relecture lancée depuis le fil de l'interface)
                return None           # résultat périmé : jamais affiché
            return d
        self._lancer("latence", lire, self.latence_recue)

    def lire_certificats(self):
        self._lancer("certificats", lire_certificats, self.certificats_recus)


# ---------------------------------------------------------------------------------------------- mini-courbe
class MiniCourbe(QWidget):
    """Courbe compacte : HTTPS (bleu, rempli) et local (vert, trait fin) ; survol = heure + valeurs."""
    HAUTEUR = 62

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.HAUTEUR)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.serie = None           # liste de (t, local, https)
        self.debut = self.fin = None
        self.pas = 120
        self.vmax = 100
        self._souris = None
        self.message = "Chargement…"
        # J10 (correction transition) : courbe dessinée UNE fois dans une image gardée tant que données, taille et
        # thème ne changent pas ; un rendu (survol, transition de page) ne fait plus que la copier (~0,1 ms).
        self._image = None
        self._cle = None
        self._version = 0

    def definir(self, serie, debut, fin, pas, message=""):
        self.serie = serie or []
        self.debut, self.fin, self.pas = debut, fin, pas or 120
        vals = sorted(v for p in self.serie for v in (p[1], p[2]) if v is not None)
        # plafond sur le 98e centile : un pic isolé ne tasse pas toute la courbe (il dépasse, coupé en haut)
        ref = vals[min(len(vals) - 1, int(len(vals) * .98))] if vals else 0
        self.vmax = plafond_ms(ref * 1.1)
        self.message = message
        self._version += 1
        self.update()
        QTimer.singleShot(0, self.preparer)      # image prête avant le premier affichage (page encore cachée)

    def _cle_image(self):
        return (self.width(), self.height(), self.devicePixelRatioF(), theme.courant()["nom"], self._version)

    def preparer(self):
        """Dessine la partie fixe de la courbe dans self._image si elle n'est plus à jour."""
        try:
            if self.width() < 4 or self._cle == self._cle_image():
                return
        except RuntimeError:          # widget détruit entre-temps
            return
        dpr = self.devicePixelRatioF()
        img = QPixmap(max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr)))
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._dessiner_fixe(p)
        p.end()
        self._image, self._cle = img, self._cle_image()

    def zone(self):
        return QRectF(2, 14, self.width() - 4, self.height() - 16)

    def X(self, t):
        z = self.zone()
        return z.left() + (t - self.debut) / max(1.0, self.fin - self.debut) * z.width()

    def Y(self, v):
        z = self.zone()
        return z.bottom() - min(1.0, v / self.vmax) * z.height()

    def mouseMoveEvent(self, e):
        self._souris = e.position()
        self.update()

    def leaveEvent(self, e):
        self._souris = None
        self.update()

    def _morceaux(self, idx):
        trou = max(3 * self.pas, 600)
        morceaux, cour = [], []
        for p in self.serie:
            if p[idx] is None or (cour and p[0] - cour[-1][0] > trou):
                if cour:
                    morceaux.append(cour)
                cour = [] if p[idx] is None else [p]
            else:
                cour.append(p)
        if cour:
            morceaux.append(cour)
        return morceaux

    def paintEvent(self, e):
        self.preparer()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._image)
        if self.serie and self.debut is not None and self._souris is not None:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._dessiner_survol(p, theme.courant(), self.zone())
        p.end()

    def _dessiner_fixe(self, p):
        t = theme.courant()
        z = self.zone()
        p.setPen(QPen(t["piste"], 1))
        for k in (0, 0.5, 1):
            y = z.bottom() - k * z.height()
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
        p.setFont(theme.police(10.5, DB))
        if not self.serie or self.debut is None:
            p.setPen(t["tres_discret"])
            p.drawText(z, Qt.AlignmentFlag.AlignCenter, self.message or "Pas encore de mesures.")
            return
        p.setPen(t["tres_discret"])
        p.drawText(QRectF(z.left(), 0, z.width(), 13), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   ms_texte(self.vmax))
        p.save()
        p.setClipRect(z.adjusted(-1, -2, 1, 1))
        for idx, col, epais, rempli in ((2, t["bleu"], 1.6, True), (1, t["vert"], 1.2, False)):
            for m in self._morceaux(idx):
                xy = [(self.X(q[0]), self.Y(q[idx])) for q in m]
                if len(xy) == 1:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(col)
                    p.drawEllipse(QPointF(*xy[0]), 1.8, 1.8)
                    continue
                ch = QPainterPath()
                ch.moveTo(QPointF(*xy[0]))
                for q in xy[1:]:
                    ch.lineTo(QPointF(*q))
                if rempli:
                    r = QPainterPath(ch)
                    r.lineTo(QPointF(xy[-1][0], z.bottom()))
                    r.lineTo(QPointF(xy[0][0], z.bottom()))
                    g = QLinearGradient(0, z.top(), 0, z.bottom())
                    g.setColorAt(0, alpha(col, .26))
                    g.setColorAt(1, alpha(col, 0))
                    p.fillPath(r, QBrush(g))
                p.setPen(QPen(col, epais, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(ch)
        # sans réponse HTTPS : petites marques rouges en bas
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(t["rouge"], .85))
        for q in self.serie:
            if q[2] is None:
                p.drawRoundedRect(QRectF(self.X(q[0]) - 1.5, z.bottom() - 4, 3, 4), 1, 1)
        p.restore()

    def _dessiner_survol(self, p, t, z):
        s = self._souris
        if s is not None and z.contains(s):
            ts = [q[0] for q in self.serie]
            tt = self.debut + (s.x() - z.left()) / max(1.0, z.width()) * (self.fin - self.debut)
            i = bisect.bisect_left(ts, tt)
            i = min(range(max(i - 1, 0), min(i + 1, len(ts) - 1) + 1), key=lambda j: abs(ts[j] - tt))
            t0, loc, htt = self.serie[i]
            x = self.X(t0)
            p.setPen(QPen(alpha(t["discret"], .5), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            for v, col in ((htt, t["bleu"]), (loc, t["vert"])):
                if v is not None:
                    p.setPen(QPen(t["fond"], 1.5))
                    p.setBrush(col)
                    p.drawEllipse(QPointF(x, self.Y(v)), 3.5, 3.5)
            d = datetime.fromtimestamp(t0)
            quand = d.strftime("%H:%M") if self.fin - self.debut <= 86400 + 600 else d.strftime("%d/%m %H:%M")
            txt = f"{quand}  ·  HTTPS {ms_texte(htt) if htt is not None else 'sans réponse'}  ·  local {ms_texte(loc)}"
            p.setFont(theme.police(11, DB))
            larg = p.fontMetrics().horizontalAdvance(txt) + 16
            bx = min(max(z.left(), x - larg / 2), z.right() - larg)
            r = QRectF(bx, 0, larg, 18)
            p.setPen(QPen(alpha(t["bleu"], .5), 1))
            p.setBrush(t["fond"])
            p.drawRoundedRect(r, 9, 9)
            p.setPen(t["texte"])
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)


class IconeCertificat(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.ton = None

    def set(self, ton):
        self.ton = ton
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = theme.ton(self.ton) if self.ton else theme.courant()["tres_discret"]
        icones.dessiner(p, "cadenas", QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), col, 1.6)
        p.end()


class BlocLatence(QWidget):
    """Bloc posé dans CarteSite : titre + 24 h / 7 j, mini-courbe, résumé, ligne du certificat."""
    periode_changee = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        tete = QHBoxLayout()
        tete.setSpacing(6)
        tete.addWidget(texte("Temps de réponse", 12, DB, role="discret"))
        tete.addStretch(1)
        self.segments = Segments([x for x, _ in PERIODES], 0, 44, 26)
        self.segments.setFont(theme.police(11.5, DB))
        self.segments.choisi.connect(lambda i: self.periode_changee.emit(PERIODES[i][1]))
        tete.addWidget(self.segments)
        v.addLayout(tete)
        self.courbe = MiniCourbe()
        v.addWidget(self.courbe)
        self.resume = texte("Chargement…", 12, role="tres_discret", retour=True)
        v.addWidget(self.resume)
        v.addSpacing(4)
        lc = QHBoxLayout()
        lc.setSpacing(6)
        self.cert_ic = IconeCertificat()
        self.cert = texte("Certificat : lecture en attente", 12.5, DB, role="discret", retour=True)
        lc.addWidget(self.cert_ic, 0, Qt.AlignmentFlag.AlignVCenter)
        lc.addWidget(self.cert, 1)
        v.addLayout(lc)
        self.donnees = None

    def choisir_h(self, h):
        for i, (_, x) in enumerate(PERIODES):
            if x == h:
                self.segments.choisir(i, emettre=False, animer=self.isVisible())

    def set_latence(self, d, sid):
        """d : réponse normalisée de /v2/latence (toute la page) ; sid : site de la carte."""
        s = d["sites"].get(sid) if d else None
        self.donnees = s
        fin = d["heure"] if d and d["heure"] else (s["points"][-1][0] if s and s["points"] else None)
        debut = fin - d["h"] * 3600 if fin is not None else None
        self.courbe.definir(s["points"] if s else [], debut, fin, d["pas_s"] if d else 120,
                            "" if s else "Pas encore de mesures pour ce site.")
        self.resume.setText(resume_latence(s))
        self.choisir_h(d["h"] if d else 24)

    def erreur_latence(self, message):
        if self.donnees is None:
            self.courbe.definir([], None, None, 120, "Courbe indisponible")
            self.resume.setText(f"Lecture impossible : {message}")

    def set_certificat(self, c):
        txt, ton = texte_certificat(c)
        self.cert.setText(txt)
        if c is not None:
            tip = [x for x in (c.get("domaine"), c.get("emetteur") and f"émis par {c['emetteur']}",
                               c.get("erreur")) if x]
            self.cert.setToolTip(" · ".join(tip))
        definir_ton(self.cert, ton if ton in ("attention", "panne") else None)
        self.cert_ic.set(ton)
