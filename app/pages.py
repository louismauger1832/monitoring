"""Pages de l'appli : Vue d'ensemble, Sites, Services, Tailscale, Serveur / ssh, Cloud (J3).
(Journaux : journaux.py ; Batterie : batterie.py ; actions On / Off / Relancer : actions.py.)

Chaque page construit ses cartes une fois par liste d'identifiants, puis les MET À JOUR sur place à chaque mesure
(`maj(etat)`) : les pastilles, jauges et barres s'animent d'une valeur à l'autre au lieu de clignoter.
Les durées (« actif depuis… ») sont comptées par rapport à l'heure du serveur (`etat["heure"]`).
"""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget, QFrame

from . import formats as F
from . import icones, theme
from .client import SERVICES_RELANCER, etat_pastille, etat_service, etat_site, sens_permis_service
from .depliant import CalquePage, Mosaique, PanneauPlat, TuileVolet, Volet, rendre_repliable
from .widgets import (Barre, Bouton, Flot, GrilleSouple, Jauge, LabelElide, Orbe, Pastille, Puce, Verre, alpha,
                      apparaitre, definir_role, definir_ton, etiquette, melange, texte)

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
ESPACE = 6          # entre cartes (les cartes ont déjà leur marge d'ombre)


def reference(etat):
    return F.iso(etat.get("heure")) if etat else None


# ---------------------------------------------------------------------------------------------- briques
class Icone(QWidget):
    """Icône dans un carré arrondi en dégradé (comme .pastille d'Ensemble), ou nue."""

    def __init__(self, nom, taille=40, ton=None, nue=False, parent=None):
        super().__init__(parent)
        self.nom, self.ton, self.nue = nom, ton, nue
        self.setFixedSize(taille, taille)

    def set(self, nom=None, ton=None):
        self.nom = nom or self.nom
        self.ton = ton
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        base = theme.ton(self.ton) if self.ton else t["bleu"]
        if self.nue:
            icones.dessiner(p, self.nom, r, base)
            p.end()
            return
        from PySide6.QtGui import QLinearGradient, QBrush, QPen
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, alpha(base, .30 if t["nom"] == "sombre" else .20))
        g.setColorAt(1, alpha(base, .10 if t["nom"] == "sombre" else .07))
        p.setPen(QPen(alpha(base, .35), 1))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(r, r.width() * .32, r.width() * .32)
        s = r.width() * .5
        icones.dessiner(p, self.nom, QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s),
                        melange(base, t["texte"], .25 if t["nom"] == "sombre" else 0))
        p.end()


class CarteCliquable(Verre):
    clic = Signal()

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cliquable = True       # J4 : enfoncement à ressort + onde au clic

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clic.emit()
        super().mouseReleaseEvent(e)


def ligne(*widgets, espace=10, marges=(0, 0, 0, 0)):
    h = QHBoxLayout()
    h.setContentsMargins(*marges)
    h.setSpacing(espace)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, int):
            h.addSpacing(w)
        else:
            h.addWidget(w)
    return h


class Cle(QWidget):
    """Ligne « icône · libellé ........ valeur » (fiches du serveur)."""

    def __init__(self, icone, libelle, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 7, 0, 7)
        h.setSpacing(10)
        self.ic = Icone(icone, 18, nue=True)
        self.ic.ton = None
        self.lib = texte(libelle, 13.5, role="discret")
        self.val = texte("—", 14, DB, chiffres=True)
        self.val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.ic)
        h.addWidget(self.lib)
        h.addStretch(1)
        h.addWidget(self.val)

    def set(self, valeur, ton=None):
        self.val.setText(valeur)
        definir_ton(self.val, ton)


class Separateur(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.courant()["piste"])
        p.end()


