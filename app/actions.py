"""Actions On / Off / Relancer (contrat v2 § 5.2) : confirmation, envoi de l'ordre, suivi jusqu'au résultat.

Cycle d'un ordre vu par l'appli :
  envoi   : POST /v2/action parti (réponse attendue)
  attente : 202 reçu, l'ordre est dans actions_en_cours, aucun gardien ne l'a encore pris
  pris    : un gardien l'exécute (pastille du site « gardien », violette, ou champ facultatif etape = "pris")
  fini    : l'ordre est dans dernieres_actions (ok / message / durée), affiché 40 s puis rangé
  erreur  : le relais a refusé l'ordre (400 / 401 / 403 / 409) ou n'a pas répondu
Le relais ne fait que transmettre : c'est le gardien de la cible qui exécute (contrat v2, « Ordres »).
"""
import threading
import time

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import client, formats as F, icones, theme
from .widgets import (DOUX, REBOND, Bouton, LabelElide, Pastille, Verre, alpha, anim_valeur, apparaitre, definir_ton,
                      etiquette, melange, texte)

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
GARDER_FINI_S = 40
ABANDON_MARGE_S = 150     # B4 : suivi abandonné après duree_max_s + 150 s sans résultat (« résultat inconnu »)
DUREE_MAX_DEFAUT_S = 180  # ordre vu ailleurs (duree_max_s inconnue) : la plus longue du contrat (relancer un site)

VERBE = {"on": "Allumer", "off": "Éteindre", "relancer": "Relancer"}
NOM_SENS = {"on": "Allumage", "off": "Arrêt", "relancer": "Relance", "vert": "Mise au vert"}   # vert : J10 lot E
ICONE_SENS = {"on": "power", "off": "power", "relancer": "rafraichir"}


class Connexion:
    """Adresse du relais et jeton, partagés par la fenêtre, les pages et les actions."""

    def __init__(self, relais="", jeton=""):
        self.relais, self.jeton = relais, jeton


class Suivi:
    def __init__(self, cible, sens, nom):
        self.cible, self.sens, self.nom = cible, sens, nom
        self.etape = "envoi"
        self.id_action = None
        self.depart = time.monotonic()
        self.fin = None
        self.ok = None
        self.message = ""
        self.duree_s = None
        self.duree_max = None      # duree_max_s de la réponse 202 (B4)
        self.externe = False       # ordre vu dans actions_en_cours mais pas lancé depuis cette fenêtre

    @property
    def actif(self):
        return self.etape in ("envoi", "attente", "pris")

    def ecoule(self):
        return int((self.fin or time.monotonic()) - self.depart)


