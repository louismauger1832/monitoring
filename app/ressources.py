"""Ressources du serveur (v0.8, J9 lot B, choix de Louis 3 et 4) : cartes « Gourmands du moment » et « Réseau » de la
page Serveur.

Données : GET /v2/processus (top 5 processeur / mémoire, nom du programme + service systemd, jamais de ligne de
commande) et GET /v2/reseau?h= (débit montant / descendant, volume du jour, 7 j et 30 j). Lecture seule.
Coût : rien n'est demandé au relais tant que la page Serveur n'est pas affichée (SuiviRessources démarré par
PageServeur.showEvent, arrêté par hideEvent) ; ensuite processus toutes les 5 s, réseau toutes les 15 s, chaque
lecture dans un fil, jamais deux à la fois.
"""
import bisect
import math
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import client, formats as F, theme
from .batterie import GraphiqueTemps, ep, hm
from .widgets import Barre, GrilleSouple, LabelElide, Puce, Segments, Verre, alpha, definir_role, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
PROCESSUS_MS = 5000
RESEAU_MS = 15000
PERIODES = [("1 h", 1), ("6 h", 6), ("24 h", 24)]
NOMS_SERVICES = {"noyau": "noyau Linux", "terminal": "terminal web", "relais": "relais Monitoring",
                 "site-familial": "site familial", "devis": "serveur de devis", "orbit": "Orbit"}


# ---------------------------------------------------------------------------------------------- client
def _ligne_processus(x):
    x = client._d(x)
    nom = client._s(x.get("nom"))
    if not nom:
        return None
    return {"nom": nom, "service": client._s(x.get("service")), "utilisateur": client._s(x.get("utilisateur")),
            "nb": client._n(x.get("nb")) or 1, "cpu_pct": client._n(x.get("cpu_pct")),
            "ram_mo": client._n(x.get("ram_mo")), "ram_pct": client._n(x.get("ram_pct"))}


def lire_processus(relais, jeton, delai=client.DELAI_S):
    """GET /v2/processus, normalisé (clés toujours présentes, None si absent)."""
    brut, _ = client._requete(relais, jeton, "/v2/processus", delai, quoi="/v2/processus")
    b = client._d(brut)
    return {"heure": client._s(b.get("heure")), "cpu_total_pct": client._n(b.get("cpu_total_pct")),
            "coeurs_logiques": client._n(b.get("coeurs_logiques")), "nb_processus": client._n(b.get("nb_processus")),
            "ram_total_mo": client._n(b.get("ram_total_mo")), "ram_utilisee_mo": client._n(b.get("ram_utilisee_mo")),
            "cpu": [l for l in map(_ligne_processus, client._l(b.get("cpu"))) if l][:5],
            "ram": [l for l in map(_ligne_processus, client._l(b.get("ram"))) if l][:5]}


def _vol(x):
    x = client._d(x)
    return {"rx_o": client._n(x.get("rx_o")), "tx_o": client._n(x.get("tx_o"))}


