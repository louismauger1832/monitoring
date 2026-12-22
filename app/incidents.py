"""Page Incidents (J7, add-on choisi par Louis le 03/12/2026) : arrêts des 4 sites notés par les gardiens et
disponibilité en % sur 7, 30 ou 90 jours (GET /v2/incidents). Lecture seule, relue toutes les 60 s quand la page est
visible."""
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import client, formats as F, theme
from .pages import Icone, Page, ligne
from .widgets import Barre, GrilleSouple, Segments, Verre, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
PERIODES = (7, 30, 90)
CAUSES = {"panne": ("Panne", "panne"), "travaux": ("Travaux", "travaux"), "arret_volontaire": ("Arrêt voulu", "eteint"),
          "pc_eteint": ("PC éteint", "eteint"), None: ("Arrêt", "attention"), "": ("Arrêt", "attention")}


def _jour_heure(iso):
    if not iso:
        return "—"
    return f"{iso[8:10]}/{iso[5:7]} {iso[11:16]}"


def _duree(m):
    if m is None:
        return "en cours"
    m = int(round(m))
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


class CarteSite(Verre):
    def __init__(self, parent=None):
        super().__init__(parent, padding=(20, 16, 20, 14), survol=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.nom = texte("", 14.5, DB)
        self.dispo = texte("—", 26, B, chiffres=True)
        self.sous = texte("", 12, role="discret", retour=True)
        self.barre = Barre(7, seuils=(2, 2))
        v.addWidget(self.nom)
        v.addWidget(self.dispo)
        v.addWidget(self.barre)
        v.addWidget(self.sous)

    def set(self, s, jours):
        t = theme.courant()
        self.nom.setText(s["nom"])
        d = s["disponibilite"]
        self.dispo.setText(f"{F.nombre(d, 2)} %" if d is not None else "—")
        definir_ton(self.dispo, None if d is None or d >= 99.5 else "attention" if d >= 98 else "panne")
        self.barre.couleur_fixe = t["vert"] if d is None or d >= 99.5 else t["orange"] if d >= 98 else t["rouge"]
        self.barre.set((d or 0) / 100)
        depuis = s["surveille_depuis"]
        morceaux = [f"{s['nb']} arrêt{'s' if s['nb'] > 1 else ''} sur {jours} j",
                    f"{_duree(s['minutes_hors_ligne'])} hors ligne" if s["minutes_hors_ligne"] else "jamais hors ligne"]
        if depuis:
            morceaux.append(f"surveillé depuis le {depuis[8:10]}/{depuis[5:7]}")
        else:
            morceaux.append("gardien pas encore installé")
        self.sous.setText(" · ".join(morceaux))


class LigneIncident(QWidget):
    def __init__(self, site, i, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(12)
        nom_cause, ton = CAUSES.get(i["cause"], (i["cause"] or "Arrêt", "attention"))
        quand = texte(_jour_heure(i["debut"]), 13, DB, chiffres=True)
        quand.setFixedWidth(96)
        lab_site = texte(site, 13)
        lab_site.setFixedWidth(150)
        cause = texte(nom_cause, 12.5, DB)
        definir_ton(cause, ton)
        cause.setFixedWidth(104)
        action = texte(i["action"] or "", 12.5, role="discret")
        duree = texte(_duree(i["duree_min"]), 13, DB, chiffres=True)
        duree.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        duree.setFixedWidth(70)
        for w in (quand, lab_site, cause):
            h.addWidget(w)
        h.addWidget(action, 1)
        h.addWidget(duree)


class PageIncidents(Page):
    titre = "Incidents"
    sous_titre = "Arrêts des sites notés par les gardiens, disponibilité en %"
    _recu = Signal(object, str)

    def __init__(self, connexion, parent=None):
        super().__init__(parent)
        self.cnx = connexion
        self.jours = 7
        self._en_cours = False
        self._demande = 0          # numéro de la dernière demande : une réponse plus ancienne est ignorée
        self._relire = False
        # choix de la période
        self.c_tete = Verre(padding=(22, 14, 22, 14), survol=False)
        h = QHBoxLayout(self.c_tete)
        h.setContentsMargins(0, 0, 0, 0)
        self.seg = Segments([f"{j} j" for j in PERIODES], 0, 64, 34)
        self.seg.choisi.connect(self._periode)
        self.info = texte("", 12.5, role="discret")
        h.addWidget(Icone("alerte", 34))
        h.addSpacing(10)
        h.addWidget(self.info, 1)
        from . import rapport                                     # v0.8 (J9 lot C) : rapport à la demande
        from .widgets import Bouton
        self.b_rapport = Bouton("Rapport de la semaine", "normal", "journal", petit=True)
        self.b_rapport.clicked.connect(lambda: rapport.ouvrir(self.window()))
        h.addWidget(self.b_rapport)
        h.addSpacing(10)
        h.addWidget(self.seg)
        self.colonne.addWidget(self.c_tete)
        # une carte par site
        self.grille = GrilleSouple(220, 14, 4, permises=(4, 2, 1))
        self.cartes_sites = {}
        self.colonne.addWidget(self.grille)
        # liste des arrêts
        self.c_liste = Verre(padding=(22, 16, 22, 14), survol=False)
        self.v_liste = QVBoxLayout(self.c_liste)
        self.v_liste.setContentsMargins(0, 0, 0, 0)
        self.v_liste.setSpacing(0)
        self.v_liste.addWidget(etiquette("Arrêts, du plus récent au plus ancien"))
        self.vide = texte("", 13.5, role="discret", retour=True)
        self.v_liste.addWidget(self.vide)
        self.colonne.addWidget(self.c_liste)
        self.colonne.addStretch(1)
        self._lignes = []
        self._recu.connect(self._afficher)
        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(lambda: self.isVisible() and self.charger())
        self.minuteur.start(60_000)

    def cartes(self):
        return [self.c_tete, *self.grille.elements, self.c_liste]

    def showEvent(self, e):
        super().showEvent(e)
        self.charger()

    def _periode(self, i):
        self.jours = PERIODES[i]
        self.charger()

    def charger(self):
        # 03/12/2026 (testeur) : une demande pendant une autre n'est plus perdue (« 30 j » choisi pendant le
        # chargement de 7 j affichait 7 j) : elle est relancée dès la fin de la précédente.
        if not self.cnx.relais:
            return
        if self._en_cours:
            self._relire = True
            return
        self._en_cours = True
        self._demande += 1
        num, relais, jeton, jours = self._demande, self.cnx.relais, self.cnx.jeton, self.jours

        def travail():
            try:
                self._recu.emit((num, client.lire_incidents(relais, jeton, jours)), "")
            except client.ErreurRelais as e:
                self._recu.emit((num, None), e.message)
            except Exception as e:  # noqa: BLE001
                self._recu.emit((num, None), f"Erreur inattendue : {type(e).__name__}")
        threading.Thread(target=travail, daemon=True).start()

    def _afficher(self, paquet, erreur):
        num, d = paquet
        self._en_cours = False
        if self._relire:
            self._relire = False
            self.charger()               # la période a changé pendant la lecture : on relit, sans afficher l'ancienne
            return
        if num != self._demande:
            return
        if d is None:
            self.info.setText(erreur)
            definir_ton(self.info, "panne")
            return
        definir_ton(self.info, None)
        jours = d["jours"]
        self.info.setText(f"Sur les {jours} derniers jours · mis à jour à {d['heure'][11:16] if d['heure'] else '—'}")
        for s in d["sites"]:
            c = self.cartes_sites.get(s["id"])
            if c is None:
                c = self.cartes_sites[s["id"]] = CarteSite()
                self.grille.ajouter(c)
            c.set(s, jours)
        for l in self._lignes:
            self.v_liste.removeWidget(l)
            l.deleteLater()
        tous = sorted(((s["nom"], i) for s in d["sites"] for i in s["incidents"]),
                      key=lambda x: x[1]["debut"] or "", reverse=True)[:150]
        self._lignes = [LigneIncident(nom, i) for nom, i in tous]
        for l in self._lignes:
            self.v_liste.addWidget(l)
        self.vide.setVisible(not tous)
        self.vide.setText(f"Aucun arrêt noté sur les {jours} derniers jours.")