class Chiffre(QWidget):
    """Bloc « ÉTIQUETTE / grand chiffre / sous-texte »."""

    def __init__(self, titre, px=30, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.titre = texte(titre, 12.5, DB, role="discret")
        self.valeur = texte("—", px, B, chiffres=True)
        self.sous = texte("", 12.5, role="tres_discret")
        v.addWidget(self.titre)
        v.addWidget(self.valeur)
        v.addWidget(self.sous)

    def set(self, valeur, sous="", ton=None):
        self.valeur.setText(valeur)
        self.sous.setText(sous)
        self.sous.setVisible(bool(sous))
        definir_ton(self.valeur, ton)


class Page(QScrollArea):
    """Page défilante transparente ; le contenu est une colonne de cartes."""
    titre = ""
    sous_titre = ""
    aller = Signal(str)   # demande d'aller sur une autre page (tuiles de la vue d'ensemble)
    action = Signal(str, str)   # (cible, sens) : bouton Allumer / Éteindre / Relancer -> confirmation

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.contenu = QWidget()
        self.contenu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.colonne = QVBoxLayout(self.contenu)
        self.colonne.setContentsMargins(18, 4, 18, 24)
        self.colonne.setSpacing(ESPACE)
        self.setWidget(self.contenu)
        self.viewport().setAutoFillBackground(False)
        self.etat = None
        self.hors_ligne = False      # relais injoignable : pastilles des sites en icône Tailscale
        self.gestion = None          # GestionActions (posée par la fenêtre)
        self.calque = CalquePage(self)       # 1.6 : volets et défilement à la fréquence de l'écran

    def par_defaut(self):
        """1.6 : arrivée sur la page : tout est replié, sauf les tuiles qui ont un problème."""
        self.calque.terminer()
        for v in self.findChildren(Volet):
            v.par_defaut()
        self.verticalScrollBar().setValue(0)

    def wheelEvent(self, e):
        dy = e.pixelDelta().y() or e.angleDelta().y() * QApplication.wheelScrollLines() * 20 / 120
        if dy and not e.modifiers() and self.calque.defiler(-dy):
            e.accept()
            return
        super().wheelEvent(e)

    def _aller_depuis(self, widget, cible):
        """J4 : la carte cliquée sert d'élément partagé pour la transition (elle s'agrandit en page)."""
        self.source_transition = widget
        self.aller.emit(cible)

    def cartes(self):
        """Widgets à faire apparaître en cascade à l'arrivée sur la page."""
        return [self.colonne.itemAt(i).widget() for i in range(self.colonne.count())
                if self.colonne.itemAt(i).widget() is not None]

    def maj(self, etat):
        self.etat = etat

    def rafraichir_theme(self):
        for w in self.findChildren(Pastille):
            w.rafraichir_theme()
        self.update()


def ton_resume(niveau):
    return {"ok": "ok", "attention": "attention", "panne": "panne"}.get(niveau, "inconnu")


# systeme.batterie.etat du serveur réel (décision E2 / C5, jalon J1) : charge | decharge | pleine | branchee
SENS_BATTERIE = {"charge": "en charge", "decharge": "sur batterie", "pleine": "pleine",
                 "branchee": "branchée, sans charger"}
# états d'un site (client.etat_site) : couleurs voulues par Louis au J2 (vert, orange Claude, violet gardien, rouge
# panne, gris éteint par lui, icône Tailscale sans réseau)
TEXTE_ETAT_SITE = {"ok": "En ligne", "travaux": "Travaux de Claude", "gardien": "Gardien en action",
                   "eteint": "Éteint par Louis", "panne": "En panne", "vide": "Page d'accueil vide",
                   "reseau": "Sans réseau (Tailscale)"}
TEXTE_PASTILLE = {"normal": "Normal", "modif": "Modification", "relance": "Relance annoncée", "gardien": "Gardien",
                  "eteint": "Éteint"}
PUCE_PASTILLE = {"normal": ("Pastille verte", "ok"), "modif": ("Orange · Claude modifie", "travaux"),
                 "relance": ("Orange · Claude relance", "travaux"), "gardien": ("Violet · gardien", "gardien"),
                 "eteint": ("Gris · éteint par Louis", "eteint")}
GRAVITE = {"panne": 0, "vide": 1, "reseau": 2, "gardien": 3, "travaux": 4, "eteint": 5, "ok": 6}


def etat_du_site(s, etat, page=None):
    """client.etat_site avec ce que la page sait : appareils Tailscale, relais injoignable, dernières actions."""
    return etat_site(s, etat["tailscale"]["appareils"], bool(page and page.hors_ligne),
                     etat.get("dernieres_actions"))


INFOBULLE_CONSO = "Consommation mesurée seulement quand le PC est sur batterie"  # C8 (conso_w null sur secteur)


def coeurs_de(sy):
    """C10 : diviseur de la jauge processeur = cœurs physiques, repli sur les fils, puis 1."""
    return sy.get("coeurs") or sy.get("fils") or 1


def sites_en_ligne(etat):
    """Sites qui répondent en local (travaux de Claude et souci d'accès HTTPS compris)."""
    sites = etat["sites"]
    ok = sum(1 for s in sites if etat_du_site(s, etat) in ("ok", "travaux", "reseau", "vide"))
    return ok, len(sites)


def services_actifs(etat):
    sv = etat["services"]
    return sum(1 for s in sv if etat_service(s) == "ok"), len(sv)


def appareils_en_ligne(etat):
    ap = etat["tailscale"]["appareils"]
    return sum(1 for a in ap if a["en_ligne"]), len(ap)


def serveur_principal(etat):
    """Réserve 4 de J1 : appareil Tailscale du serveur = tailscale.serveur_principal (critère stable donné par le
    relais) ; sinon celui qui porte systeme.nom ; sinon le premier role=serveur."""
    ts = etat["tailscale"]
    serveurs = [a for a in ts["appareils"] if a["role"] == "serveur"]
    for nom in (ts.get("serveur_principal"), etat["systeme"]["nom"]):
        if nom:
            a = next((a for a in ts["appareils"] if a["nom"].lower() == nom.lower()), None)
            if a is not None:
                return a
    return serveurs[0] if serveurs else None


# ---------------------------------------------------------------------------------------------- vue d'ensemble
class Tuile(CarteCliquable):
    def __init__(self, icone, titre, cible, parent=None):
        super().__init__(parent, padding=(20, 18, 20, 18))
        self.cible = cible
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.ic = Icone(icone, 40)
        self.pastille = Pastille("inconnu", 10)
        v.addLayout(ligne(self.ic, None, self.pastille, espace=0))
        v.addSpacing(14)
        self.valeur = texte("—", 30, B, chiffres=True)
        self.titre = texte(titre, 14, DB)
        self.sous = texte("", 12.5, role="discret")
        v.addWidget(self.valeur)
        v.addWidget(self.titre)
        v.addSpacing(2)
        v.addWidget(self.sous)
        v.addStretch(1)

    def set(self, valeur, sous, ton):
        self.valeur.setText(valeur)
        self.sous.setText(sous)
        self.pastille.set_ton(ton)
        self.definir_teinte(theme.ton(ton) if ton in ("panne", "attention", "travaux", "gardien", "vide") else None)


class LigneSiteMini(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(10)
        self.pastille = Pastille("inconnu", 9)
        self.nom = LabelElide("")
        self.nom.setFont(theme.police(14.5, DB))
        self.etat = texte("", 13, role="discret")
        self.local = texte("", 13, DB, chiffres=True)
        self.https = texte("", 13, DB, chiffres=True)
        for w in (self.local, self.https):
            w.setFixedWidth(68)
            w.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.pastille)
        h.addWidget(self.nom, 1)
        h.addWidget(self.etat)
        h.addSpacing(4)
        h.addWidget(self.local)
        h.addWidget(self.https)

    def set(self, s, e):
        self.pastille.set_ton(e)
        self.nom.setText(s["nom"])
        self.etat.setText(TEXTE_ETAT_SITE.get(e, ""))
        definir_ton(self.etat, None if e == "ok" else e)
        self.local.setText(_ms(s["local"]))
        self.https.setText(_ms(s["https"]))
        definir_ton(self.local, _ton_code(s["local"]["code"]))
        definir_ton(self.https, _ton_code(s["https"]["code"]))


def _ms(m):
    if m["code"] is None:
        return "—"
    return f"{m['ms']:.0f} ms" if m["ms"] is not None else str(m["code"])


def _ton_code(code):
    """Rouge si pas de réponse ou erreur serveur (>= 500), comme etat_site / resume() (C6)."""
    if code is None or code >= 500:
        return "panne"
    return None


class PageEnsemble(Page):
    titre = "Vue d'ensemble"
    sous_titre = "Tout le serveur d'un coup d'œil"

    def __init__(self, parent=None):
        super().__init__(parent)
        # bandeau d'état général
        self.hero = Verre(padding=(26, 22, 28, 22))
        h = QHBoxLayout(self.hero)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(18)
        self.orbe = Orbe(58)
        h.addWidget(self.orbe)
        v = QVBoxLayout()
        v.setSpacing(3)
        v.addWidget(etiquette("État général"))
        # C13 : un résumé long (plusieurs sites en panne) ne doit jamais élargir la page : coupé par « … »,
        # texte complet en infobulle (LabelElide).
        self.resume = LabelElide("—")
        self.resume.setFont(theme.police(26, B))
        self.detail = LabelElide("")
        self.detail.setFont(theme.police(13.5))
        definir_role(self.detail, "discret")
        v.addWidget(self.resume)
        v.addWidget(self.detail)
        h.addLayout(v, 1)
        self.w_puces = QWidget()               # température, consommation, batterie : au milieu du bandeau
        self.puces = QHBoxLayout(self.w_puces)
        self.puces.setContentsMargins(0, 0, 18, 0)
        self.puces.setSpacing(8)
        self.p_temp = Puce("—")
        self.p_conso = Puce("—")
        self.p_bat = Puce("—")
        for pu in (self.p_temp, self.p_conso, self.p_bat):
            self.puces.addWidget(pu)
        h.addWidget(self.w_puces, 0, Qt.AlignmentFlag.AlignVCenter)
        droite = QVBoxLayout()
        droite.setSpacing(0)
        self.heure = texte("—", 28, B, chiffres=True)
        self.heure.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.heure_sous = texte("dernière mesure", 12.5, role="discret")
        self.heure_sous.setAlignment(Qt.AlignmentFlag.AlignRight)
        droite.addStretch(1)
        droite.addWidget(self.heure)
        droite.addWidget(self.heure_sous)
        droite.addStretch(1)
        h.addLayout(droite)
        self.colonne.addWidget(self.hero)
        # tuiles
        self.tuiles = GrilleSouple(160, ESPACE, 4, permises=(4, 2, 1))
        self.t_sites = Tuile("sites", "Sites", "sites")
        self.t_services = Tuile("services", "Services", "services")
        self.t_tailscale = Tuile("tailscale", "Tailscale", "tailscale")
        self.t_ssh = Tuile("terminal", "Serveur ssh", "serveur")
        for t in (self.t_sites, self.t_services, self.t_tailscale, self.t_ssh):
            t.clic.connect(lambda t=t: self._aller_depuis(t, t.cible))
            self.tuiles.ajouter(t)
        self.colonne.addWidget(self.tuiles)
        # bas : sites + ressources
        self.bas = GrilleSouple(450, ESPACE, 2)       # 1.6 : noms des sites entiers, sinon une carte sous l'autre
        self.c_sites = CarteCliquable(padding=(22, 18, 22, 12))
        self.c_sites.clic.connect(lambda: self._aller_depuis(self.c_sites, "sites"))
        vs = QVBoxLayout(self.c_sites)
        vs.setContentsMargins(0, 0, 0, 0)
        vs.setSpacing(0)
        tete = ligne(etiquette("Sites"), None, texte("local", 11.5, role="tres_discret"),
                     texte("https", 11.5, role="tres_discret"), espace=0)
        tete.itemAt(2).widget().setFixedWidth(78)
        tete.itemAt(3).widget().setFixedWidth(78)
        for i in (2, 3):
            tete.itemAt(i).widget().setAlignment(Qt.AlignmentFlag.AlignRight)
        vs.addLayout(tete)
        vs.addSpacing(4)
        self.lignes_sites = QVBoxLayout()
        self.lignes_sites.setSpacing(0)
        vs.addLayout(self.lignes_sites, 1)            # les lignes se partagent la hauteur : pas de vide en bas
        self._lignes = []
        self.c_res = CarteCliquable(padding=(18, 18, 18, 14))
        self.c_res.clic.connect(lambda: self._aller_depuis(self.c_res, "serveur"))
        vr = QVBoxLayout(self.c_res)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(6)
        vr.addLayout(ligne(4, etiquette("Ressources"), None, espace=0))
        jauges = QHBoxLayout()
        jauges.setSpacing(0)
        self.j_cpu = Jauge("Processeur", 92)
        self.j_ram = Jauge("Mémoire", 92)
        self.j_disque = Jauge("Disque", 92)
        for j in (self.j_cpu, self.j_ram, self.j_disque):
            jauges.addWidget(j)
        vr.addLayout(jauges)
        # J4 : données vivantes : mini-courbes des 60 dernières mesures (5 min), qui glissent à chaque mesure
        from .anim import Courbe
        self.courbes = QHBoxLayout()
        self.courbes.setSpacing(14)
        self.k_cpu = Courbe("Processeur", " %", 100, "bleu")
        self.k_ram = Courbe("Mémoire", " %", 100, "rose")
        self.k_temp = Courbe("Température", " °C", None, "orange")
        for k in (self.k_cpu, self.k_ram, self.k_temp):
            self.courbes.addWidget(k)
        vr.addSpacing(6)
        vr.addLayout(self.courbes)
        self.bas.ajouter(self.c_sites)
        self.bas.ajouter(self.c_res)
        self.colonne.addWidget(self.bas)
        self.colonne.addStretch(1)

    def cartes(self):
        return [self.hero, *self.tuiles.elements, *self.bas.elements]

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_puces()

    def _place_puces(self):
        """Pastilles du bandeau : toutes, sans la consommation, ou aucune, selon la place que laisse le résumé ENTIER."""
        m, h = self.hero.layout().contentsMargins(), self.hero.contentsMargins()
        marges = self.colonne.contentsMargins()
        place = self.viewport().width() - marges.left() - marges.right() - m.left() - m.right() - h.left() - h.right()
        resume = self.resume.fontMetrics().horizontalAdvance(self.resume.text()) + 12
        droite = max(self.heure.sizeHint().width(), self.heure_sous.sizeHint().width())
        reste = place - self.orbe.width() - max(240, resume) - droite - 3 * 18 - 18
        l = [p.sizeHint().width() + 8 for p in (self.p_temp, self.p_bat, self.p_conso)]
        self.p_conso.setVisible(reste >= sum(l))
        self.w_puces.setVisible(reste >= sum(l[:2]))

    def maj(self, etat):
        super().maj(etat)
        nom = etat["systeme"]["nom"]  # C12 : nom lu dans systeme.nom, plus écrit en dur
        # C14 : pas de « Tout le serveur serveur » quand le nom d'hôte vaut « serveur » : nom en suffixe neutre.
        self.sous_titre = f"Tout le serveur d'un coup d'œil · {nom}" if nom else "Tout le serveur d'un coup d'œil"
        r = etat["resume"]
        ton = ton_resume(r["niveau"])
        self.orbe.set_ton(ton)
        self.hero.definir_teinte(theme.ton(ton) if ton != "ok" else None)
        self.resume.setText(r["texte"] or {"ok": "Tout fonctionne", "attention": "À surveiller",
                                           "panne": "Panne"}.get(r["niveau"], "État inconnu"))
        sy = etat["systeme"]
        morceaux = [sy["nom"] or "serveur"]
        if sy["demarre_depuis_s"] is not None:
            morceaux.append("allumé depuis " + F.duree(sy["demarre_depuis_s"]))
        if etat["duree_mesure_ms"] is not None:
            morceaux.append(f"mesuré en {F.nombre(etat['duree_mesure_ms'])} ms")
        self.detail.setText("  ·  ".join(morceaux))
        self.heure.setText(F.heure(etat["heure"]))
        # tuiles
        ok, n = sites_en_ligne(etat)
        etats = [etat_du_site(s, etat, self) for s in etat["sites"]]
        sous = "en ligne"
        for cle, mot in (("panne", "en panne"), ("gardien", "gardien"), ("travaux", "en travaux"),
                         ("eteint", "éteint"), ("reseau", "sans réseau"), ("vide", "page vide")):
            k = etats.count(cle)
            if k:
                sous += f" · {k} {mot}" + ("s" if k > 1 and cle == "eteint" else "")
        ton = next((x for x in ("panne", "vide", "reseau", "gardien", "travaux", "eteint") if x in etats),
                   "ok" if n else "inconnu")
        self.t_sites.set(f"{ok}/{n}", sous, ton)
        ok, n = services_actifs(etat)
        pannes = sum(1 for s in etat["services"] if etat_service(s) == "panne")
        arrets = n - ok - pannes
        sous = "actifs"
        if pannes:
            sous += f" · {pannes} en échec"
        if arrets:
            sous += f" · {arrets} arrêté" + ("s" if arrets > 1 else "")
        self.t_services.set(f"{ok}/{n}", sous, "panne" if pannes else ("attention" if arrets else "ok"))
        ok, n = appareils_en_ligne(etat)
        dns = etat["tailscale"]["dns_ok"]
        princ = serveur_principal(etat)
        serveur_ok = princ["en_ligne"] if princ else False
        self.t_tailscale.set(f"{ok}/{n}", "appareils en ligne" + (" · DNS à revoir" if dns is False else ""),
                             "panne" if n and not serveur_ok else ("attention" if dns is False else ("ok" if n else "inconnu")))
        ssh = etat["ssh"]
        if ssh["actif"] == "active":
            s = ssh["sessions"]
            self.t_ssh.set("Actif", f"port {ssh['port'] or '—'} · " + (f"{s} session" + ("s" if s and s > 1 else "")
                                                                         if s is not None else "sessions —"), "ok")
        else:
            self.t_ssh.set("Arrêté" if ssh["actif"] else "—", "serveur ssh", "panne" if ssh["actif"] else "inconnu")
        # sites
        if len(self._lignes) != len(etat["sites"]):
            for l in self._lignes:
                l.setParent(None)
                l.deleteLater()
            self._lignes = []
            for _ in etat["sites"]:
                l = LigneSiteMini()
                self._lignes.append(l)
                self.lignes_sites.addWidget(l, 1)
        for l, s in zip(self._lignes, etat["sites"]):
            l.set(s, etat_du_site(s, etat, self))
        # ressources
        charge = sy["charge"][0]
        coeurs = coeurs_de(sy)
        if charge is not None:
            self.j_cpu.set(min(1.0, charge / coeurs), f"{round(charge / coeurs * 100)} %",
                           f"charge {F.nombre(charge, 2)} · {coeurs} cœur{'s' if coeurs > 1 else ''}")
        else:
            self.j_cpu.set(None, "—", "")
        ram = sy["ram_mo"]
        fr = F.pourcent(ram["utilise"], ram["total"])
        self.j_ram.set(fr, f"{round(fr * 100)} %" if fr is not None else "—",
                       f"{F.nombre(ram['utilise'] / 1024, 1)} / {F.nombre(ram['total'] / 1024, 1)} Go" if fr is not None else "")
        d = sy["disque_go"]
        fr = F.pourcent(d["utilise"], d["total"])
        self.j_disque.set(fr, f"{round(fr * 100)} %" if fr is not None else "—",
                          f"{d['utilise']} / {d['total']} Go" if fr is not None else "")
        # J4 : une mesure par passage du relais (toutes les 5 s) dans les courbes vivantes
        if etat["heure"] != getattr(self, "_derniere_heure", None):
            self._derniere_heure = etat["heure"]
            self.k_cpu.ajouter(min(100.0, charge / coeurs * 100) if charge is not None else None)
            self.k_ram.ajouter(F.pourcent(ram["utilise"], ram["total"]) * 100 if F.pourcent(ram["utilise"], ram["total"]) is not None else None)
            self.k_temp.ajouter(sy["temperature_c"])
        tc = sy["temperature_c"]
        self.p_temp.set(f"{F.nombre(tc, 0)} °C" if tc is not None else "Temp. —",
                        None if tc is None else ("panne" if tc >= 80 else "attention" if tc >= 70 else "ok"))
        w = sy["conso_w"]
        self.p_conso.set(f"{F.nombre(w, 1)} W" if w is not None else "Conso —")
        self.p_conso.setToolTip(INFOBULLE_CONSO if w is None else "Consommation du PC, mesurée sur batterie")
        b = sy["batterie"]
        if b and b["niveau"] is not None:
            sens = SENS_BATTERIE.get(b["etat"], b["etat"] or "")
            self.p_bat.set(f"Batterie {b['niveau']} %" + (f" · {sens}" if sens else ""),
                           "panne" if b["niveau"] < 15 else "attention" if b["etat"] == "decharge" else "ok")
        else:
            self.p_bat.set("Batterie —")
        self._place_puces()


# ---------------------------------------------------------------------------------------------- sites
class Mesure(QWidget):
    """« LOCAL  200  ·  12 ms » avec une barre de latence (0 → 1 s)."""

    def __init__(self, titre, plafond_ms=1000, parent=None):
        super().__init__(parent)
        self.plafond = plafond_ms
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.titre = texte(titre, 12, DB, role="discret")
        self.code = texte("—", 22, B, chiffres=True)
        self.ms = texte("", 13, role="discret")
        v.addWidget(self.titre)
        v.addLayout(ligne(self.code, self.ms, None, espace=8))
        self.barre = Barre(5)
        v.addWidget(self.barre)

    def set(self, m):
        code, ms = m["code"], m["ms"]
        self.code.setText(str(code) if code is not None else "—")
        # C6 : rouge seulement sans réponse ou >= 500 (comme resume() côté serveur) ; un 4xx répond : orange
        definir_ton(self.code, "panne" if code is None or code >= 500 else "attention" if code >= 400 else "ok")
        self.ms.setText(f"{F.nombre(ms)} ms" if ms is not None else ("pas de réponse" if code is None else ""))
        if ms is None:
            self.barre.set(None)
        else:
            self.barre.set(min(1.0, ms / self.plafond))


class CarteSite(Verre):
    action = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.id = None
        self.pastille = Pastille("inconnu", 12)
        self.nom = texte("", 16, B)
        self.puce = Puce("")
        self.adresse = LabelElide("")
        definir_role(self.adresse, "discret")
        self.adresse.setFont(theme.police_mono(12.5))
        ha = QHBoxLayout()
        ha.setSpacing(10)
        ha.addWidget(self.adresse, 1)
        ha.addWidget(self.puce)
        v.addLayout(ha)
        v.addSpacing(12)
        self.local = Mesure("Local")
        self.https = Mesure("HTTPS (Tailscale)", 2000)
        v.addLayout(ligne(self.local, self.https, espace=22))
        v.addSpacing(14)
        from .latence import BlocLatence   # v0.9 (J10 lot D) : mini-courbe 24 h / 7 j + certificat HTTPS
        self.latence = BlocLatence()
        v.addWidget(self.latence)
        v.addSpacing(14)
        v.addWidget(Separateur())
        v.addSpacing(12)
        self.lib_services = texte("Services", 12, DB, role="discret")
        v.addWidget(self.lib_services)
        v.addSpacing(6)
        boite_puces = QWidget()
        self.zone_puces = Flot(boite_puces, 6)
        v.addWidget(boite_puces)
        self.puces_services = []
        self.info = texte("", 13, role="discret", retour=True)
        self.info_ic = Icone("alerte", 16, nue=True)
        self.bloc_info = QWidget()
        hi = QHBoxLayout(self.bloc_info)
        hi.setContentsMargins(0, 12, 0, 0)
        hi.setSpacing(8)
        hi.addWidget(self.info_ic, 0, Qt.AlignmentFlag.AlignTop)
        hi.addWidget(self.info, 1)
        v.addWidget(self.bloc_info)
        v.addStretch(1)
        # suivi d'un ordre (pendant et juste après)
        from .actions import BandeSuivi
        self.suivi = BandeSuivi()
        v.addSpacing(10)
        v.addWidget(self.suivi)
        # actions (contrat v2 § 5.2, Q3 : On / Off / Relancer sur les 4 sites)
        self.bloc_actions = QWidget()
        ha = QHBoxLayout(self.bloc_actions)
        ha.setContentsMargins(0, 12, 0, 0)
        ha.setSpacing(6)
        self.b_on = Bouton("Allumer", "normal", "power", petit=True)
        self.b_off = Bouton("Éteindre", "fantome", "power", petit=True)
        self.b_relancer = Bouton("Relancer", "normal", "rafraichir", petit=True)
        self.lib_pilotage = texte("", 12, role="tres_discret")
        ha.addWidget(self.lib_pilotage)
        ha.addStretch(1)
        for b_, sens in ((self.b_off, "off"), (self.b_relancer, "relancer"), (self.b_on, "on")):
            ha.addWidget(b_)
            b_.clicked.connect(lambda _=False, sens=sens: self.id and self.action.emit(self.id, sens))
        v.addWidget(self.bloc_actions)
        rendre_repliable(self, self.nom, gauche=self.pastille)

    def maj(self, s, services, ref, e, suivi=None):
        self.id = s["id"]
        self.pastille.set_ton(e)
        self.definir_teinte(theme.ton(e) if e not in ("ok",) else None)
        self.nom.setText(s["nom"])
        p = s["pastille"]
        if p is None:
            self.puce.hide()          # site sans pastille de statut (cloud)
        else:
            pe = etat_pastille(p)   # B1 : modif / relance écrites par un gardien (v1) = eteint / gardien
            self.puce.set(*PUCE_PASTILLE.get(pe, (f"Pastille {pe or '?'}", "inconnu")))
            self.puce.show()
        self.adresse.setText((s["adresse"] or "adresse inconnue").replace("https://", ""))
        self.local.set(s["local"])
        self.https.set(s["https"])
        noms = s["services"]
        if [pu.property("nom") for pu in self.puces_services] != noms:
            for pu in self.puces_services:
                pu.setParent(None)
                pu.deleteLater()
            self.puces_services = []
            for n in noms:
                pu = Puce(n)
                pu.setProperty("nom", n)
                self.zone_puces.addWidget(pu)
                self.puces_services.append(pu)
        for pu in self.puces_services:
            svc = services.get(pu.property("nom"))
            pu.set(pu.property("nom"), etat_service(svc) if svc else "inconnu")
        self.lib_services.setVisible(bool(noms))
        lignes = []
        if p and etat_pastille(p) in ("modif", "relance", "gardien", "eteint"):
            lignes.append(f"{TEXTE_PASTILLE[etat_pastille(p)]}" + (f" : {p['message']}" if p["message"] else "")
                          + (f" · {F.il_y_a(p['depuis'], ref)}" if p["depuis"] else ""))   # B7 : pas de « ) ) »
        if e == "panne":
            lignes.append("Ne répond plus en local." if s["local"]["code"] is None
                          else f"Répond {s['local']['code']} en local.")
        elif e == "vide":
            lignes.append("Répond, mais la page d'accueil est vide (page blanche).")
        elif e == "reseau":
            if self.parent() is not None and getattr(self, "_hors_ligne", False):
                lignes.append("Relais injoignable depuis ce PC : état d'avant affiché.")
            elif s["https"]["code"] is None or s["https"]["code"] >= 500:
                lignes.append("Marche en local mais pas par HTTPS : voir Tailscale serve / DNS.")
            else:
                lignes.append("L'appareil Tailscale du site est hors ligne.")
        elif e == "eteint" and p is None:
            lignes.append("Accès coupé depuis Monitoring (Nextcloud tourne toujours).")
        if s["avertissement"]:
            lignes.append(s["avertissement"])
        self.info.setText("\n".join(lignes))
        self.info_ic.set("alerte", e if e != "ok" else None)
        self.bloc_info.setVisible(bool(lignes))
        # boutons : selon pilotable, l'état et l'ordre en cours
        self.bloc_actions.setVisible(s["pilotable"])
        occupe = suivi is not None and suivi.actif
        arrete = e in ("eteint", "panne")
        self.b_on.setVisible(arrete)
        self.b_off.setVisible(not arrete)
        self.b_relancer.setVisible(e != "eteint")
        for b_ in (self.b_on, self.b_off, self.b_relancer):
            b_.setEnabled(not occupe and not getattr(self, "_hors_ligne", False))
        self.lib_pilotage.setText("accès seulement (tailscale-cloud)" if s.get("pilotage") == "acces" else "")
        self.suivi.set(suivi)
        # 1.6 : résumé de la ligne repliée ; ouverte d'office sur un problème ou pendant un ordre
        ms = s["https"]["ms"] if s["https"]["ms"] is not None else s["local"]["ms"]
        n = len(s["services"])
        etat_txt = TEXTE_ETAT_SITE.get(e, "État inconnu")
        services = f"{n} service{'s' if n > 1 else ''}" if n else ""
        if e == "ok" and ms is not None:
            self.volet.entete.set_resume("  ·  ".join(x for x in (etat_txt, services) if x), None, f"{F.nombre(ms)} ms")
        else:
            self.volet.entete.set_resume(services, None if e == "ok" else e, etat_txt)
        self.volet.signaler(e in ("panne", "vide", "reseau", "gardien") or suivi is not None)


class PageSites(Page):
    titre = "Sites"
    sous_titre = "Un clic sur un site : temps de réponse, services, Allumer / Éteindre / Relancer"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grille = Mosaique()
        self.colonne.addWidget(self.grille)
        from .actions import CarteOrdres
        self.ordres = CarteOrdres(lambda c: c in self.cartes_sites)
        self.colonne.addWidget(self.ordres)
        self.colonne.addStretch(1)
        self.cartes_sites = {}
        # v0.9 (J10 lot D) : /v2/latence lu page affichée seulement ; /v2/certificats toutes les heures (alerte)
        from .latence import SuiviLatence
        self.latence = self.certificats = None
        self.suivi_latence = SuiviLatence(lambda: getattr(self.window(), "cnx", None), self)
        self.suivi_latence.latence_recue.connect(self.poser_latence)
        self.suivi_latence.certificats_recus.connect(self.poser_certificats)
        self.suivi_latence.echec.connect(lambda quoi, m: quoi == "latence" and [
            c.latence.erreur_latence(m) for c in self.cartes_sites.values()])

    def poser_latence(self, d):
        self.latence = d
        for sid, c in self.cartes_sites.items():
            c.latence.set_latence(d, sid)

    def poser_certificats(self, d):
        self.certificats = d
        for sid, c in self.cartes_sites.items():
            c.latence.set_certificat(d["sites"].get(sid))
        zn = getattr(self.window(), "zone_notif", None)
        if zn is not None and hasattr(zn, "certificats_recus"):
            zn.certificats_recus(d)

    def _periode_latence(self, h):
        for c in self.cartes_sites.values():
            c.latence.choisir_h(h)
        self.suivi_latence.changer_h(h)

    def showEvent(self, e):
        super().showEvent(e)
        self.suivi_latence.demarrer()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.suivi_latence.arreter()

    def cartes(self):
        return [*self.grille.tuiles(), self.ordres]

    def maj(self, etat):
        super().maj(etat)
        ids = [s["id"] for s in etat["sites"]]
        if list(self.cartes_sites) != ids:
            self.grille.vider()
            self.cartes_sites = {}
            for i in ids:
                c = CarteSite()
                c.action.connect(self.action.emit)
                c.latence.periode_changee.connect(self._periode_latence)   # v0.9 (J10 lot D)
                if self.latence is not None:
                    c.latence.set_latence(self.latence, i)
                if self.certificats is not None:
                    c.latence.set_certificat(self.certificats["sites"].get(i))
                self.cartes_sites[i] = c
                self.grille.ajouter(c)
            self.suivi_latence.demarrer_certificats()
        services = {s["nom"]: s for s in etat["services"]}
        ref = reference(etat)
        etats = {}
        for s in etat["sites"]:
            e = etats[s["id"]] = etat_du_site(s, etat, self)
            c = self.cartes_sites[s["id"]]
            c._hors_ligne = self.hors_ligne
            c.maj(s, services, ref, e, self.gestion.suivi(s["id"]) if self.gestion else None)
        if self.gestion is not None:
            self.ordres.maj(self.gestion, etat)
        # le plus grave d'abord (panne, page vide, réseau, gardien, travaux, éteint), sinon l'ordre du relais
        ordre = [self.cartes_sites[s["id"]] for s in sorted(etat["sites"], key=lambda s: GRAVITE.get(etats[s["id"]], 6))]
        if ordre != self.grille.elements:
            self.grille.elements = ordre
            self.grille._placer(force=True)

    def suivi_change(self, cible):
        if self.etat is not None and cible in self.cartes_sites:
            self.maj(self.etat)


# ---------------------------------------------------------------------------------------------- services
TEXTE_ACTIF = {"ok": "actif", "panne": "en échec", "arret": "arrêté", "transition": "en cours", "inconnu": "inconnu"}
TEXTE_DEMARRAGE = {"enabled": "auto", "disabled": "manuel", "static": "statique", "masked": "masqué",
                   "indirect": "indirect", "generated": "généré"}


class DetailService(PanneauPlat):
    """Service : petite tuile « ● nom / actif / 5 j » ; ouverte : port, mémoire, démarrage, Relancer (1.6)."""
    action = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pastille = Pastille("inconnu", 11)
        self.nom = texte("", 14, DB)
        self.cadenas = Icone("cadenas", 15, nue=True)
        self.cadenas.setToolTip("Protégé : jamais piloté depuis l'appli (terminal web, relais)")
        # « Relancer » seul (Q3) : devis-gardien, cloud-ensemble, tailscale-*
        self.b_relancer = Bouton("Relancer", "normal", "rafraichir", petit=True)
        self.b_relancer.setToolTip("Relancer ce service (avec confirmation)")
        self.b_relancer.clicked.connect(lambda: self.action.emit(self.property("nom"), "relancer"))
        self.entete = TuileVolet(self.nom, gauche=self.pastille, droite=(self.cadenas,), petite=True)
        self.entete.titre_panneau = texte("", 14, DB)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 12, 18, 12)
        v.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(self.entete.titre_panneau, 1)
        h.addWidget(self.b_relancer)
        v.addLayout(h)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.port = texte("", 12.5, role="discret")
        self.port.setFont(theme.police_mono(12.5))
        self.barre_mem = Barre(5, seuils=(2, 2))
        self.barre_mem.setFixedWidth(90)
        self.memoire = texte("", 12.5, DB, chiffres=True)
        self.demarrage = Puce("")
        self.lib_port = texte("Port", 12.5, role="tres_discret")
        for w in (self.lib_port, self.port, 14, texte("Mémoire", 12.5, role="tres_discret"), self.barre_mem, self.memoire,
                  14, texte("Démarrage", 12.5, role="tres_discret"), self.demarrage):
            h.addSpacing(w) if isinstance(w, int) else h.addWidget(w)
        h.addStretch(1)
        v.addLayout(h)
        self.volet = Volet(self, self.entete, self)

    def set(self, s, ref, mem_max, permis=(), suivi=None, hors_ligne=False):
        e = etat_service(s)
        texte_etat = TEXTE_ACTIF.get(e, s["actif"] or "—")
        ton_etat = e
        if suivi is not None:
            if suivi.actif:
                e, ton_etat = "transition", ("gardien" if suivi.etape == "pris" else "info")
                texte_etat = "relance…" if suivi.etape == "pris" else "ordre…"
            elif suivi.etape == "fini" and suivi.ok:
                texte_etat, ton_etat = "relancé", "ok"
            else:
                texte_etat, ton_etat = "échec", "panne"
        self.pastille.set_ton("gardien" if suivi is not None and suivi.etape == "pris" else e)
        self.nom.setText(s["nom"])
        self.cadenas.setVisible(s["nom"] in ("terminal", "relais"))
        from .actions import texte_suivi
        self.entete.setToolTip(texte_suivi(suivi) if suivi else "")
        self.b_relancer.setVisible("relancer" in permis)
        self.b_relancer.setEnabled(not hors_ligne and not (suivi is not None and suivi.actif))
        sec = F.secondes_depuis(s["depuis"], ref)
        self.entete.set_resume(texte_etat + (f"  ·  {F.duree(sec, court=True)}" if sec is not None else ""),
                               None if ton_etat == "ok" and suivi is None else ton_etat)
        self.port.setText(str(s["port"]) if s["port"] is not None else "aucun")
        mo = s["memoire_mo"]
        self.memoire.setText(f"{F.nombre(mo)} Mo" if mo is not None else "—")
        self.barre_mem.set(mo / mem_max if mo is not None and mem_max else None)
        d = s["demarrage"]
        self.demarrage.set(TEXTE_DEMARRAGE.get(d, d or "—"))
        self.demarrage.setVisible(d is not None)


