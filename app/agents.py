"""Onglet « Monitoring » (v0.9.2, J10 lot K, 05/12/2026) : les agents Claude qui travaillent sur le serveur, en toile.

Louis : « vais une vue toile directement dans un onglet monitoring » puis « et à cet endroit-là tu mettras le lien pour
le tableau de bord et ce sera l'unique endroit pour y aller. À noter que l'onglet dans l'appli sera "Monitoring" ».

- Graphe nœuds-liens (Toile) : la session principale (« Claude ») au centre, les agents autour sur des anneaux (en
  cours au plus près, puis en attente, puis les autres), liens fins de lancement, liens « message » en pointillés,
  lots / jalons d'avancement.json en petits nœuds reliés à leurs agents. Couleur par état (vert fini, bleu en cours
  avec léger battement, orange en attente, rouge échec, gris coupé par la limite) prise dans la palette courante.
- Disposition par forces douce : quelques itérations par image (Horloge partagée), GELÉE quand tout est stable
  (désabonnement : coût nul au repos) ; battement des agents en cours sur l'HorlogeLente (15 i/s, seulement leurs
  zones, rien si la page est cachée). Survol = liens du nœud mis en avant ; glisser un nœud = le déplacer (il reste
  où on le pose) ; molette = zoom autour du curseur ; glisser le fond = déplacer ; double-clic sur le fond = recentrer.
- Clic sur un nœud : panneau latéral de verre (carte de l'agent, de la session ou du lot). Filtre « En cours » /
  « 24 h » / « 48 h ».
- GET /v2/agents toutes les 5 s quand l'onglet est visible (minuteur arrêté quand il est caché), réseau dans un fil.
- Bouton « Tableau de bord » (un seul depuis le 22/12/2026 : « Avancement » ouvrait la même page) : SEUL endroit de l'appli qui ouvre le tableau de bord des agents
  (config « tableau_agents », navigateur par défaut ; rien n'est lu par l'appli).
"""
import math
import threading
from datetime import datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import anim, client, config, theme
from .pages import Icone, Page
from .widgets import Bouton, BoutonRond, LabelElide, Puce, Segments, Verre, alpha, definir_role, definir_ton, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
LECTURE_MS = 5000
FILTRES = ("cours", "24", "48")
ETATS = {"en_cours": ("En cours", "transition", "bleu"), "attente": ("En attente", "attention", "orange"),
         "fini": ("Fini", "ok", "vert"), "echec": ("Échec", "panne", "rouge"),
         "limite": ("Coupé par la limite", "arret", "gris")}
ORDRE_ETATS = ("en_cours", "attente", "fini", "echec", "limite")
ANNEAUX = {"en_cours": 135.0, "attente": 200.0}
ANNEAU_AUTRES = 265.0
PAR_ANNEAU = 26                  # au-delà, les agents finis passent sur un anneau plus large
DISTANCE_SOUS_AGENT = 85.0
ECART_SESSIONS = 410.0
CALME_IMAGES = 18                # images de suite sous le seuil de vitesse avant de geler la disposition


# ---------------------------------------------------------------------------------------------- données
def adresse_tableau(conf):
    """Tableau de bord des agents sur le serveur (config « tableau_agents »)."""
    from .adresses import tableau
    base = ((conf or {}).get("tableau_agents") or "").strip()
    if not base or config.est_exemple(base) or base == config.DEFAUTS["tableau_agents"]:
        base = tableau(conf or {})                  # 1.6 : même serveur que le relais
    base = base.split("#")[0]
    if not base.endswith("/"):
        base += "/"
    return base


def _date(iso):
    try:
        return datetime.fromisoformat(str(iso)[:19])
    except (TypeError, ValueError):
        return None


def normaliser(brut):
    """Réponse de /v2/agents rendue sûre (champs absents ou abîmés tolérés)."""
    b = client._d(brut)
    sessions = []
    for s in client._l(b.get("sessions")):
        s = client._d(s)
        if client._s(s.get("id")):
            sessions.append({"id": s["id"], "projet": client._s(s.get("projet")) or "session",
                             "debut": client._s(s.get("debut")), "derniere_activite": client._s(s.get("derniere_activite")),
                             "active": s.get("active") is True, "nb_agents": client._n(s.get("nb_agents")) or 0})
    agents = []
    for a in client._l(b.get("agents")):
        a = client._d(a)
        if not client._s(a.get("id")):
            continue
        actions = []
        for x in client._l(a.get("actions"))[:8]:
            x = client._d(x)
            actions.append({"outil": client._s(x.get("outil")) or "?", "texte": client._s(x.get("texte")) or "",
                            "quand": client._s(x.get("quand"))})
        messages = []
        for x in client._l(a.get("messages"))[-10:]:
            x = client._d(x)
            messages.append({"de": client._s(x.get("de")), "resume": client._s(x.get("resume")),
                             "quand": client._s(x.get("quand"))})
        agents.append({
            "id": a["id"], "session": client._s(a.get("session")), "parent": client._s(a.get("parent")),
            "description": client._s(a.get("description")) or "(sans description)",
            "type": client._s(a.get("type")) or "agent", "etat": a.get("etat") if a.get("etat") in ETATS else "attente",
            "debut": client._s(a.get("debut")), "fin": client._s(a.get("fin")), "duree_s": client._n(a.get("duree_s")),
            "nb_actions": client._n(a.get("nb_actions")), "actions_approx": a.get("actions_approx") is True,
            "actions": actions, "rapport": client._s(a.get("rapport")), "lot": client._s(a.get("lot")),
            "messages": messages})
    liens = []
    for l in client._l(b.get("liens")):
        l = client._d(l)
        if client._s(l.get("de")) and client._s(l.get("vers")) and l.get("genre") in ("lancement", "message"):
            liens.append({"de": l["de"], "vers": l["vers"], "genre": l["genre"], "resume": client._s(l.get("resume")),
                          "quand": client._s(l.get("quand"))})
    lots = [{"id": client._s(x.get("id")), "nom": client._s(x.get("nom")) or "", "etat": client._s(x.get("etat")) or ""}
            for x in map(client._d, client._l(b.get("lots"))) if client._s(x.get("id"))]
    jalons = [{"id": client._s(x.get("id")), "nom": client._s(x.get("nom")) or "", "etat": client._s(x.get("etat")) or ""}
              for x in map(client._d, client._l(b.get("jalons"))) if client._s(x.get("id"))]
    return {"disponible": b.get("disponible") is True, "message": client._s(b.get("message")) or "",
            "heure": client._s(b.get("heure")), "sessions": sessions, "agents": agents, "liens": liens,
            "lots": lots, "jalons": jalons}