def lire_reseau(relais, jeton, h=6, delai=client.DELAI_S):
    """GET /v2/reseau?h=, normalisé."""
    brut, _ = client._requete(relais, jeton, f"/v2/reseau?h={int(h)}", delai, quoi="/v2/reseau")
    b = client._d(brut)
    a = client._d(b.get("actuel"))
    pts = []
    for p in client._l(b.get("points")):
        p = client._d(p)
        if client._s(p.get("t")):
            pts.append({"t": p["t"], "rx_os": client._n(p.get("rx_os")), "tx_os": client._n(p.get("tx_os")),
                        "ts_rx_os": client._n(p.get("ts_rx_os")), "ts_tx_os": client._n(p.get("ts_tx_os"))})
    ifs = []
    for i in client._l(b.get("interfaces")):
        i = client._d(i)
        if client._s(i.get("nom")):
            ifs.append({"nom": i["nom"], "type": client._s(i.get("type")) or "autre",
                        "rx_os": client._n(i.get("rx_os")), "tx_os": client._n(i.get("tx_os")),
                        "jour_rx_o": client._n(i.get("jour_rx_o")), "jour_tx_o": client._n(i.get("jour_tx_o"))})
    jours = []
    for j in client._l(b.get("jours")):
        j = client._d(j)
        if client._s(j.get("jour")):
            jours.append({"jour": j["jour"], "rx_o": client._n(j.get("rx_o")), "tx_o": client._n(j.get("tx_o")),
                          "ts_rx_o": client._n(j.get("ts_rx_o")), "ts_tx_o": client._n(j.get("ts_tx_o"))})
    return {"heure": client._s(b.get("heure")), "h": client._n(b.get("h")) or h, "pas_s": client._n(b.get("pas_s")),
            "depuis": client._s(b.get("depuis")),
            "actuel": {"rx_os": client._n(a.get("rx_os")), "tx_os": client._n(a.get("tx_os")),
                       "sur_s": client._n(a.get("sur_s"))},
            "interfaces": ifs, "points": pts, "jour": _vol(b.get("jour")), "sept_jours": _vol(b.get("sept_jours")),
            "trente_jours": _vol(b.get("trente_jours")), "jours": jours}


# ---------------------------------------------------------------------------------------------- formats
def debit(o_s):
    """Octets par seconde -> « 12,3 ko/s »."""
    if o_s is None:
        return "—"
    for unite, f in (("Mo/s", 1024 ** 2), ("ko/s", 1024)):
        if o_s >= f:
            x = o_s / f
            return f"{F.nombre(x, 0 if x >= 100 or x == int(x) else 1)} {unite}"
    return f"{int(round(o_s))} o/s"


def nom_service(s):
    if s is None:
        return "hors service (session)"
    return NOMS_SERVICES.get(s, s)


# ---------------------------------------------------------------------------------------------- suivi
class SuiviRessources(QObject):
    """Lit /v2/processus et /v2/reseau tant que la page Serveur est affichée (demarrer / arreter)."""
    processus_recu = Signal(dict)
    reseau_recu = Signal(dict)
    echec = Signal(str, str)        # (quoi, message)

    def __init__(self, connexion_de, parent=None):
        super().__init__(parent)
        self.connexion_de = connexion_de        # fonction -> Connexion (ou None)
        self.h = 6
        self.en_cours = set()
        self._tp = QTimer(self)
        self._tp.setInterval(PROCESSUS_MS)
        self._tp.timeout.connect(self.lire_processus)
        self._tr = QTimer(self)
        self._tr.setInterval(RESEAU_MS)
        self._tr.timeout.connect(self.lire_reseau)

    def actif(self):
        return self._tp.isActive()

    def demarrer(self):
        if self._tp.isActive():
            return
        self._tp.start()
        self._tr.start()
        self.lire_processus()
        self.lire_reseau()

    def arreter(self):
        self._tp.stop()
        self._tr.stop()

    def changer_h(self, h):
        self.h = h
        self.lire_reseau()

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
                signal.emit(d)
            except client.ErreurRelais as e:
                self.en_cours.discard(quoi)
                self.echec.emit(quoi, e.message)
            except Exception as e:  # noqa: BLE001
                self.en_cours.discard(quoi)
                self.echec.emit(quoi, f"Erreur inattendue : {type(e).__name__}")
        threading.Thread(target=travail, daemon=True).start()

    def lire_processus(self):
        self._lancer("processus", lire_processus, self.processus_recu)

    def lire_reseau(self):
        h = self.h
        self._lancer("reseau", lambda r, j: lire_reseau(r, j, h), self.reseau_recu)