class SectionServices(Verre):
    def __init__(self, titre, icone="services", parent=None):
        super().__init__(parent, survol=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.lignes = Mosaique(petite=True)
        v.addWidget(self.lignes)
        self._l = []
        rendre_repliable(self, titre, icone).serre = True

    action = Signal(str, str)

    def maj(self, services, ref, mem_max, etat=None, gestion=None, hors_ligne=False):
        if [l.property("nom") for l in self._l] != [s["nom"] for s in services]:
            self.lignes.vider()
            self._l = []
            for s in services:
                l = DetailService()
                l.setProperty("nom", s["nom"])
                l.action.connect(self.action.emit)
                self._l.append(l)
            self.lignes.ajouter(*self._l)
        for l, s in zip(self._l, services):
            l.set(s, ref, mem_max, sens_permis_service(s["nom"], etat) if etat else (),
                  # suivi d'un ordre seulement pour les services « Relancer seul » : « orbit » ou « devis » sont
                  # aussi des noms de sites, leur suivi appartient à la carte du site
                  gestion.suivi(s["nom"]) if gestion and s["nom"] in SERVICES_RELANCER else None, hors_ligne)
        ok = sum(1 for s in services if etat_service(s) == "ok")
        autres = len(services) - ok
        self.volet.entete.set_resume(f"{autres} à voir" if autres else "tous actifs", "attention" if autres else None,
                                     f"{ok}/{len(services)}")
        self.volet.entete.points.set([etat_service(s) for s in services])
        ordre = gestion is not None and any(s["nom"] in SERVICES_RELANCER and gestion.suivi(s["nom"]) for s in services)
        self.volet.montrer(services)
        self.volet.signaler(autres > 0 or ordre)


class PageServices(Page):
    titre = "Services"
    sous_titre = "Services de Louis et services système ; un clic sur une tuile pour le détail"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.utilisateur = SectionServices("Services de Louis")
        self.systeme = SectionServices("Services système", "linux")
        self.utilisateur.action.connect(self.action.emit)
        self.grille = Mosaique()
        self.grille.ajouter(self.utilisateur, self.systeme)
        self.colonne.addWidget(self.grille)
        from .actions import CarteOrdres
        from .client import SERVICES_RELANCER
        self.ordres = CarteOrdres(lambda c: c in SERVICES_RELANCER)
        self.colonne.addWidget(self.ordres)
        self.colonne.addStretch(1)

    def cartes(self):
        return [*self.grille.tuiles(), self.ordres]

    def maj(self, etat):
        super().maj(etat)
        ref = reference(etat)
        sv = etat["services"]
        mem_max = max([s["memoire_mo"] for s in sv if s["memoire_mo"] is not None] + [1])
        self.utilisateur.maj([s for s in sv if s["portee"] != "systeme"], ref, mem_max, etat, self.gestion,
                             self.hors_ligne)
        self.systeme.maj([s for s in sv if s["portee"] == "systeme"], ref, mem_max)
        if self.gestion is not None:
            self.ordres.maj(self.gestion, etat)
        self.ordres.setVisible(bool(self.gestion and any(c in self.ordres_cibles() for c in self.gestion.suivis))
                               or any(a["cible"] in self.ordres_cibles() for a in etat.get("dernieres_actions", [])))

    @staticmethod
    def ordres_cibles():
        from .client import SERVICES_RELANCER
        return SERVICES_RELANCER

    def suivi_change(self, cible):
        if self.etat is not None and cible in self.ordres_cibles():
            self.maj(self.etat)


# ---------------------------------------------------------------------------------------------- tailscale
# Valeurs du serveur réel (décision E4 / C5, jalon J1) : role ∈ serveur | appareil
ROLES = {"serveur": "serveur", "appareil": "appareil"}


class RoutePubliee(QWidget):
    """« atelier.tailnet-exemple.ts.net → 8000 » : l'hôte se coupe par « … », le port reste toujours visible."""

    def __init__(self, brut, parent=None):
        super().__init__(parent)
        self.setProperty("brut", brut)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        gauche, _, droite = brut.replace("https://", "").partition(" -> ")
        self.hote = LabelElide(gauche)
        self.hote.setFont(theme.police_mono(12))
        h.addWidget(self.hote, 1)
        if droite:
            self.port = texte("→  " + droite, 12, DB)
            self.port.setFont(theme.police_mono(12))
            definir_role(self.port, "etiquette")
            h.addWidget(self.port)


class CarteAppareil(PanneauPlat):
    """Appareil Tailscale : petite tuile « ● nom / En ligne depuis 7 j » ; ouverte : adresse, présence, publié (1.6)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pastille = Pastille("inconnu", 11)
        self.nom = texte("", 14, DB)
        self.ic = Icone("linux", 16, nue=True)
        self.entete = TuileVolet(self.nom, gauche=self.pastille, droite=(self.ic,), petite=True)
        self.entete.titre_panneau = texte("", 14, DB)
        self.etat = self.entete.resume
        vc = QVBoxLayout(self)
        vc.setContentsMargins(18, 12, 18, 12)
        vc.setSpacing(4)
        vc.addWidget(self.entete.titre_panneau)
        self.ip = LabelElide("")
        definir_role(self.ip, "discret")
        self.ip.setFont(theme.police_mono(12.5))
        self.presence = texte("", 12.5, role="discret", retour=True)     # v0.8 (J9 lot C) : présence
        vc.addWidget(self.ip)
        vc.addWidget(self.presence)
        self.bloc_publie = QWidget()
        self.publie = QVBoxLayout(self.bloc_publie)
        self.publie.setContentsMargins(0, 4, 0, 0)
        self.publie.setSpacing(3)
        vc.addWidget(self.bloc_publie)
        self.volet = Volet(self, self.entete, self)
        self._pub = []

    def maj(self, a, ref):
        os_ = (a["os"] or "").lower()
        nom_ic = "windows" if "windows" in os_ else "telephone" if os_ in ("ios", "android") else "linux"
        en = a["en_ligne"]
        ton = "ok" if en else ("arret" if en is False else "inconnu")
        self.ic.set(nom_ic, "ok" if a["role"] == "serveur" and en else None)
        self.nom.setText(a["nom"])
        self.ip.setText(a["ip"] or "IP inconnue")
        self.ic.setToolTip(a["os"] or "système inconnu")
        self.pastille.set_ton(ton)
        from .presence import textes as textes_presence          # v0.8 (J9 lot C) : en ligne depuis / vu il y a
        t_etat, t_detail, t_aide = textes_presence(a, ref)
        # hors ligne : gris pour un PC ou un téléphone (normal), rouge pour un appareil du serveur
        self.entete.set_resume(t_etat, "panne" if a["role"] == "serveur" and en is False else None)
        self.etat.setToolTip(t_aide)
        self.presence.setText(t_detail)
        self.presence.setVisible(bool(t_detail))
        if [l.property("brut") for l in self._pub] != a["publie"]:
            for l in self._pub:
                l.setParent(None)
                l.deleteLater()
            self._pub = []
            for x in a["publie"]:
                l = RoutePubliee(x)
                self.publie.addWidget(l)
                self._pub.append(l)
        self.bloc_publie.setVisible(bool(a["publie"]))


class GroupeAppareils(Verre):
    def __init__(self, titre, icone, parent=None):
        super().__init__(parent, survol=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.grille = Mosaique(petite=True)
        v.addWidget(self.grille)
        rendre_repliable(self, titre, icone).serre = True

    @property
    def elements(self):
        return self.grille.elements

    def ajouter(self, w):
        self.grille.ajouter(w)

    def vider(self):
        self.grille.vider()

    def resumer(self, liste):
        ok = sum(1 for a in liste if a["en_ligne"])
        souci = any(a["role"] == "serveur" and a["en_ligne"] is False for a in liste)
        self.volet.entete.set_resume("en ligne", "attention" if souci else None, f"{ok}/{len(liste)}")
        self.volet.entete.points.set(["ok" if a["en_ligne"] else "panne" if a["role"] == "serveur" else "arret"
                                      for a in liste])
        self.volet.montrer(liste)
        self.volet.signaler(souci)


class PageTailscale(Page):
    titre = "Tailscale"
    sous_titre = "Réseau privé : appareils, adresses publiées, DNS du serveur"

    def __init__(self, parent=None):
        super().__init__(parent)
        # 1.6 : plus de bandeau, une tuile « Réseau » (appareils, adresses publiées et DNS dans son panneau)
        self.tete = Verre(padding=(26, 20, 26, 20), survol=False)
        h = QHBoxLayout(self.tete)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(36)
        self.c_ligne = Chiffre("Appareils en ligne", 30)
        self.c_publie = Chiffre("Adresses publiées", 30)
        self.c_dns = Chiffre("DNS du serveur", 30)
        h.addWidget(self.c_ligne)
        h.addWidget(self.c_publie)
        h.addWidget(self.c_dns)
        rendre_repliable(self.tete, "Réseau privé", "tailscale").serre = True
        self.serveurs = GroupeAppareils("Appareils serveur", "serveur")
        self.appareils = GroupeAppareils("Autres appareils", "telephone")
        from .vitesse import CarteVitesse             # v0.7 lot 1 : test de vitesse PC -> serveur
        self.vitesse = CarteVitesse(lambda: getattr(self.gestion, "cnx", None))
        self.grille = Mosaique()
        self.grille.ajouter(self.tete, self.serveurs, self.appareils, self.vitesse)
        self.colonne.addWidget(self.grille)
        self.colonne.addStretch(1)
        self.cartes_app = {}
        self._noms = None

    def cartes(self):
        return self.grille.tuiles()

    def maj(self, etat):
        super().maj(etat)
        ts = etat["tailscale"]
        ok, n = appareils_en_ligne(etat)
        # C12 : plus de nom écrit en dur. Appareil du serveur = celui qui porte systeme.nom, sinon le premier
        # role=serveur (le relais met le tailscaled système du PC en tête de liste)
        principal = serveur_principal(etat)
        if principal is None:
            bas = "serveur absent !"
        else:
            bas = f"dont le serveur {principal['nom']}" if principal["en_ligne"] else f"{principal['nom']} hors ligne !"
        self.c_ligne.set(f"{ok}/{n}", bas, None)
        nb = sum(len(a["publie"]) for a in ts["appareils"])
        self.c_publie.set(str(nb), "par tailscale serve")
        if ts["dns_ok"] is True:
            self.c_dns.set("OK", ts["dns"] or "", "ok")
        elif ts["dns_ok"] is False:
            self.c_dns.set("À revoir", (ts["dns"] or "") + " (réécrit par la box ?)", "attention")
        else:
            self.c_dns.set("—", ts["dns"] or "mesure impossible", None)
        dns = {True: "DNS OK", False: "DNS à revoir"}.get(ts["dns_ok"], "DNS non mesuré")
        self.tete.volet.entete.set_resume(f"appareils en ligne  ·  {dns}", "attention" if ts["dns_ok"] is False else None,
                                          f"{ok}/{n}")
        self.tete.volet.signaler(ts["dns_ok"] is False)
        noms = [(a["nom"], a["role"] == "serveur") for a in ts["appareils"]]
        if self._noms != noms:
            self._noms = noms
            self.serveurs.vider()
            self.appareils.vider()
            self.cartes_app = {}
            for a in ts["appareils"]:
                c = CarteAppareil()
                self.cartes_app[a["nom"]] = c
                (self.serveurs if a["role"] == "serveur" else self.appareils).ajouter(c)
        ref = reference(etat)
        for a in ts["appareils"]:
            self.cartes_app[a["nom"]].maj(a, ref)
        for groupe, liste in ((self.serveurs, [a for a in ts["appareils"] if a["role"] == "serveur"]),
                              (self.appareils, [a for a in ts["appareils"] if a["role"] != "serveur"])):
            groupe.resumer(liste)


# ---------------------------------------------------------------------------------------------- serveur / ssh
class PageServeur(Page):
    titre = "Machine"
    sous_titre = "Ressources, réseau, contrôles, sauvegardes et serveur ssh ; un clic ouvre le détail"

    def __init__(self, parent=None):
        super().__init__(parent)
        # ssh
        self.c_ssh = Verre(padding=(24, 20, 24, 20))
        v = QVBoxLayout(self.c_ssh)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.ssh_etat = texte("—", 20, B)
        self.ssh_pastille = Pastille("inconnu", 11, vivant=True)
        v.addLayout(ligne(self.ssh_etat, self.ssh_pastille, None, espace=4))
        v.addSpacing(12)
        self.ssh_port = Chiffre("Port", 26)
        self.ssh_ecoute = Chiffre("Écoute", 26)
        self.ssh_sessions = Chiffre("Sessions", 26)
        v.addLayout(ligne(self.ssh_port, self.ssh_ecoute, self.ssh_sessions, espace=16))
        v.addSpacing(14)
        self.k_ssh_ip = Cle("tailscale", "Adresse Tailscale")
        self.k_ssh_service = Cle("services", "Service systemd « ssh »")
        self.k_ssh_mesure = Cle("horloge", "Mesuré à")
        for i, k in enumerate((self.k_ssh_ip, self.k_ssh_service, self.k_ssh_mesure)):
            v.addWidget(Separateur())
            v.addWidget(k)
        v.addStretch(1)
        # machine
        self.c_machine = Verre(padding=(24, 20, 24, 14))
        vm = QVBoxLayout(self.c_machine)
        vm.setContentsMargins(0, 0, 0, 0)
        vm.setSpacing(0)
        self.m_nom = texte("—", 20, B)
        vm.addWidget(self.m_nom)
        vm.addSpacing(8)
        self.k_allume = Cle("horloge", "Allumé depuis")
        self.k_charge = Cle("eclair", "Charge (1 / 5 / 15 min)")
        self.k_temp = Cle("thermo", "Température")
        self.k_conso = Cle("eclair", "Consommation")
        self.k_bat = Cle("batterie", "Batterie")
        self.k_linger = Cle("cle", "Services sans session (linger)")
        self.k_capot = Cle("linux", "Capot fermé")
        for i, k in enumerate((self.k_allume, self.k_charge, self.k_temp, self.k_conso, self.k_bat, self.k_linger,
                               self.k_capot)):
            if i:
                vm.addWidget(Separateur())
            vm.addWidget(k)
        rendre_repliable(self.c_ssh, "Serveur ssh", "terminal")
        from .acces_devis import CarteAccesDevis          # 1.7 : adresse https et jeton du site de devis
        self.c_acces = CarteAccesDevis()
        rendre_repliable(self.c_machine, "Machine", "linux")
        # ressources
        self.c_res = Verre(padding=(20, 18, 20, 12), survol=False)
        vr = QVBoxLayout(self.c_res)
        vr.setContentsMargins(0, 0, 0, 0)
        self.g_res = GrilleSouple(128, 0, 4)
        self.j_cpu = Jauge("Processeur", 100)
        self.j_ram = Jauge("Mémoire", 100)
        self.j_swap = Jauge("Swap", 100, seuils=(.5, .8))
        self.j_disque = Jauge("Disque", 100)
        for j in (self.j_cpu, self.j_ram, self.j_swap, self.j_disque):
            self.g_res.ajouter(j)
        vr.addWidget(self.g_res)
        rendre_repliable(self.c_res, "Ressources", "ensemble")
        # v0.8 (J9 lot B) : gourmands du moment + réseau (GET /v2/processus, /v2/reseau), lus seulement page affichée
        from .ressources import CarteGourmands, CarteReseau, SuiviRessources
        self.c_gourmands = CarteGourmands()
        self.c_reseau = CarteReseau()
        self.suivi_ressources = SuiviRessources(lambda: getattr(self.window(), "cnx", None), self)
        self.suivi_ressources.processus_recu.connect(self.c_gourmands.set)
        self.suivi_ressources.reseau_recu.connect(self.c_reseau.set)
        self.suivi_ressources.echec.connect(lambda quoi, m: (self.c_gourmands if quoi == "processus" else self.c_reseau).erreur(m))
        self.c_reseau.periode_changee.connect(self.suivi_ressources.changer_h)
        # contrôles (contrat v2 : terminal protégé, relais en écoute, Ensemble, index :80, page d'Orbit)
        self.c_ctrl = Verre(padding=(24, 18, 24, 14), survol=False)
        vc = QVBoxLayout(self.c_ctrl)
        vc.setContentsMargins(0, 0, 0, 0)
        vc.setSpacing(4)
        self.g_ctrl = GrilleSouple(300, 0, 2)
        vc.addWidget(self.g_ctrl)
        self._ctrl = {}
        rendre_repliable(self.c_ctrl, "Contrôles", "dns")
        # sauvegardes
        self.c_sauv = Verre(padding=(24, 18, 24, 14), survol=False)
        vs = QVBoxLayout(self.c_sauv)
        vs.setContentsMargins(0, 0, 0, 0)
        vs.setSpacing(0)
        self.l_sauv = QVBoxLayout()
        self.l_sauv.setSpacing(0)
        vs.addLayout(self.l_sauv)
        self._sauv = []
        rendre_repliable(self.c_sauv, "Sauvegardes", "sauvegarde")
        # v0.7 lot 1 : carte détaillée (GET /v2/sauvegardes) ; remplace la carte ci-dessus dès que la route répond
        from .sauvegardes import CarteSauvegardes
        self.c_sauv2 = CarteSauvegardes()
        self.c_sauv2.volet.montrer(False)
        self.grille = Mosaique()
        self.grille.ajouter(self.c_machine, self.c_res, self.c_gourmands, self.c_reseau, self.c_ctrl, self.c_sauv,
                            self.c_sauv2, self.c_ssh, self.c_acces)
        self.colonne.addWidget(self.grille)
        self.colonne.addStretch(1)

    def cartes(self):
        return self.grille.tuiles()

    def showEvent(self, e):          # v0.8 (J9 lot B) : relais interrogé seulement quand la page est affichée
        super().showEvent(e)
        self.suivi_ressources.demarrer()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.suivi_ressources.arreter()

    def poser_sauvegardes(self, d):
        """v0.7 lot 1 : résultat de GET /v2/sauvegardes (SuiviSauvegardes de la fenêtre)."""
        self.c_sauv2.set(d)
        self.c_sauv2.volet.montrer(True)
        self.c_sauv.volet.montrer(False)

    def maj(self, etat):
        super().maj(etat)
        ssh = etat["ssh"]
        a = ssh["actif"]
        ton = "ok" if a == "active" else ("panne" if a in ("failed", "inactive") else "inconnu")
        self.ssh_etat.setText({"active": "Actif", "failed": "En échec", "inactive": "Arrêté"}.get(a, a or "Inconnu"))
        definir_ton(self.ssh_etat, ton)
        self.ssh_pastille.set_ton(ton)
        self.c_ssh.definir_teinte(theme.ton(ton) if ton == "panne" else None)
        self.ssh_port.set(str(ssh["port"]) if ssh["port"] is not None else "—", "TCP")
        e = ssh["ecoute"]
        self.ssh_ecoute.set("Oui" if e else ("Non" if e is False else "—"), "port ouvert" if e else "",
                            "ok" if e else ("panne" if e is False else None))
        s = ssh["sessions"]
        self.ssh_sessions.set(str(s) if s is not None else "—", "ouvertes" if s is not None else "")
        self.c_ssh.volet.entete.set_resume("  ·  ".join(x for x in (
            f"port {ssh['port']}" if ssh["port"] is not None else "",
            f"{s} session{'s' if s > 1 else ''}" if s is not None else "") if x),
            None if ton == "ok" else ton, self.ssh_etat.text())
        self.c_ssh.volet.signaler(ton == "panne" or e is False)
        serveur = serveur_principal(etat)
        self.k_ssh_ip.set((serveur["ip"] or "—") if serveur else "—")
        svc = next((x for x in etat["services"] if x["nom"] in ("ssh", "sshd")), None)
        if svc:
            sec = F.secondes_depuis(svc["depuis"], reference(etat))
            e_svc = etat_service(svc)
            self.k_ssh_service.set(TEXTE_ACTIF.get(e_svc, "—") + (f" depuis {F.duree(sec, court=True)}" if sec is not None else ""),
                                   e_svc if e_svc != "ok" else "ok")
        else:
            self.k_ssh_service.set("—")
        self.k_ssh_mesure.set(F.heure(etat["heure"]))
        sy = etat["systeme"]
        self.m_nom.setText(sy["nom"] or "—")
        self.k_allume.set(F.duree(sy["demarre_depuis_s"]))
        ch = sy["charge"]
        # réserve 2 de J1 : nombre de cœurs par coeurs_de() (cœurs physiques, repli sur les fils)
        nb = coeurs_de(sy) if (sy["coeurs"] or sy["fils"]) else None
        txt_coeurs = ""
        if nb:
            txt_coeurs = f"   ({nb} cœur{'s' if nb > 1 else ''}" + (f", {sy['fils']} fils)" if sy["fils"] and sy["coeurs"] else ")")
        self.k_charge.set("  ".join(F.nombre(x, 2) for x in ch) + txt_coeurs if ch[0] is not None else "—")
        tc = sy["temperature_c"]
        self.k_temp.set(f"{F.nombre(tc, 1)} °C" if tc is not None else "—",
                        None if tc is None or tc < 70 else ("panne" if tc >= 80 else "attention"))
        w = sy["conso_w"]
        self.k_conso.set(f"{F.nombre(w, 1)} W" if w is not None else "—")
        self.k_conso.setToolTip(INFOBULLE_CONSO if w is None else "Consommation du PC, mesurée sur batterie")
        b = sy["batterie"]
        if b and b["niveau"] is not None:
            sens = SENS_BATTERIE.get(b["etat"], b["etat"] or "")
            self.k_bat.set(f"{b['niveau']} %  ·  {sens}", "panne" if b["niveau"] < 15 else
                           ("attention" if b["etat"] == "decharge" else None))
        else:
            self.k_bat.set("—")
        lg = sy["linger"]
        self.k_linger.set("Oui" if lg else ("Non" if lg is False else "—"), "ok" if lg else ("panne" if lg is False else None))
        cap = sy["capot"]
        self.k_capot.set({"ignore": "Ignoré (reste allumé)"}.get(cap, cap or "—"),
                         "ok" if cap == "ignore" else ("attention" if cap else None))
        # 1.6 : résumé et ouverture d'office (batterie faible, chaleur, linger ou capot mal réglés)
        chaud = tc is not None and tc >= 70
        vide = bool(b and b["niveau"] is not None and b["niveau"] < 15 and b["etat"] != "charge")
        souci = chaud or vide or lg is False or bool(cap and cap != "ignore")
        self.c_machine.volet.entete.set_resume("  ·  ".join(x for x in (
            f"allumé depuis {F.duree(sy['demarre_depuis_s'], court=True)}" if sy["demarre_depuis_s"] is not None else "",
            f"batterie {b['niveau']} %" if b and b["niveau"] is not None else "") if x),
            "attention" if souci else None, f"{F.nombre(tc, 0)} °C" if tc is not None else "—")
        self.c_machine.volet.signaler(souci)
        # ressources
        charge, coeurs = ch[0], coeurs_de(sy)
        if charge is not None:
            self.j_cpu.set(min(1.0, charge / coeurs), f"{round(charge / coeurs * 100)} %",
                           f"{F.nombre(charge, 2)} sur {coeurs} cœur{'s' if coeurs > 1 else ''}")
        else:
            self.j_cpu.set(None, "—")
        for j, d, unite in ((self.j_ram, sy["ram_mo"], "Mo"), (self.j_swap, sy["swap_mo"], "Mo"),
                            (self.j_disque, sy["disque_go"], "Go")):
            fr = F.pourcent(d["utilise"], d["total"])
            if fr is None:
                j.set(None, "—")
            elif unite == "Mo":
                j.set(fr, f"{round(fr * 100)} %", f"{F.nombre(d['utilise'] / 1024, 1)} / {F.nombre(d['total'] / 1024, 1)} Go")
            else:
                j.set(fr, f"{round(fr * 100)} %", f"{d['utilise']} / {d['total']} Go")
        fr_ram, fr_disque = (F.pourcent(sy[k]["utilise"], sy[k]["total"]) for k in ("ram_mo", "disque_go"))
        plein = any(x is not None and x >= .9 for x in (fr_ram, fr_disque))
        self.c_res.volet.entete.set_resume("  ·  ".join(x for x in (
            f"mémoire {round(fr_ram * 100)} %" if fr_ram is not None else "",
            f"disque {round(fr_disque * 100)} %" if fr_disque is not None else "") if x),
            "attention" if plein else None, f"{round(charge / coeurs * 100)} %" if charge is not None else "—")
        self.c_res.volet.signaler(plein)
        self.c_acces.set(etat["sites"])
        # contrôles
        ctrl = etat.get("controles") or []
        if list(self._ctrl) != [c["id"] for c in ctrl]:
            self.g_ctrl.vider()
            self._ctrl = {}
            for c in ctrl:
                l = LigneControle()
                self._ctrl[c["id"]] = l
                self.g_ctrl.ajouter(l)
        for c in ctrl:
            self._ctrl[c["id"]].set(c)
        bons = sum(1 for c in ctrl if c["ok"] is True)
        mauvais = sum(1 for c in ctrl if c["ok"] is False)
        self.c_ctrl.volet.entete.set_resume(f"conformes  ·  {mauvais} à voir" if mauvais else "conformes  ·  tout va bien",
                                            "attention" if mauvais else None, f"{bons}/{len(ctrl)}")
        self.c_ctrl.volet.signaler(mauvais > 0)
        self.c_ctrl.definir_teinte(theme.ton("attention") if mauvais else None)
        self.c_ctrl.volet.montrer(ctrl)
        # sauvegardes
        sv = etat["sauvegardes"]
        # C7 : comparer le nombre de lignes (Cle), pas len(self._sauv) qui compte aussi les séparateurs
        if sum(1 for w in self._sauv if isinstance(w, Cle)) != len(sv):
            for w in self._sauv:
                w.setParent(None)
                w.deleteLater()
            self._sauv = []
            for i, _ in enumerate(sv):
                if i:
                    sep = Separateur()
                    self.l_sauv.addWidget(sep)
                    self._sauv.append(sep)
                k = Cle("sauvegarde", "")
                self.l_sauv.addWidget(k)
                self._sauv.append(k)
        ref = reference(etat)
        cles = [w for w in self._sauv if isinstance(w, Cle)]
        noms_sites = {s["id"]: s["nom"] for s in etat["sites"]}  # C2 / C5 : site = id de sites[]
        for k, x in zip(cles, sv):
            k.lib.setText(f"{noms_sites.get(x['site'], x['site'])}  ·  {F.taille(x['taille_o'])}")
            sec = F.secondes_depuis(x["derniere"], ref)
            k.set(F.date_courte(x["derniere"]) + (f"  ({F.il_y_a(x['derniere'], ref)})" if sec is not None else ""),
                  "attention" if sec is not None and sec > 3 * 86400 else None)
        vieilles = sum(1 for x in sv if (F.secondes_depuis(x["derniere"], ref) or 0) > 3 * 86400)
        self.c_sauv.volet.entete.set_resume(f"{vieilles} à regarder" if vieilles else "toutes à jour",
                                            "attention" if vieilles else None, f"{len(sv) - vieilles}/{len(sv)}")
        self.c_sauv.volet.signaler(vieilles > 0)
        self.c_sauv.volet.montrer(bool(sv) and self.c_sauv2.donnees is None)


class LigneControle(QWidget):
    """« ● Terminal web (local) ........ 403 attendu 403 »."""

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 6, 18, 6)
        h.setSpacing(10)
        self.pastille = Pastille("inconnu", 8)
        self.lib = LabelElide("")
        self.lib.setFont(theme.police(13.5))
        self.val = texte("", 13, DB, chiffres=True)
        self.val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.pastille)
        h.addWidget(self.lib, 1)
        h.addWidget(self.val)

    def set(self, c):
        ok = c["ok"]
        ton = "ok" if ok else ("panne" if ok is False else "inconnu")
        self.pastille.set_ton(ton)
        self.lib.setText(c["libelle"])
        att = c["attendu"]
        att_txt = {"ecoute": "en écoute", "non vide": "non vide"}.get(att, str(att) if att is not None else "—")
        if c["code"] is not None:
            vu = str(c["code"])
        elif ok is True and isinstance(att, str):
            vu = att_txt
        else:
            vu = "—"
        self.val.setText(vu if ok else f"{vu}  (attendu {att_txt})")
        self.val.setToolTip(f"attendu : {att_txt}")
        definir_ton(self.val, None if ok else ("panne" if ok is False else "inconnu"))


def bloc_widget(layout):
    w = QWidget()
    layout.setContentsMargins(0, 0, 0, 0)
    w.setLayout(layout)
    return w


# ---------------------------------------------------------------------------------------------- bientôt
class PageBientot(Page):
    def __init__(self, titre, sous_titre, icone, message, etape, parent=None):
        super().__init__(parent)
        self.titre = titre
        self.sous_titre = sous_titre
        self.carte = Verre(padding=(40, 34, 40, 34), survol=False)
        self.carte.setFixedWidth(540)
        v = QVBoxLayout(self.carte)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        ic = Icone(icone, 64)
        v.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addSpacing(6)
        e = etiquette(etape)
        e.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(e)
        t = texte("Bientôt ici", 24, B)
        t.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(t)
        m = texte(message, 14, role="discret", retour=True)
        m.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        m.setFixedWidth(540 - 2 * 40 - Verre.OMBRE[0] - Verre.OMBRE[2])   # hauteur des lignes calculée juste
        v.addWidget(m)
        self.extra = QVBoxLayout()
        self.extra.setSpacing(8)
        v.addLayout(self.extra)
        self.colonne.addStretch(1)
        self.colonne.addWidget(self.carte, 0, Qt.AlignmentFlag.AlignHCenter)
        self.colonne.addStretch(2)
        self.ajuster()

    def showEvent(self, e):
        super().showEvent(e)
        self.ajuster()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.ajuster()

    def ajuster(self):
        """Les textes à la ligne : hauteur calculée pour la largeur fixe (sinon Qt la sous-estime)."""
        h = self.carte.layout().totalHeightForWidth(self.carte.width())
        if h > 0:
            self.carte.setMinimumHeight(h)

    def cartes(self):
        return [self.carte]


# PageCloud : app/cloud.py (J3, 02/12/2026)