def lire_agents(relais, jeton, delai=client.DELAI_S):
    brut, _ = client._requete(relais, jeton, "/v2/agents", delai, quoi="/v2/agents")
    return normaliser(brut)


def filtrer(d, mode, maintenant=None):
    """Agents gardés par le filtre : « cours » (en cours + en attente), « 24 » / « 48 » (actifs dans les X h)."""
    if mode == "cours":
        return [a for a in d["agents"] if a["etat"] in ("en_cours", "attente")]
    heures = 24 if mode == "24" else 48
    limite = (maintenant or datetime.now()) - timedelta(hours=heures)
    garde = []
    for a in d["agents"]:
        t = _date(a["fin"]) or _date(a["debut"])
        if a["etat"] in ("en_cours", "attente") or t is None or t >= limite:
            garde.append(a)
    return garde


def duree_texte(s):
    if s is None:
        return "—"
    s = int(s)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    return f"{s // 3600} h {s % 3600 // 60:02d}"


def nom_lot(ident):
    """« J10 lot K » → « lot K » ; « J10 » reste « J10 »."""
    return ident.split(" ", 1)[1] if " lot " in f" {ident} " and ident.count(" ") >= 2 else ident


# ---------------------------------------------------------------------------------------------- toile
class Noeud:
    __slots__ = ("id", "genre", "x", "y", "vx", "vy", "r", "d", "fixe", "apparition", "centre", "rayon_voulu", "vu")

    def __init__(self, ident, genre, x, y, r, d):
        self.id, self.genre, self.x, self.y, self.r, self.d = ident, genre, x, y, r, d
        self.vx = self.vy = 0.0
        self.fixe = False
        self.apparition = 0.0
        self.centre = None             # id du nœud autour duquel il tourne (session ou agent lanceur)
        self.rayon_voulu = 0.0
        self.vu = True