# ---------------------------------------------------------------------------------------------- gourmands
class LigneGourmand(QWidget):
    """« nom ×n · service ............ valeur » + barre fine."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 6)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(8)
        g = QVBoxLayout()
        g.setSpacing(0)
        self.nom = LabelElide("")
        self.nom.setFont(theme.police(14, DB))
        self.sous = LabelElide("")
        self.sous.setFont(theme.police(12))
        definir_role(self.sous, "discret")
        g.addWidget(self.nom)
        g.addWidget(self.sous)
        self.val = texte("", 14, B, chiffres=True)
        self.val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addLayout(g, 1)
        h.addWidget(self.val)
        v.addLayout(h)
        self.barre = Barre(5, seuils=(.5, .8))
        v.addWidget(self.barre)

    def set(self, l, genre):
        n = int(l["nb"] or 1)
        self.nom.setText(l["nom"] + (f"  ×{n}" if n > 1 else ""))
        self.sous.setText(" · ".join(x for x in (nom_service(l["service"]), l["utilisateur"]) if x))
        self.setToolTip(f"{l['nom']} : {n} processus · service {nom_service(l['service'])}"
                        + (f" · utilisateur {l['utilisateur']}" if l["utilisateur"] else ""))
        if genre == "cpu":
            v = l["cpu_pct"]
            self.val.setText(f"{F.nombre(v, 1)} %" if v is not None else "—")
            self.barre.set(min(1.0, (v or 0) / 100))
        else:
            mo = l["ram_mo"]
            self.val.setText(F.taille(mo * 1024 * 1024) if mo is not None else "—")
            self.barre.set(min(1.0, (l["ram_pct"] or 0) / 100) if l["ram_pct"] is not None else None)


class ColonneGourmands(QWidget):
    def __init__(self, titre, genre, parent=None):
        super().__init__(parent)
        self.genre = genre
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 12, 0)
        v.setSpacing(0)
        self.titre = texte(titre, 12.5, DB, role="discret")
        v.addWidget(self.titre)
        self.lignes = [LigneGourmand() for _ in range(5)]
        for l in self.lignes:
            v.addWidget(l)
        self.vide = texte("", 13, role="tres_discret")
        v.addWidget(self.vide)
        v.addStretch(1)

    def set(self, lignes):
        for i, w in enumerate(self.lignes):
            if i < len(lignes):
                w.set(lignes[i], self.genre)
                w.show()
            else:
                w.hide()
        self.vide.setText("" if lignes else "Rien de notable en ce moment.")
        self.vide.setVisible(not lignes)


class CarteGourmands(Verre):
    """Carte « Gourmands du moment » : top 5 processeur et top 5 mémoire (relu toutes les 5 s quand visible)."""

    def __init__(self, parent=None):
        super().__init__(parent, padding=(24, 18, 24, 14), survol=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        tete = QHBoxLayout()
        tete.setSpacing(8)
        tete.addStretch(1)
        self.resume = Puce("", None)
        tete.addWidget(self.resume)
        v.addLayout(tete)
        self.grille = GrilleSouple(300, 0, 2)
        self.c_cpu = ColonneGourmands("PROCESSEUR", "cpu")
        self.c_ram = ColonneGourmands("MÉMOIRE", "ram")
        self.grille.ajouter(self.c_cpu)
        self.grille.ajouter(self.c_ram)
        v.addWidget(self.grille)
        self.pied = texte("Chargement…", 12, role="tres_discret", retour=True)
        v.addSpacing(4)
        v.addWidget(self.pied)
        self.donnees = None
        from .depliant import rendre_repliable
        rendre_repliable(self, "Gourmands", "eclair")

    def set(self, d):
        self.donnees = d
        cpu = next((x for x in d["cpu"][:1] if x.get("cpu_pct") is not None and x.get("nom")), None)
        ram = next((x for x in d["ram"][:1] if x.get("ram_mo") is not None and x.get("nom")), None)
        self.volet.entete.set_resume("  ·  ".join(x for x in (
            cpu["nom"] if cpu else "", f"{ram['nom']} {F.nombre(ram['ram_mo'], 0)} Mo" if ram else "") if x),
            None, f"{F.nombre(cpu['cpu_pct'], 0)} %" if cpu else "—")
        self.c_cpu.set(d["cpu"])
        self.c_ram.set(d["ram"])
        c = d["cpu_total_pct"]
        self.resume.set(f"Processeur {F.nombre(c, 0)} %" if c is not None else "Processeur —",
                        None if c is None or c < 70 else ("panne" if c >= 90 else "attention"))
        morceaux = []
        if d["nb_processus"] is not None:
            morceaux.append(f"{d['nb_processus']} processus")
        if d["ram_utilisee_mo"] is not None and d["ram_total_mo"]:
            morceaux.append(f"mémoire {F.nombre(d['ram_utilisee_mo'] / 1024, 1)} / {F.nombre(d['ram_total_mo'] / 1024, 1)} Go")
        if d["heure"]:
            morceaux.append(f"mesuré à {F.heure(d['heure'])}")
        self.pied.setText(" · ".join(morceaux) + "  ·  100 % = tous les cœurs pleins ; nom du programme seulement")
        definir_role(self.pied, "tres_discret")

    def erreur(self, message):
        if self.donnees is None:
            self.pied.setText(f"Lecture impossible : {message}")
        else:
            self.pied.setText(f"Dernière lecture impossible ({message}) : valeurs précédentes affichées")


# ---------------------------------------------------------------------------------------------- réseau
def preparer_reseau(d):
    """Réponse normalisée -> structure de dessin de GraphiqueTemps (epoch partout)."""
    pts = [(ep(p["t"]), p["rx_os"], p["tx_os"]) for p in d["points"]]
    pts = [p for p in pts if p[0] is not None]
    pts.sort(key=lambda p: p[0])
    maintenant = ep(d["heure"]) or (pts[-1][0] if pts else 0)
    h = d["h"] or 6
    return {"h": h, "debut": maintenant - h * 3600, "maintenant": maintenant, "ts": [p[0] for p in pts],
            "pts": pts, "pas_s": d["pas_s"] or 60}


def plafond_rond(v):
    """Plafond « rond » de l'axe des débits dans l'unité affichée (ko/s ou Mo/s : 1, 2, 4, 5, 8 × 10^n), pour des
    graduations au quart lisibles ; 10 ko/s au moins."""
    v = max(v, 10 * 1024)
    unite = 1024 ** 2 if v >= 1024 ** 2 else 1024
    x = v / unite
    e = 10 ** math.floor(math.log10(x))
    for k in (1, 2, 4, 5, 8, 10):
        if x <= k * e + 1e-9:
            return 1024 ** 2 if unite == 1024 and k * e > 800 else k * e * unite
    return 10 * e * unite


class CourbeReseau(GraphiqueTemps):
    """Débit descendant (bleu) et montant (rose), même style que la courbe des watts."""
    MARGES = (64, 12, 16, 28)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.vmax = 10 * 1024

    def vue_defaut(self):
        d = self.d
        return (d["debut"], d["maintenant"] + d["h"] * 3600 * 0.04)

    def definir(self, d, garder=False):
        if d is not None:
            vals = [x for p in d["pts"] for x in (p[1], p[2]) if x is not None]
            self.vmax = plafond_rond(max(vals) * 1.1 if vals else 0)
        super().definir(d, garder)

    def ylim_defaut(self):
        return (0.0, float(self.vmax))

    def _peindre(self, e):
        t = theme.courant()
        p = QPainter(self._cible)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = self.d
        if d is None or self.xlim is None:
            self.message_vide(p, t, "Réseau : chargement…")
            p.end()
            return
        if not d["pts"]:
            self.message_vide(p, t, "Courbe en préparation : un point par minute depuis le démarrage du relais.")
            p.end()
            return
        z = self.zone()
        p.setFont(theme.police(11.5, DB))
        for k in range(0, 5):
            v = self.vmax * k / 4
            y = self.Y(v)
            p.setPen(QPen(t["piste"], 1))
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
            p.setPen(t["tres_discret"])
            p.drawText(QRectF(0, y - 9, z.left() - 8, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       debit(v) if k else "0")
        self.dessiner_axe_temps(p, t)
        p.save()
        p.setClipRect(z.adjusted(-2, -2, 2, 2))
        ecarts = sorted(b - a for a, b in zip(d["ts"], d["ts"][1:]))
        pas = ecarts[len(ecarts) // 2] if ecarts else d["pas_s"]      # points regroupés par le relais (24 h : 4 min)
        trou = max(3 * pas, 3 * d["pas_s"], 180)
        for idx, col in ((1, t["bleu"]), (2, t["rose"])):
            morceaux, cour = [], []
            for x in d["pts"]:
                if x[idx] is None or (cour and x[0] - cour[-1][0] > trou):
                    if cour:
                        morceaux.append(cour)
                    cour = [] if x[idx] is None else [x]
                else:
                    cour.append(x)
            if cour:
                morceaux.append(cour)
            for m in morceaux:
                xy = [(self.X(x[0]), self.Y(x[idx])) for x in m]
                if len(xy) == 1:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(col)
                    p.drawEllipse(QPointF(*xy[0]), 2, 2)
                    continue
                ch = QPainterPath()
                ch.moveTo(QPointF(*xy[0]))
                for q in xy[1:]:
                    ch.lineTo(QPointF(*q))
                rempli = QPainterPath(ch)
                rempli.lineTo(QPointF(xy[-1][0], z.bottom()))
                rempli.lineTo(QPointF(xy[0][0], z.bottom()))
                g = QLinearGradient(0, z.top(), 0, z.bottom())
                g.setColorAt(0, alpha(col, .22))
                g.setColorAt(1, alpha(col, 0))
                p.fillPath(rempli, QBrush(g))
                p.setPen(QPen(col, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(ch)
        xm = self.X(d["maintenant"])
        p.setPen(QPen(alpha(t["discret"], .45), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(xm, z.top()), QPointF(xm, z.bottom()))
        p.restore()
        s = self._souris
        pts = d["pts"]
        if s is not None and z.contains(s) and pts:
            tt = self.T(s.x())
            ts = d["ts"]
            i = bisect.bisect_left(ts, tt)
            i = min(range(max(i - 1, 0), min(i + 1, len(ts) - 1) + 1), key=lambda j: abs(ts[j] - tt))
            x0, rx, tx = pts[i]
            x = self.X(x0)
            p.setPen(QPen(alpha(t["discret"], .5), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            for v, col in ((rx, t["bleu"]), (tx, t["rose"])):
                if v is not None:
                    p.setPen(QPen(t["fond"], 2))
                    p.setBrush(col)
                    p.drawEllipse(QPointF(x, self.Y(v)), 4.5, 4.5)
            self.bulle(p, t, x, self.Y(rx or 0), [hm(x0, True), f"↓ reçu {debit(rx)}", f"↑ envoyé {debit(tx)}"],
                       t["bleu"])
        p.end()


class Legende(QWidget):
    """Petit trait de couleur + texte (série de la courbe)."""

    def __init__(self, cle_couleur, txt, parent=None):
        super().__init__(parent)
        self.cle = cle_couleur
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(texte(txt, 12.5, role="discret"))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.courant()[self.cle])
        p.drawRoundedRect(QRectF(0, self.height() / 2 - 2, 11, 4), 2, 2)
        p.end()


class BlocDebit(QWidget):
    def __init__(self, titre, cle_couleur, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        v.addWidget(Legende(cle_couleur, titre))
        self.valeur = texte("—", 26, B, chiffres=True)
        self.sous = texte("", 12.5, role="tres_discret")
        v.addWidget(self.valeur)
        v.addWidget(self.sous)

    def set(self, valeur, sous=""):
        self.valeur.setText(valeur)
        self.sous.setText(sous)


class CarteReseau(Verre):
    """Carte « Réseau » : débit actuel, courbe 1 h / 6 h / 24 h, volumes du jour / 7 j / 30 j."""
    periode_changee = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent, padding=(24, 18, 24, 14), survol=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        tete = QHBoxLayout()
        tete.setSpacing(8)
        tete.addStretch(1)
        self.segments = Segments([x for x, _ in PERIODES], 1, 54, 34)
        self.segments.choisi.connect(lambda i: self.periode_changee.emit(PERIODES[i][1]))
        tete.addWidget(self.segments)
        v.addLayout(tete)
        v.addSpacing(10)
        self.b_rx = BlocDebit("Reçu (descendant)", "bleu")
        self.b_tx = BlocDebit("Envoyé (montant)", "rose")
        self.b_jour = BlocDebit("Aujourd'hui", "violet")
        self.b_sept = BlocDebit("7 derniers jours", "violet")
        haut = GrilleSouple(150, 0, 4)
        for b in (self.b_rx, self.b_tx, self.b_jour, self.b_sept):
            haut.ajouter(b)
        v.addWidget(haut)
        v.addSpacing(8)
        self.courbe = CourbeReseau()
        v.addWidget(self.courbe)
        v.addSpacing(4)
        self.pied = texte("Chargement…", 12, role="tres_discret", retour=True)
        v.addWidget(self.pied)
        self.donnees = None
        from .depliant import rendre_repliable
        rendre_repliable(self, "Réseau", "sites")

    def set(self, d):
        self.donnees = d
        a = d["actuel"]
        self.volet.entete.set_resume(f"reçu  ·  ↑ {debit(a['tx_os'])} envoyé", None, f"↓ {debit(a['rx_os'])}")
        sur = f"moyenne sur {F.nombre(a['sur_s'], 0)} s" if a["sur_s"] else ""
        self.b_rx.set(debit(a["rx_os"]), sur)
        self.b_tx.set(debit(a["tx_os"]), sur)
        j, s = d["jour"], d["sept_jours"]
        self.b_jour.set(F.taille(j["rx_o"] + j["tx_o"]) if j["rx_o"] is not None and j["tx_o"] is not None else "—",
                        f"↓ {F.taille(j['rx_o'])} · ↑ {F.taille(j['tx_o'])}")
        self.b_sept.set(F.taille(s["rx_o"] + s["tx_o"]) if s["rx_o"] is not None and s["tx_o"] is not None else "—",
                        f"↓ {F.taille(s['rx_o'])} · ↑ {F.taille(s['tx_o'])}")
        self.courbe.definir(preparer_reseau(d), garder=True)
        morceaux = []
        ts = [i for i in d["interfaces"] if i["type"] == "tailscale"]
        if ts and ts[0]["jour_rx_o"] is not None:
            morceaux.append(f"dont Tailscale aujourd'hui ↓ {F.taille(ts[0]['jour_rx_o'])} · ↑ {F.taille(ts[0]['jour_tx_o'])}")
        phys = [i["nom"] for i in d["interfaces"] if i["type"] == "physique"]
        if phys:
            morceaux.append("carte" + ("s" if len(phys) > 1 else "") + " : " + ", ".join(phys))
        t30 = d["trente_jours"]
        if d["jours"] and t30["rx_o"] is not None:
            morceaux.append(f"{len(d['jours'])} j comptés : {F.taille(t30['rx_o'] + t30['tx_o'])}")
        self.pied.setText(" · ".join(morceaux) or "—")

    def erreur(self, message):
        if self.donnees is None:
            self.pied.setText(f"Lecture impossible : {message}")
            self.courbe.definir(None)
        else:
            self.pied.setText(f"Dernière lecture impossible ({message}) : valeurs précédentes affichées")