class GestionActions(QObject):
    """Envoie les ordres et suit leur avancement à partir de /v2/etat (actions_en_cours, dernieres_actions)."""
    change = Signal(str)                 # cible
    _reponse = Signal(str, object, str, str)

    def __init__(self, connexion, parent=None):
        super().__init__(parent)
        self.cnx = connexion
        self.suivis = {}                 # cible -> Suivi
        self._reponse.connect(self._fin_envoi)
        self._t_abandon = QTimer(self)    # B4 : tourne même si le relais ne répond plus (maj_etat n'arrive plus)
        self._t_abandon.timeout.connect(self.abandonner_trop_longs)
        self._t_abandon.start(5000)

    def abandonner_trop_longs(self, maintenant=None):
        """B4 : un ordre sans résultat après duree_max_s + 150 s n'est plus suivi : « résultat inconnu », boutons
        libérés (le relais, lui, marque l'ordre en échec après duree_max_s + 120 s)."""
        maintenant = time.monotonic() if maintenant is None else maintenant
        for cible, s in list(self.suivis.items()):
            limite = (s.duree_max or DUREE_MAX_DEFAUT_S) + ABANDON_MARGE_S
            if s.actif and maintenant - s.depart > limite:
                s.etape, s.ok, s.fin = "erreur", None, maintenant
                s.message = (f"Résultat inconnu : pas de réponse du gardien après {int(limite)} s. "
                             "Regarde l'état du site avant de relancer.")
                self.change.emit(cible)

    def en_cours(self):
        return any(s.actif for s in self.suivis.values())

    def suivi(self, cible):
        return self.suivis.get(cible)

    def envoyer(self, cible, sens, nom):
        s = Suivi(cible, sens, nom)
        self.suivis[cible] = s
        self.change.emit(cible)
        relais, jeton = self.cnx.relais, self.cnx.jeton

        def travail():
            try:
                rep = client.envoyer_action(relais, jeton, cible, sens)
                self._reponse.emit(cible, rep, "", "")
            except client.ErreurRelais as e:
                self._reponse.emit(cible, None, e.genre, e.message)
            except Exception as e:  # noqa: BLE001 jamais de plantage pour une réponse bizarre
                self._reponse.emit(cible, None, "format", f"Erreur inattendue : {type(e).__name__}")

        threading.Thread(target=travail, daemon=True).start()
        return s

    def _fin_envoi(self, cible, rep, genre, message):
        s = self.suivis.get(cible)
        if s is None or s.etape != "envoi":
            return
        if rep is None:
            s.etape, s.ok, s.fin = "erreur", False, time.monotonic()
            s.message = {"occupe": "Déjà en cours : " + message, "refus": "Refusé : " + message}.get(genre, message)
        else:
            s.etape, s.id_action, s.duree_max = "attente", rep["id_action"], rep.get("duree_max_s")
        self.change.emit(cible)

    def maj_etat(self, etat):
        """Fait avancer les suivis d'après le nouvel état ; adopte les ordres lancés ailleurs."""
        en_cours = etat.get("actions_en_cours") or {}
        finies = {a["id_action"]: a for a in etat.get("dernieres_actions") or [] if a.get("id_action")}
        sites = {x["id"]: x for x in etat.get("sites", [])}
        noms = {x["id"]: x["nom"] for x in etat.get("sites", [])}
        maintenant = time.monotonic()
        self.abandonner_trop_longs(maintenant)
        for cible, a in en_cours.items():
            s = self.suivis.get(cible)
            if s is None or (not s.actif and s.id_action != a.get("id_action")):
                s = Suivi(cible, a.get("sens") or "relancer", noms.get(cible, cible))
                s.id_action, s.etape, s.externe = a.get("id_action"), "attente", True
                debut = F.secondes_depuis(a.get("debut"), F.iso(etat.get("heure")))
                if debut is not None:
                    s.depart = maintenant - debut
                self.suivis[cible] = s
                self.change.emit(cible)
        for cible, s in list(self.suivis.items()):
            avant = (s.etape, s.ok)
            if s.etape in ("attente", "pris"):
                fini = finies.get(s.id_action)
                if fini is not None:
                    s.etape, s.ok, s.message, s.duree_s = "fini", bool(fini["ok"]), fini["message"], fini["duree_s"]
                    s.fin = maintenant
                elif cible in en_cours and en_cours[cible].get("id_action") == s.id_action:
                    a = en_cours[cible]
                    pastille = client.etat_pastille((sites.get(cible) or {}).get("pastille"))   # B1 (v1)
                    if a.get("etape") == "pris" or pastille == "gardien":      # E1, sinon pastille violette
                        s.etape = "pris"
                elif s.id_action and s.id_action not in finies and cible not in en_cours and s.externe:
                    del self.suivis[cible]          # ordre d'ailleurs disparu sans résultat lisible : on l'oublie
                    self.change.emit(cible)
                    continue
            elif s.etape in ("fini", "erreur") and s.fin and maintenant - s.fin > GARDER_FINI_S:
                del self.suivis[cible]
                self.change.emit(cible)
                continue
            if (s.etape, s.ok) != avant:
                self.change.emit(cible)


# ---------------------------------------------------------------------------------------------- suivi visuel
def texte_long(px, role=None):
    """Message d'ordre lisible en entier (correcteur J2 B2) : retour à la ligne, largeur prise sur la place libre."""
    lab = texte("", px, role=role, retour=True)
    lab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    lab.setMinimumWidth(40)   # comme LabelElide : la grille des sites garde la même largeur mini
    lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return lab


def texte_suivi(s):
    n = s.ecoule()
    if s.etape == "envoi":
        return "Envoi de l'ordre…"
    if s.etape == "attente":
        return f"En attente du gardien · {n} s"
    if s.etape == "pris":
        return f"Pris par le gardien · {NOM_SENS.get(s.sens, s.sens).lower()} en cours · {n} s"
    if s.etape == "fini":
        d = f" · {s.duree_s} s" if s.duree_s is not None else ""   # B7 : jamais « … PC) (0 s) »
        return ("Fini : " if s.ok else "Échec : ") + (s.message or ("réussi" if s.ok else "sans détail")) + d
    return s.message or "Ordre refusé"