class Toile(QWidget):
    """Graphe nœuds-liens dessiné à la main ; disposition par forces gelée au repos."""
    choisi = Signal(str)            # id du nœud cliqué ("" : clic sur le fond)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.noeuds = {}
        self.etiquettes = []           # correcteur J10 : [(id, rect)] posées au dernier dessin
        self.liens = []                 # [(de, vers, genre)]
        self.message = "Chargement…"
        self.echelle = 1.0
        self.decalage = QPointF(0, 0)
        self.survol = None
        self._sous_souris = None
        self.selection = None
        self._fort = 0.0                # mise en avant du survol (ressort)
        self._r_fort = anim.Ressort(self, 0.0, 260, 26, quand=self._maj_fort)
        self._appui = None              # (pos écran, id du nœud ou None, décalage au départ)
        self._bouge = False
        self._abonne = False
        self._abonne_lent = False
        self._calme = 0
        self.pas_total = 0              # itérations de disposition faites (tests : gel au repos)
        self.chaleur = 0.0              # refroidissement (comme d3) : les forces décroissent jusqu'à zéro
        self.vue_auto = True            # la vue suit le graphe tant que Louis n'a ni zoomé ni déplacé le fond

    # ------------------------------------------------------------------ données
    def definir(self, d, agents):
        """Reconstruit le graphe pour ces agents (déjà filtrés) ; les nœuds existants gardent leur place."""
        ids_agents = {a["id"] for a in agents}
        sessions = [s for s in d["sessions"] if s["active"] or any(a["session"] == s["id"] for a in agents)]
        lots_cites = {a["lot"] for a in agents if a["lot"]}
        lots = {x["id"]: x for x in d["lots"] + d["jalons"]}
        anciens = self.noeuds
        nouveaux = {}

        def garder(ident, genre, x, y, r, donnees):
            n = anciens.get(ident)
            if n is None or n.genre != genre:
                n = Noeud(ident, genre, x, y, r, donnees)
            else:
                n.d, n.r = donnees, r
            nouveaux[ident] = n
            return n

        for i, s in enumerate(sessions):
            ang = (i - 1) * 2 * math.pi / max(1, len(sessions) - 1) if i else 0.0
            x, y = (0.0, 0.0) if i == 0 else (ECART_SESSIONS * math.cos(ang), ECART_SESSIONS * math.sin(ang) * .62)
            n = garder(s["id"], "session", x, y, 27.0 if i == 0 else 21.0, s)
            if not n.fixe or n.id not in anciens:
                n.x, n.y = (n.x, n.y) if n.id in anciens and n.fixe else (x, y)
            n.fixe = True
        rang = {}
        for a in sorted(agents, key=lambda a: (ORDRE_ETATS.index(a["etat"]), a["debut"] or "")):
            centre = a["parent"] if a["parent"] in ids_agents and a["parent"] != a["id"] else a["session"]
            if centre not in nouveaux and centre not in ids_agents:
                centre = sessions[0]["id"] if sessions else None
            cle = (centre, a["etat"] if a["etat"] in ANNEAUX else "autres")
            k = rang.get(cle, 0)
            rang[cle] = k + 1
            if centre in ids_agents:
                rayon = DISTANCE_SOUS_AGENT
            else:
                rayon = ANNEAUX.get(a["etat"], ANNEAU_AUTRES + 60.0 * (k // PAR_ANNEAU))
            c = nouveaux.get(centre)
            cx, cy = (c.x, c.y) if c is not None else (0.0, 0.0)
            ang = k * 2.39996 + len(cle[1])     # angle d'or : nouveaux nœuds bien répartis
            n = garder(a["id"], "agent", cx + rayon * math.cos(ang), cy + rayon * math.sin(ang),
                       11.0 if a["etat"] == "en_cours" else 9.0, a)
            n.centre, n.rayon_voulu = centre, rayon
        for ident in sorted(lots_cites):
            info = lots.get(ident) or {"id": ident, "nom": ident, "etat": ""}
            mes = [nouveaux[a["id"]] for a in agents if a["lot"] == ident and a["id"] in nouveaux]
            cx = sum(m.x for m in mes) / len(mes) if mes else 0.0
            cy = sum(m.y for m in mes) / len(mes) if mes else 0.0
            k = math.hypot(cx, cy) or 1.0
            garder("lot:" + ident, "lot", cx + cx / k * 70, cy + cy / k * 70, 8.0, info)
        self.noeuds = nouveaux
        liens = []
        for l in d["liens"]:
            de, vers = l["de"], l["vers"]
            if l["genre"] == "lancement" and vers in nouveaux:
                de = nouveaux[vers].centre or de
            if de in nouveaux and vers in nouveaux and de != vers:
                liens.append((de, vers, l["genre"]))
        for a in agents:
            if a["id"] in nouveaux and not any(v == a["id"] and g == "lancement" for _, v, g in liens):
                if nouveaux[a["id"]].centre in nouveaux:
                    liens.append((nouveaux[a["id"]].centre, a["id"], "lancement"))
            if a["lot"] and "lot:" + a["lot"] in nouveaux:
                liens.append(("lot:" + a["lot"], a["id"], "lot"))
        self.liens = liens
        if self.survol not in nouveaux:
            self.survol = None
        if self.selection not in nouveaux:
            self.selection = None
        self.message = "" if nouveaux else (d.get("message") or "Aucun agent à montrer")
        self.reveiller()
        self._regler_battement()
        self.update()

    def vider(self, message):
        self.noeuds, self.liens, self.message = {}, [], message
        self._regler_battement()
        self.update()

    # ------------------------------------------------------------------ disposition par forces
    def reveiller(self, chaleur=1.0):
        """Relance la disposition : `chaleur` = force de départ (1 nouvelles données, 0,35 nœud déplacé)."""
        self._calme = 0
        self.chaleur = max(self.chaleur, chaleur)
        if not self._abonne and self.noeuds:
            self._abonne = True
            anim.Horloge.get().abonner(self._tic)

    def _geler(self):
        if self._abonne:
            self._abonne = False
            anim.Horloge.get().desabonner(self._tic)

    @property
    def gelee(self):
        return not self._abonne

    def pas(self):
        """Une itération ; rend la plus grande vitesse."""
        ns = list(self.noeuds.values())
        mobiles = [n for n in ns if not n.fixe and n is not self._tenu()]
        for n in mobiles:
            fx = fy = 0.0
            if n.genre == "agent" and n.centre in self.noeuds:
                c = self.noeuds[n.centre]
                dx, dy = n.x - c.x, n.y - c.y
                dist = math.hypot(dx, dy) or 0.01
                f = 0.07 * (n.rayon_voulu - dist)
                fx += f * dx / dist
                fy += f * dy / dist
            elif n.genre == "lot":
                for de, vers, g in self.liens:
                    if g == "lot" and de == n.id and vers in self.noeuds:
                        a = self.noeuds[vers]
                        dx, dy = a.x - n.x, a.y - n.y
                        dist = math.hypot(dx, dy) or 0.01
                        f = 0.025 * (dist - 62)
                        fx += f * dx / dist
                        fy += f * dy / dist
            for m in ns:
                if m is n:
                    continue
                dx, dy = n.x - m.x, n.y - m.y
                d2 = dx * dx + dy * dy
                portee = 165.0 if m.genre != "session" else 120.0
                if d2 > portee * portee:
                    continue
                if d2 < 1.0:
                    dx, dy, d2 = 1.0, 0.5, 1.25
                dist = math.sqrt(d2)
                f = (2600.0 if m.genre != "session" else 3000.0) / d2
                fx += f * dx / dist
                fy += f * dy / dist
            n.vx = (n.vx + fx * self.chaleur) * 0.78
            n.vy = (n.vy + fy * self.chaleur) * 0.78
            v = math.hypot(n.vx, n.vy)
            if v > 14.0:
                n.vx, n.vy = n.vx * 14.0 / v, n.vy * 14.0 / v
            n.x += n.vx
            n.y += n.vy
        self.pas_total += 1
        self.chaleur = max(0.0, self.chaleur * 0.985 - 0.0008)
        return max((math.hypot(n.vx, n.vy) for n in mobiles), default=0.0)

    def _tenu(self):
        if self._appui is not None and self._appui[1] is not None and self._bouge:
            return self.noeuds.get(self._appui[1])
        return None

    def _tic(self, dt):
        if not self.isVisible():
            self._geler()
            return
        vmax = 0.0
        for _ in range(max(1, int(round(2 * anim.VITESSE)))):
            vmax = max(vmax, self.pas()) if self.noeuds else 0.0
        appar = False
        pas_appar = dt / (0.45 / anim.VITESSE)
        for n in self.noeuds.values():
            if n.apparition < 1.0:
                n.apparition = min(1.0, n.apparition + pas_appar)
                appar = True
        if self._tenu() is None:
            self.ajuster(0.18)
        self._calme = self._calme + 1 if (vmax < 0.06 or self.chaleur <= 0.0) and not appar and self._tenu() is None else 0
        self.update()
        if self._calme >= CALME_IMAGES:
            self._geler()

    def stabiliser(self, n=400):
        """Disposition finale tout de suite (tests, captures) : n itérations, apparitions finies."""
        for _ in range(n):
            if self.pas() < 0.02 and self.chaleur < 0.05:
                break
        for x in self.noeuds.values():
            x.apparition = 1.0
        self._geler()
        self.ajuster()
        self.update()

    def ajuster(self, k=1.0):
        """Cadrage automatique : tout le graphe dans la toile (échelle 0,35 à 1,1), approché de la part k."""
        if not self.vue_auto or not self.noeuds or self.width() < 50:
            return
        xs = [n.x for n in self.noeuds.values()]
        ys = [n.y for n in self.noeuds.values()]
        x0, x1, y0, y1 = min(xs) - 95, max(xs) + 95, min(ys) - 45, max(ys) + 55
        h = self.height() - 34                      # place de la légende
        e = max(0.35, min(1.1, self.width() / max(1.0, x1 - x0), h / max(1.0, y1 - y0)))
        dec = QPointF(-(x0 + x1) / 2 * e, -(y0 + y1) / 2 * e - 17)
        self.echelle += (e - self.echelle) * k
        self.decalage += (dec - self.decalage) * k

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.gelee:
            self.ajuster()

    # ------------------------------------------------------------------ battement des agents en cours
    def _regler_battement(self):
        veut = self.isVisible() and any(n.genre == "agent" and n.d["etat"] == "en_cours" for n in self.noeuds.values())
        if veut and not self._abonne_lent:
            self._abonne_lent = True
            anim.HorlogeLente.get().abonner(self._tic_lent)
        elif not veut and self._abonne_lent:
            self._abonne_lent = False
            anim.HorlogeLente.get().desabonner(self._tic_lent)

    def _tic_lent(self, dt):
        if not self.isVisible():
            self._regler_battement()
            return
        if self._abonne:                 # la disposition redessine déjà tout
            return
        for n in self.noeuds.values():
            if n.genre == "agent" and n.d["etat"] == "en_cours":
                p = self.ecran(n.x, n.y)
                r = (n.r + 12) * self.echelle + 3
                self.update(int(p.x() - r), int(p.y() - r), int(2 * r) + 1, int(2 * r) + 1)

    def showEvent(self, e):
        super().showEvent(e)
        self._regler_battement()
        if self.noeuds:
            self.reveiller()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._geler()
        self._regler_battement()

    # ------------------------------------------------------------------ repères
    def ecran(self, x, y):
        return QPointF(self.width() / 2 + self.decalage.x() + x * self.echelle,
                       self.height() / 2 + self.decalage.y() + y * self.echelle)

    def monde(self, p):
        return ((p.x() - self.width() / 2 - self.decalage.x()) / self.echelle,
                (p.y() - self.height() / 2 - self.decalage.y()) / self.echelle)

    def noeud_sous(self, p):
        x, y = self.monde(p)
        meilleur, dmin = None, None
        for n in self.noeuds.values():
            d = math.hypot(n.x - x, n.y - y)
            marge = n.r + (16 if n.genre == "lot" else 5) / self.echelle
            if d <= marge and (dmin is None or d < dmin):
                meilleur, dmin = n, d
        return meilleur

    def recentrer(self):
        """Double-clic sur le fond : la vue suit de nouveau le graphe (cadrage automatique)."""
        self.vue_auto = True
        self.echelle = 1.0
        self.decalage = QPointF(0, 0)
        self.ajuster()
        self.update()

    # ------------------------------------------------------------------ souris
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        n = self.noeud_sous(e.position())
        self._appui = (e.position(), n.id if n else None, QPointF(self.decalage))
        self._bouge = False
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        p = e.position()
        if self._appui is not None:
            depart, ident, dec = self._appui
            if not self._bouge and (p - depart).manhattanLength() > 4:
                self._bouge = True
            if self._bouge:
                if ident is not None and ident in self.noeuds:
                    n = self.noeuds[ident]
                    n.x, n.y = self.monde(p)
                    n.vx = n.vy = 0.0
                    n.fixe = True               # posé à la main : reste où on le lâche
                    self.reveiller(0.35)
                else:
                    self.vue_auto = False
                    self.decalage = dec + (p - depart)
                self.update()
            return
        n = self.noeud_sous(p)
        ident = n.id if n else None
        if ident != self._sous_souris:
            self._sous_souris = ident
            if ident:                        # le nœud quitté reste mis en avant le temps du fondu
                self.survol = ident
            self._r_fort.vers(1.0 if ident else 0.0)
            self.setCursor(Qt.CursorShape.PointingHandCursor if ident else Qt.CursorShape.ArrowCursor)
            self.setToolTip(self._bulle(n) if n else "")
            self.update()

    def mouseReleaseEvent(self, e):
        if self._appui is None:
            return
        _, ident, _ = self._appui
        bouge = self._bouge
        self._appui = None
        self._bouge = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if not bouge:
            self.selection = ident
            self.choisi.emit(ident or "")
            self.update()

    def mouseDoubleClickEvent(self, e):
        if self.noeud_sous(e.position()) is None:
            self.recentrer()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._sous_souris = None
        self._r_fort.vers(0.0)

    def wheelEvent(self, e):
        self.vue_auto = False
        avant = self.monde(e.position())
        f = 1.0015 ** e.angleDelta().y()
        self.echelle = max(0.35, min(2.6, self.echelle * f))
        apres = self.ecran(*avant)
        self.decalage += e.position() - apres
        self.update()
        e.accept()

    def _maj_fort(self, v):
        self._fort = v
        if v <= 0.001 and self._r_fort.cible == 0.0:
            self.survol = None
        self.update()

    def _bulle(self, n):
        if n.genre == "agent":
            return f"{n.d['description']} · {ETATS[n.d['etat']][0]}"
        if n.genre == "session":
            return f"Claude · session {n.d['projet']}"
        return n.d.get("nom") or n.id

    # ------------------------------------------------------------------ dessin
    def couleur_etat(self, etat):
        return theme.courant()[ETATS.get(etat, ETATS["attente"])[2]]

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.noeuds:
            p.setPen(t["discret"])
            p.setFont(theme.police(14))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            p.end()
            return
        h = self.survol
        fort = self._fort if h else 0.0
        voisins = {h} if h else set()
        if h:
            for de, vers, _ in self.liens:
                if de == h or vers == h:
                    voisins.update((de, vers))
        # liens
        for de, vers, genre in self.liens:
            a, b = self.noeuds.get(de), self.noeuds.get(vers)
            if a is None or b is None:
                continue
            pa, pb = self.ecran(a.x, a.y), self.ecran(b.x, b.y)
            touche = h is not None and (de == h or vers == h)
            k = min(a.apparition, b.apparition)
            if genre == "message":
                q = QColor(t["rose"])
                base, larg, style = .55, 1.3, Qt.PenStyle.DashLine
            elif genre == "lot":
                q = QColor(t["violet_etat"])
                base, larg, style = .38, 1.0, Qt.PenStyle.DotLine
            else:
                q = QColor(t["texte"])
                base, larg, style = .20, 1.0, Qt.PenStyle.SolidLine
            a_final = base + (min(1.0, base * 2.4) - base) * fort if touche else base * (1 - .6 * fort)
            q.setAlphaF(max(0.0, min(1.0, a_final * k)))
            stylo = QPen(q, larg + (1.0 * fort if touche else 0.0))
            stylo.setStyle(style)
            p.setPen(stylo)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if genre == "message":            # arc léger : se distingue du lien de lancement
                milieu = (pa + pb) / 2
                dx, dy = pb.x() - pa.x(), pb.y() - pa.y()
                lg = math.hypot(dx, dy) or 1.0
                ctrl = milieu + QPointF(-dy / lg, dx / lg) * min(40.0, lg * .18)
                chemin = QPainterPath(pa)
                chemin.quadTo(ctrl, pb)
                p.drawPath(chemin)
            else:
                p.drawLine(pa, pb)
        # nœuds
        battement = (math.sin(anim.phase() * 2 * math.pi / (1.6 / anim.VITESSE)) + 1) / 2
        fm_police = theme.police(11, DB)
        p.setFont(fm_police)
        fm = QFontMetricsF(fm_police)
        candidats, obstacles = [], []      # correcteur J10 : étiquettes posées après les nœuds, sans chevauchement
        for n in sorted(self.noeuds.values(), key=lambda n: {"lot": 0, "agent": 1, "session": 2}[n.genre]):
            c = self.ecran(n.x, n.y)
            k = n.apparition
            eteint = h is not None and n.id not in voisins
            opac = (1 - .55 * fort) if eteint else 1.0
            p.setOpacity(max(0.0, min(1.0, opac * (0.25 + .75 * k))))
            mini = 19.0 if n.genre == "session" else 6.5      # lisible même à petite échelle
            r = max(mini, n.r * self.echelle) * (0.55 + .45 * k)
            if n.genre == "session":
                self._dessiner_session(p, t, n, c, r)
                obstacles.append(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r))
                lib = n.d["projet"] + ("" if n.d["active"] else " · au repos")
                candidats.append((1, n.id, lib, c, r + 4, p.opacity(), t["discret"]))
            elif n.genre == "lot":
                obstacles.append(self._dessiner_lot(p, t, n, c, fm))
            else:
                coul = self.couleur_etat(n.d["etat"])
                if n.d["etat"] == "en_cours":
                    onde = QColor(coul)
                    onde.setAlphaF(.42 * (1 - battement))
                    p.setPen(QPen(onde, 1.6))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    rr = r + (3 + 8 * battement) * self.echelle
                    p.drawEllipse(c, rr, rr)
                g = QRadialGradient(c - QPointF(r * .35, r * .4), r * 1.5)
                g.setColorAt(0, coul.lighter(135))
                g.setColorAt(1, coul)
                p.setBrush(QBrush(g))
                p.setPen(QPen(alpha(t["lisere_haut"], .9), 1.2))
                p.drawEllipse(c, r, r)
                if n.id == self.selection:
                    p.setPen(QPen(t["bleu"], 2.0))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(c, r + 5, r + 5)
                obstacles.append(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r))
                proche = n.id in voisins or n.id == self.selection
                if self.echelle >= .55 or proche:
                    lib = fm.elidedText(n.d["description"], Qt.TextElideMode.ElideRight, 150)
                    rang = 0 if proche else {"en_cours": 2, "attente": 3, "limite": 4, "echec": 4}.get(n.d["etat"], 5)
                    candidats.append((rang, n.id, lib, c, r + 3, p.opacity(), t["texte"] if proche else t["discret"]))
        self._poser_etiquettes(p, fm, candidats, obstacles)
        p.setOpacity(1.0)
        self._legende(p, t)
        p.end()

    def _poser_etiquettes(self, p, fm, candidats, obstacles):
        """Correcteur J10 : étiquettes par ordre d'importance (choisi / survolé, sessions, en cours, en attente,
        échec, fini) ; chacune essaie sous, au-dessus, à droite puis à gauche de son nœud, ramenée DANS le cadre
        (marge 6 px, au-dessus de la légende) ; celle qui chevaucherait une étiquette déjà posée, une pilule de lot ou
        un autre nœud est masquée (sauf le nœud choisi / survolé, toujours écrit). self.etiquettes : [(id, rect)]."""
        p.setFont(theme.police(11, DB))
        haut = fm.height()
        cadre = QRectF(6, 6, max(0.0, self.width() - 12), max(0.0, self.height() - 12 - 22))
        poses = []
        self.etiquettes = []
        for rang, ident, lib, c, d, opac, coul in sorted(candidats, key=lambda x: x[0]):
            w = fm.horizontalAdvance(lib) + 6
            essais = [QRectF(c.x() - w / 2, c.y() + d, w, haut), QRectF(c.x() - w / 2, c.y() - d - haut, w, haut),
                      QRectF(c.x() + d + 2, c.y() - haut / 2, w, haut), QRectF(c.x() - d - 2 - w, c.y() - haut / 2, w, haut)]
            choisi = None
            for rect in essais:
                rect = self._dans_cadre(rect, cadre)
                autres = [o for o in obstacles if not o.contains(c)]          # son propre nœud ne gêne pas
                if not any(rect.intersects(o) for o in poses) and not any(rect.intersects(o) for o in autres):
                    choisi = rect
                    break
            if choisi is None:
                if rang != 0:
                    continue                    # masquée : moins importante qu'une étiquette déjà posée
                choisi = self._dans_cadre(essais[0], cadre)
            poses.append(choisi)
            self.etiquettes.append((ident, choisi))
            p.setOpacity(opac)
            p.setPen(coul)
            p.drawText(choisi, Qt.AlignmentFlag.AlignCenter, lib)

    @staticmethod
    def _dans_cadre(rect, cadre):
        r = QRectF(rect)
        if r.width() > cadre.width():
            r.setWidth(cadre.width())
        if r.left() < cadre.left():
            r.moveLeft(cadre.left())
        if r.right() > cadre.right():
            r.moveRight(cadre.right())
        if r.top() < cadre.top():
            r.moveTop(cadre.top())
        if r.bottom() > cadre.bottom():
            r.moveBottom(cadre.bottom())
        return r

    def _dessiner_session(self, p, t, n, c, r):
        lueur = QRadialGradient(c, r * 2.2)
        lueur.setColorAt(0, alpha(t["bleu_vif"], .35))
        lueur.setColorAt(1, alpha(t["bleu_vif"], 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(lueur))
        p.drawEllipse(c, r * 2.2, r * 2.2)
        g = QRadialGradient(c - QPointF(r * .3, r * .4), r * 1.6)
        g.setColorAt(0, QColor(t["degrade"]).lighter(125))
        g.setColorAt(1, t["violet"])
        p.setBrush(QBrush(g))
        p.setPen(QPen(alpha(t["lisere_haut"], .9), 1.4))
        p.drawEllipse(c, r, r)
        if n.id == self.selection:
            p.setPen(QPen(t["bleu"], 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, r + 5, r + 5)
        p.setPen(t["texte_sur_bleu"])
        f = theme.police(max(9.5, min(12.5, r * .46)), B)
        p.setFont(f)
        p.drawText(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, "Claude")
        p.setFont(theme.police(11, DB))         # son étiquette (projet) : posée par _poser_etiquettes

    def _dessiner_lot(self, p, t, n, c, fm):
        lib = nom_lot(n.d.get("id") or n.id[4:])
        lw = fm.horizontalAdvance(lib) + 16
        rect = QRectF(c.x() - lw / 2, c.y() - 10, lw, 20)
        p.setPen(QPen(alpha(t["violet_etat"], .75), 1.1))
        p.setBrush(alpha(t["violet_etat"], .16))
        p.drawRoundedRect(rect, 10, 10)
        if n.id == self.selection:
            p.setPen(QPen(t["bleu"], 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 13, 13)
        p.setPen(t["texte"])
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, lib)
        return rect

    def _legende(self, p, t):
        f = theme.police(11)
        p.setFont(f)
        fm = QFontMetricsF(f)
        x, y = 14.0, self.height() - 14.0
        for etat in ORDRE_ETATS:
            lib, _, cle = ETATS[etat]
            lib = "Limite" if etat == "limite" else lib
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t[cle])
            p.drawEllipse(QPointF(x + 5, y - 4), 4.5, 4.5)
            p.setPen(t["discret"])
            p.drawText(QPointF(x + 14, y), lib)
            x += 14 + fm.horizontalAdvance(lib) + 14
        p.setPen(QPen(alpha(t["rose"], .7), 1.3, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x, y - 4), QPointF(x + 22, y - 4))
        p.setPen(t["discret"])
        p.drawText(QPointF(x + 28, y), "message")


# ---------------------------------------------------------------------------------------------- panneau latéral
class Panneau(Verre):
    """Carte du nœud choisi (agent, session ou lot), à droite de la toile."""
    ferme = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, padding=(18, 14, 16, 14), survol=False)
        self.setFixedWidth(320)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        tete = QHBoxLayout()
        tete.setSpacing(8)
        self.titre = texte("", 15.5, B, retour=True)
        self.titre.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.b_fermer = BoutonRond("croix", 30, "Fermer")
        self.b_fermer.clicked.connect(self.ferme.emit)
        tete.addWidget(self.titre, 1)
        tete.addWidget(self.b_fermer, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(tete)
        self.puce = Puce("", None)
        v.addWidget(self.puce)
        # contenu dans une zone défilante transparente : la carte tient dans une petite fenêtre (1000 × 700)
        self.defile = QScrollArea()
        self.defile.setWidgetResizable(True)
        self.defile.setFrameShape(QFrame.Shape.NoFrame)
        self.defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.defile.viewport().setAutoFillBackground(False)
        interieur = QWidget()
        interieur.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        vi = QVBoxLayout(interieur)
        vi.setContentsMargins(0, 0, 4, 0)
        vi.setSpacing(5)
        self.v_corps = QVBoxLayout()
        self.v_corps.setSpacing(5)
        vi.addLayout(self.v_corps)
        vi.addStretch(1)
        self.defile.setWidget(interieur)
        v.addWidget(self.defile, 1)
        self._widgets = []
        self.ident = None
        self._signature = None

    def _ligne(self, gauche, droite=None, role=None, px=12.5, poids=QFont.Weight.Normal):
        if droite is None:
            w = LabelElide(gauche)
            w.setFont(theme.police(px, poids))
            definir_role(w, role)
        else:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            g = texte(gauche, px, role="discret")
            g.setFixedWidth(84)
            dr = LabelElide(droite)
            dr.setFont(theme.police(px, DB))
            h.addWidget(g)
            h.addWidget(dr, 1)
        self.v_corps.addWidget(w)
        self._widgets.append(w)
        return w

    def _titre_section(self, t):
        self.v_corps.addSpacing(6)
        w = texte(t.upper(), 11, DB, role="discret", espacement=1.2)
        self.v_corps.addWidget(w)
        self._widgets.append(w)

    def _vider(self):
        while self.v_corps.count():
            it = self.v_corps.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._widgets = []

    def montrer(self, noeud, d):
        """Remplit la carte (rien n'est refait si les données affichées n'ont pas changé)."""
        signature = (noeud.id, repr(noeud.d))
        if signature == self._signature:
            return
        self._signature = signature
        self.ident = noeud.id
        self.setUpdatesEnabled(False)
        self._vider()
        if noeud.genre == "agent":
            a = noeud.d
            self.titre.setText(a["description"])
            lib, ton, _ = ETATS[a["etat"]]
            self.puce.set(lib, ton)
            self._ligne("Type", a["type"])
            self._ligne("Identifiant", a["id"])
            debut = _date(a["debut"])
            self._ligne("Début", debut.strftime("%d/%m %H:%M") if debut else "—")
            fin = _date(a["fin"])
            if fin:
                self._ligne("Fin", fin.strftime("%d/%m %H:%M"))
            self._ligne("Durée", duree_texte(a["duree_s"]))
            nb = a["nb_actions"]
            self._ligne("Actions", "—" if nb is None else (f"au moins {nb}" if a["actions_approx"] else str(nb)))
            if a["lot"]:
                self._ligne("Lot", a["lot"])
            if a["rapport"]:
                r = _date(a["rapport"])
                self._ligne("Rapport", f"rendu à {r:%H:%M}" if r else "rendu")
            self._titre_section("Dernières actions")
            if not a["actions"]:
                self._ligne("Aucune action lue", role="discret")
            for x in a["actions"]:
                q = _date(x["quand"])
                txt = x["texte"] if x["outil"] in ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit") or not x["texte"] \
                    else f"{x['outil']} : {x['texte']}"
                txt = txt or x["outil"]
                self._ligne(f"{q:%H:%M}  {txt}" if q else txt, px=12)
            self._titre_section("Messages reçus")
            if not a["messages"]:
                self._ligne("Aucun message", role="discret")
            for m in a["messages"][::-1][:6]:
                q = _date(m["quand"])
                de = "Claude" if m["de"] == a["session"] else (m["de"] or "?")
                self._ligne(f"{q:%H:%M} · {de}" if q else de, role="discret", px=11.5)
                self._ligne(m["resume"] or "(résumé masqué)", px=12)
        elif noeud.genre == "session":
            s = noeud.d
            self.titre.setText("Claude · session principale")
            self.puce.set(*(("Active", "transition") if s["active"] else ("Au repos", "arret")))
            self._ligne("Projet", s["projet"])
            self._ligne("Session", s["id"])
            debut = _date(s["debut"])
            self._ligne("Début", debut.strftime("%d/%m %H:%M") if debut else "—")
            der = _date(s["derniere_activite"])
            self._ligne("Activité", der.strftime("%d/%m %H:%M") if der else "—")
            mes = [a for a in d["agents"] if a["session"] == s["id"]]
            self._ligne("Agents", f"{len(mes)} (dont {sum(a['etat'] == 'en_cours' for a in mes)} en cours)")
        else:
            l = noeud.d
            self.titre.setText(l.get("nom") or noeud.id[4:])
            self.puce.set(l.get("etat") or "lot", "info")
            self._titre_section("Agents de ce lot")
            for a in d["agents"]:
                if a["lot"] == noeud.id[4:]:
                    self._ligne(f"{ETATS[a['etat']][0]} · {a['description']}", px=12)
        self.setUpdatesEnabled(True)


# ---------------------------------------------------------------------------------------------- page
class PageAgents(Page):
    titre = "Monitoring"
    sous_titre = "Les agents Claude qui travaillent sur le serveur"
    _recu = Signal(object, str)

    def __init__(self, connexion=None, conf=None, parent=None):
        super().__init__(parent)
        self.cnx = connexion
        self.conf = conf if conf is not None else {}
        self.filtre = "24"
        self.donnees = None
        self._signature = None
        self._en_cours = False
        self._demande = 0
        self.lectures = 0                  # appels réseau lancés (tests : aucun quand la page est cachée)
        # en-tête : résumé, filtre, lien vers le tableau de bord
        self.c_tete = Verre(padding=(22, 14, 22, 14), survol=False)
        vt = QVBoxLayout(self.c_tete)
        vt.setContentsMargins(0, 0, 0, 0)
        vt.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(Icone("toile", 34))
        self.info = LabelElide("Chargement…")
        self.info.setFont(theme.police(12.5))
        definir_role(self.info, "discret")
        h.addWidget(self.info, 1)
        self.b_tableau = Bouton("Tableau de bord", "fantome", "lien", petit=True)
        self.b_tableau.setToolTip("Ouvre le tableau de bord (agents et avancement) dans le navigateur")
        self.b_tableau.clicked.connect(lambda: self.ouvrir())
        h.addWidget(self.b_tableau)
        vt.addLayout(h)
        h2 = QHBoxLayout()
        h2.setSpacing(10)
        self.seg = Segments(["En cours", "24 h", "48 h"], 1, 84, 34)
        self.seg.choisi.connect(self._filtre)
        self.l_aide = texte("Molette : zoom · glisser : déplacer · clic : détails", 11.5, role="tres_discret")
        h2.addWidget(self.seg)
        h2.addStretch(1)
        h2.addWidget(self.l_aide)
        vt.addLayout(h2)
        self.colonne.addWidget(self.c_tete)
        # toile + panneau latéral
        self.c_toile = Verre(padding=(6, 6, 6, 6), survol=False)
        self.c_toile.setMinimumHeight(380)
        hc = QHBoxLayout(self.c_toile)
        hc.setContentsMargins(0, 0, 0, 0)
        hc.setSpacing(6)
        self.toile = Toile()
        self.toile.choisi.connect(self._choisi)
        self.panneau = Panneau()
        self.panneau.ferme.connect(self.fermer_panneau)
        self.panneau.hide()
        hc.addWidget(self.toile, 1)
        hc.addWidget(self.panneau)
        self.colonne.addWidget(self.c_toile, 1)
        self._recu.connect(self._afficher)
        self.minuteur = QTimer(self)
        self.minuteur.setInterval(LECTURE_MS)
        self.minuteur.timeout.connect(self._tic_lecture)

    def cartes(self):
        return [self.c_tete, self.c_toile]

    def _connexion(self):
        return self.cnx or getattr(self.gestion, "cnx", None)

    def ouvrir(self):
        """Seul endroit de l'appli qui ouvre le tableau de bord des agents (navigateur par défaut)."""
        QDesktopServices.openUrl(QUrl(adresse_tableau(self.conf)))

    # ------------------------------------------------------------------ lecture (seulement page visible)
    def showEvent(self, e):
        super().showEvent(e)
        self.minuteur.start()
        QTimer.singleShot(0, lambda: self._charger_apres_transition(0))

    def hideEvent(self, e):
        super().hideEvent(e)
        self.minuteur.stop()

    def _tic_lecture(self):
        if not self.isVisible():
            self.minuteur.stop()
            return
        self.charger()

    def _charger_apres_transition(self, n):
        if not self.isVisible():
            return
        t = getattr(self.parentWidget(), "_profondeur", None)
        try:
            occupe = t is not None and t.en_cours
        except RuntimeError:
            occupe = False
        if occupe and n < 20:
            QTimer.singleShot(50, lambda: self._charger_apres_transition(n + 1))
            return
        self.charger()

    def charger(self):
        cnx = self._connexion()
        if not self.isVisible() or cnx is None or not getattr(cnx, "relais", "") or self._en_cours:
            return
        self._en_cours = True
        self._demande += 1
        self.lectures += 1
        num, relais, jeton = self._demande, cnx.relais, cnx.jeton

        def travail():
            try:
                self._recu.emit((num, lire_agents(relais, jeton)), "")
            except client.ErreurRelais as ex:
                msg = ("Relais pas encore à jour : la route /v2/agents n'existe pas encore."
                       if ex.genre == "introuvable" else ex.message)
                self._recu.emit((num, None), msg)
            except Exception as ex:  # noqa: BLE001
                self._recu.emit((num, None), f"Erreur inattendue : {type(ex).__name__}")
        threading.Thread(target=travail, daemon=True).start()

    def _afficher(self, paquet, erreur):
        num, d = paquet
        self._en_cours = False
        if num != self._demande:
            return
        if d is None:
            self.info.setText(erreur)
            definir_ton(self.info, "panne")
            if self.donnees is None:
                self.toile.vider(erreur)
            return
        definir_ton(self.info, None)
        self.poser(d)

    # ------------------------------------------------------------------ affichage
    def poser(self, d):
        """Données reçues (normalisées) : résumé, graphe (refait seulement si changé), panneau."""
        self.donnees = d
        n = len(d["agents"])
        actifs = sum(a["etat"] == "en_cours" for a in d["agents"])
        heure = _date(d["heure"])
        if not d["disponible"]:
            self.info.setText(d["message"] or "Journaux d'agents introuvables")
        else:
            self.info.setText(f"{n} agent{'s' if n > 1 else ''} sur 48 h · {actifs} en cours"
                              f" · {len(d['sessions'])} session{'s' if len(d['sessions']) > 1 else ''}"
                              f" · mis à jour à {heure:%H:%M:%S}" if heure else "")
        self._refaire()

    def _refaire(self):
        d = self.donnees
        if d is None:
            return
        agents = filtrer(d, self.filtre)
        signature = (self.filtre, repr(agents), repr(d["sessions"]), repr(d["liens"]), repr(d["lots"]))
        if signature != self._signature:
            self._signature = signature
            if not d["disponible"]:
                self.toile.vider(d["message"] or "Journaux d'agents introuvables")
            else:
                self.toile.definir(d, agents)
                if not agents and self.filtre == "cours":
                    self.toile.message = "Aucun agent en cours en ce moment"
        ident = self.panneau.ident if self.panneau.isVisible() else None
        if ident:
            noeud = self.toile.noeuds.get(ident)
            if noeud is None:
                self.fermer_panneau()
            else:
                self.panneau.montrer(noeud, d)

    def _filtre(self, i):
        self.filtre = FILTRES[i]
        self._refaire()

    def _choisi(self, ident):
        noeud = self.toile.noeuds.get(ident) if ident else None
        if noeud is None:
            self.fermer_panneau()
            return
        self.panneau._signature = None
        self.panneau.montrer(noeud, self.donnees or {"agents": []})
        if not self.panneau.isVisible():
            self.panneau.show()
            from .widgets import apparaitre
            apparaitre([self.panneau], 0, 0, anim.duree_ms(450))

    def fermer_panneau(self):
        self.panneau.hide()
        self.panneau.ident = None
        self.toile.selection = None
        self.toile.update()

    def rafraichir_theme(self):
        super().rafraichir_theme()
        self.panneau._signature = None
        if self.panneau.isVisible() and self.panneau.ident in self.toile.noeuds:
            self.panneau.montrer(self.toile.noeuds[self.panneau.ident], self.donnees or {"agents": []})
        self.toile.update()