class Etapes(QWidget):
    """Trois étapes reliées : Envoyé → Pris par le gardien → Fini (point courant qui respire)."""
    NOMS = ("Envoyé", "Gardien", "Fini")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(190, 34)
        self.etape = "envoi"
        self.ok = None
        self._souffle = 0.0
        self._t = QTimer(self)
        self._t.timeout.connect(self._tic)
        self._t.start(60)

    def _tic(self):
        if self.isVisible() and self.etape in ("envoi", "attente", "pris"):
            self._souffle = (self._souffle + 0.06) % 1.0
            self.update()

    def set(self, etape, ok):
        self.etape, self.ok = etape, ok
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        idx = {"envoi": 0, "attente": 0, "pris": 1, "fini": 2, "erreur": 0}[self.etape]
        fini = self.etape in ("fini", "erreur")
        if self.etape == "erreur" or (self.etape == "fini" and not self.ok):
            coul = t["rouge"]
        elif self.etape == "fini":
            coul = t["vert"]
        elif self.etape == "pris":
            coul = t["violet_etat"]
        else:
            coul = t["bleu"]
        xs = [30, 95, 160]
        y = 10
        p.setPen(QPen(t["piste"], 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(xs[0], y), QPointF(xs[-1], y))
        p.setPen(QPen(coul, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(xs[0], y), QPointF(xs[idx], y))
        p.setFont(theme.police(10.5, DB))
        for i, x in enumerate(xs):
            atteint = i <= idx
            p.setPen(Qt.PenStyle.NoPen)
            if i == idx and not fini:
                k = self._souffle
                p.setBrush(alpha(coul, .45 * (1 - k)))
                p.drawEllipse(QPointF(x, y), 5 + 6 * k, 5 + 6 * k)
            p.setBrush(coul if atteint else t["piste"])
            p.drawEllipse(QPointF(x, y), 5, 5)
            p.setPen(t["texte"] if atteint else t["tres_discret"])
            p.drawText(QRectF(x - 40, y + 8, 80, 16), Qt.AlignmentFlag.AlignHCenter, self.NOMS[i])
        p.end()


class BandeSuivi(QWidget):
    """Bande « Relance · Orbit  [étapes]  texte » posée dans une carte de site pendant et après un ordre."""

    def __init__(self, parent=None, avec_nom=False):
        super().__init__(parent)
        self.avec_nom = avec_nom
        h = QGridLayout(self)
        h.setContentsMargins(12, 8, 14, 8)
        h.setHorizontalSpacing(12)
        h.setVerticalSpacing(4)
        self.grille = h
        self.titre = texte("", 13, B)
        self.etapes = Etapes()
        # B2 : le message de fin se lit en entier, sans survol (retour à la ligne, jamais coupé par « … ») ;
        # bande étroite (carte d'un site en 2 colonnes) : le message passe sous les étapes, sur toute la largeur
        self.message = texte_long(12.5)
        h.addWidget(self.titre, 0, 0, Qt.AlignmentFlag.AlignTop)
        h.addWidget(self.etapes, 0, 1, Qt.AlignmentFlag.AlignTop)
        self._dessous = None
        self._placer_message()
        self.suivi = None
        self._t = QTimer(self)
        self._t.timeout.connect(self._rafraichir_texte)
        self._t.start(1000)
        self.hide()

    LARGE = 560   # en dessous : message sous les étapes

    def _placer_message(self):
        dessous = 0 < self.width() < self.LARGE
        if dessous == self._dessous:
            return
        self._dessous = dessous
        g = self.grille
        g.removeWidget(self.message)
        for c in range(3):
            g.setColumnStretch(c, 0)
        if dessous:
            g.addWidget(self.message, 1, 0, 1, 3)
            g.setColumnStretch(2, 1)
        else:
            g.addWidget(self.message, 0, 2)
            g.setColumnStretch(2, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer_message()

    def set(self, s):
        self.suivi = s
        if s is None:
            self.hide()
            return
        self.titre.setText(f"{NOM_SENS.get(s.sens, s.sens)}" + (f" · {s.nom}" if self.avec_nom else ""))
        self.etapes.set(s.etape, s.ok)
        self._rafraichir_texte()
        if not self.isVisible():
            self.show()
            apparaitre([self], 0, 0, 380)
        self.update()

    def _rafraichir_texte(self):
        s = self.suivi
        if s is None:
            return
        self.message.setText(texte_suivi(s))
        ton = "panne" if s.etape == "erreur" or (s.etape == "fini" and not s.ok) else (
            "ok" if s.etape == "fini" else ("gardien" if s.etape == "pris" else "info"))
        definir_ton(self.message, ton)

    def paintEvent(self, e):
        s = self.suivi
        if s is None:
            return
        t = theme.courant()
        if s.etape == "erreur" or (s.etape == "fini" and not s.ok):
            c = t["rouge"]
        elif s.etape == "fini":
            c = t["vert"]
        elif s.etape == "pris":
            c = t["violet_etat"]
        else:
            c = t["bleu"]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setBrush(alpha(c, .10 if t["nom"] == "sombre" else .07))
        p.setPen(QPen(alpha(c, .28), 1))
        p.drawRoundedRect(r, 16, 16)
        p.end()


# ---------------------------------------------------------------------------------------------- confirmation
class Confirmation(QWidget):
    """Fenêtre de confirmation posée sur l'appli (voile sombre + carte de verre). Échap ou clic dehors : annule."""
    confirme = Signal(str, str, str)     # cible, sens, nom

    def __init__(self, parent):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._k = 0.0
        self.carte = Verre(self, padding=(0, 0, 0, 0), survol=False)
        self.carte.setFixedWidth(500)
        v = QVBoxLayout(self.carte)
        # carte flottante (sans disposition parente) : Qt remet à zéro les marges du QFrame à l'affichage,
        # donc l'ombre et le rembourrage sont portés par la disposition elle-même
        o = Verre.OMBRE
        v.setContentsMargins(o[0] + 30, o[1] + 26, o[2] + 30, o[3] + 24)
        v.setSpacing(10)
        from .pages import Icone
        self.icone = Icone("rafraichir", 52)
        self.titre = texte("", 23, B, retour=True)
        self.titre.setFixedWidth(500 - 60 - Verre.OMBRE[0] - Verre.OMBRE[2] - 52 - 16)
        h = QHBoxLayout()
        h.setSpacing(16)
        h.addWidget(self.icone, 0, Qt.AlignmentFlag.AlignTop)
        bloc = QVBoxLayout()
        bloc.setSpacing(2)
        self.sur = etiquette("Action")
        bloc.addWidget(self.sur)
        bloc.addWidget(self.titre)
        h.addLayout(bloc, 1)
        v.addLayout(h)
        v.addSpacing(4)
        interieur = 500 - 60 - Verre.OMBRE[0] - Verre.OMBRE[2]
        self.explication = texte("", 14, role="discret", retour=True)
        self.explication.setFixedWidth(interieur)
        v.addWidget(self.explication)
        self.avert = QWidget()
        ha = QHBoxLayout(self.avert)
        ha.setContentsMargins(14, 11, 14, 11)
        ha.setSpacing(10)
        self.avert_ic = Icone("alerte", 18, ton="attention", nue=True)
        self.avert_txt = texte("", 13.5, DB, retour=True)
        self.avert_txt.setFixedWidth(500 - 60 - Verre.OMBRE[0] - Verre.OMBRE[2] - 28 - 28)
        definir_ton(self.avert_txt, "attention")
        ha.addWidget(self.avert_ic, 0, Qt.AlignmentFlag.AlignTop)
        ha.addWidget(self.avert_txt, 1)
        self.avert.paintEvent = self._peindre_avert
        v.addWidget(self.avert)
        self.claude = texte("", 13, role="discret", retour=True)
        self.claude.setFixedWidth(500 - 60 - Verre.OMBRE[0] - Verre.OMBRE[2])
        v.addWidget(self.claude)
        v.addSpacing(10)
        self.b_annuler = Bouton("Annuler", "fantome")
        self.b_ok = Bouton("Relancer", "principal", "rafraichir")
        hb = QHBoxLayout()
        hb.setSpacing(8)
        hb.addStretch(1)
        hb.addWidget(self.b_annuler)
        hb.addWidget(self.b_ok)
        v.addLayout(hb)
        self.b_annuler.clicked.connect(self.fermer)
        self.b_ok.clicked.connect(self._valider)
        self.cible = self.sens = self.nom = None
        self.hide()

    def _peindre_avert(self, e):
        t = theme.courant()
        p = QPainter(self.avert)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.avert.rect()).adjusted(.5, .5, -.5, -.5)
        p.setBrush(alpha(t["orange"], .12 if t["nom"] == "sombre" else .09))
        p.setPen(QPen(alpha(t["orange"], .35), 1))
        p.drawRoundedRect(r, 14, 14)
        p.end()

    def ouvrir(self, cible, sens, etat):
        """Prépare le texte d'après l'état (site ou service) et montre la confirmation."""
        self.cible, self.sens = cible, sens
        site = next((s for s in etat.get("sites", []) if s["id"] == cible), None)
        self.nom = site["nom"] if site else cible
        verbe = VERBE[sens]
        self.sur.setText(("SITE · " if site else "SERVICE · ") + cible.upper())
        self.titre.setText(f"{verbe} {self.nom}\u00a0?")   # B5 : espace insécable, jamais un « ? » seul en ligne
        acces = site is not None and site.get("pilotage") == "acces"
        if site is None:
            expl = (f"Le gardien du site relance le service « {cible} » (systemctl --user restart), puis vérifie "
                    "qu'il est de nouveau actif. Quelques secondes de coupure.")
        elif acces:
            expl = {"on": "Le gardien rétablit l'accès au cloud par Tailscale (tailscale-cloud) puis vérifie la "
                          "réponse HTTPS.",
                    "off": "Le gardien coupe seulement l'accès par Tailscale (tailscale-cloud). Nextcloud continue "
                           "de tourner sur le serveur ; personne ne pourra l'ouvrir de l'extérieur.",
                    "relancer": "Le gardien relance tailscale-cloud (environ 30 s sans cloud), puis vérifie la "
                                "réponse HTTPS."}[sens]
        else:
            expl = {"on": "Le gardien démarre le site puis vérifie qu'il répond en local. Pastille violette pendant "
                          "l'opération.",
                    "off": "Le gardien arrête le site. Il restera éteint jusqu'à ce que tu le rallumes ou "
                           "jusqu'au prochain démarrage du PC : pastille grise « Éteint par Louis ».",   # B5
                    "relancer": "Le gardien arrête puis redémarre le site (environ 1 min), pastille violette pendant "
                                "la relance, puis vérifie qu'il répond."}[sens]
        self.explication.setText(expl)
        avert = (site or {}).get("avertissement") or ""
        self.avert_txt.setText(avert)
        self.avert.setVisible(bool(avert))
        p = client.etat_pastille((site or {}).get("pastille"))   # B1 : modif / relance d'un gardien (v1) exclues
        if p in ("modif", "relance"):
            self.claude.setText("Claude travaille sur ce site (pastille orange) : l'ordre est exécuté quand même, "
                                "puis la pastille de Claude est remise.")
            self.claude.show()
        else:
            self.claude.hide()
        self.b_ok.setText(verbe)
        self.b_ok.genre = "danger" if sens == "off" else "principal"
        self.b_ok.icone = ICONE_SENS[sens]
        self.b_ok.updateGeometry()
        self.icone.set(ICONE_SENS[sens], "panne" if sens == "off" else None)
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self._placer()
        self.setFocus()
        self.b_annuler.setFocus()
        anim_valeur(self, 0.0, 1.0, 380, DOUX, self._voile)
        apparaitre([self.carte], 60, 0, 460)

    def _placer(self):
        lay = self.carte.layout()
        lay.activate()
        h = lay.totalHeightForWidth(self.carte.width()) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        self.carte.setFixedHeight(max(h, lay.totalMinimumSize().height()))
        self.carte.move((self.width() - self.carte.width()) // 2, max(20, (self.height() - self.carte.height()) // 2 - 20))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible():
            self._placer()

    def _voile(self, v):
        self._k = float(v)
        self.update()

    def fermer(self):
        self.hide()
        self.parentWidget().setFocus()

    def _valider(self):
        cible, sens, nom = self.cible, self.sens, self.nom
        self.hide()
        self.confirme.emit(cible, sens, nom)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.fermer()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if not self.carte.geometry().contains(e.position().toPoint()):
            self.fermer()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        voile = alpha(QColorNoir() if t["nom"] == "sombre" else t["texte"], (.58 if t["nom"] == "sombre" else .30) * self._k)
        p.fillRect(self.rect(), voile)
        if self.carte.isVisible():
            # fond presque opaque sous le verre de la carte : le texte reste lisible au-dessus des cartes du dessous
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = self.carte.corps().translated(self.carte.pos().x(), self.carte.pos().y())
            fond = QColorNoir() if t["nom"] == "sombre" else theme.courant()["fond"]
            fond = alpha(fond, .90 * self._k)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fond)
            p.drawRoundedRect(r, theme.RAYON, theme.RAYON)
        p.end()


def QColorNoir():
    from PySide6.QtGui import QColor
    return QColor("#02040c")


# ---------------------------------------------------------------------------------------------- carte des ordres
class CarteOrdres(Verre):
    """Ordres en cours (bandes de suivi) et dernières actions du relais (10 au plus)."""

    def __init__(self, filtre=None, parent=None):
        super().__init__(parent, padding=(22, 18, 22, 14), survol=False)
        self.filtre = filtre            # fonction cible -> bool (sites seulement, services seulement)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.tete = etiquette("Ordres et dernières actions")
        self.compte = texte("", 12.5, role="discret")
        tete = QHBoxLayout()
        tete.addWidget(self.tete)
        tete.addStretch(1)
        tete.addWidget(self.compte)
        v.addLayout(tete)
        self.bandes = QVBoxLayout()
        self.bandes.setSpacing(6)
        v.addLayout(self.bandes)
        self.lignes = QVBoxLayout()
        self.lignes.setSpacing(0)
        v.addLayout(self.lignes)
        self.vide = texte("Aucune action récente. Les boutons Allumer / Éteindre / Relancer des cartes envoient un "
                          "ordre au gardien du site.", 13, role="tres_discret", retour=True)
        v.addWidget(self.vide)
        self._bandes = {}
        self._lignes = []

    def maj(self, gestion, etat):
        filtre = self.filtre or (lambda c: True)
        suivis = {c: s for c, s in gestion.suivis.items() if filtre(c)}
        for c in list(self._bandes):
            if c not in suivis:
                b = self._bandes.pop(c)
                b.setParent(None)
                b.deleteLater()
        for c, s in suivis.items():
            if c not in self._bandes:
                b = BandeSuivi(avec_nom=True)
                self._bandes[c] = b
                self.bandes.addWidget(b)
            self._bandes[c].set(s)
        finies = [a for a in (etat or {}).get("dernieres_actions", []) if filtre(a.get("cible") or "")]
        ids_suivis = {s.id_action for s in suivis.values()}
        finies = [a for a in finies if a["id_action"] not in ids_suivis][:6]
        noms = {x["id"]: x["nom"] for x in (etat or {}).get("sites", [])}
        while len(self._lignes) < len(finies):
            l = LigneAction()
            self._lignes.append(l)
            self.lignes.addWidget(l)
        while len(self._lignes) > len(finies):
            l = self._lignes.pop()
            l.setParent(None)
            l.deleteLater()
        ref = F.iso((etat or {}).get("heure"))
        for l, a in zip(self._lignes, finies):
            l.set(a, noms.get(a["cible"], a["cible"]), ref)
        self.vide.setVisible(not suivis and not finies)
        n = len([s for s in suivis.values() if s.actif])
        self.compte.setText(f"{n} en cours" if n else "")


class LigneAction(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(2, 7, 2, 7)
        h.setSpacing(10)
        self.pastille = Pastille("inconnu", 8)
        self.quoi = texte("", 13.5, DB)
        self.message = texte_long(13, role="discret")   # B2 : texte complet, sur plusieurs lignes au besoin
        self.quand = texte("", 12.5, role="tres_discret", chiffres=True)
        haut = Qt.AlignmentFlag.AlignTop
        h.addWidget(self.pastille, 0, haut | Qt.AlignmentFlag.AlignHCenter)
        h.addWidget(self.quoi, 0, haut)
        h.addWidget(self.message, 1)
        h.addWidget(self.quand, 0, haut)

    def set(self, a, nom, ref):
        self.pastille.set_ton("ok" if a["ok"] else "panne")
        self.quoi.setText(f"{NOM_SENS.get(a['sens'], a['sens'] or '?')} · {nom}")
        self.message.setText(a["message"] or ("réussi" if a["ok"] else "échec"))
        d = f" · {a['duree_s']} s" if a["duree_s"] is not None else ""
        self.quand.setText(F.heure(a["fin"]) + d)
