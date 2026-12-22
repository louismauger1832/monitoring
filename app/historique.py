"""Page Historique (v0.7, lot 1, choix de Louis du 03/12/2026 « Historique des actions ») : qui (Louis via Monitoring,
Claude, un gardien), quoi, quand, avec quel résultat (GET /v2/historique?jours=). Lecture seule, relue toutes les 60 s
quand la page est visible ; la liste n'est refaite que si les données ont changé (pas de clignotement)."""
import threading
from datetime import date, datetime, timedelta

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import client
from .pages import Icone, Page, Separateur
from .widgets import GrilleSouple, LabelElide, Pastille, Puce, Segments, Verre, definir_role, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
PERIODES = (1, 7, 30, 90)
FILTRES = (None, "louis", "claude", "gardien")
QUI = {"louis": ("Louis", "info"), "claude": ("Claude", "attention"), "gardien": ("Gardien", "gardien"),
       "programme": ("Programmé", "info"),   # v0.9 (J10 lot E) : ordre d'une tâche programmée (filtre « Tous »)
       "relais": ("Relais", "gardien")}      # v0.9 (J10 lot F) : relance automatique d'un gardien (filtre « Tous »)
RESULTAT = {"ok": ("Réussi", "ok"), "echec": ("Échec", "panne"), "en_cours": ("En cours", "transition"),
            "info": ("Info", None)}
NOMS_SITES = {"devis": "Devis", "site": "Site familial", "orbit": "Orbit", "cloud": "Cloud"}
JOURS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
MAX_LIGNES = 150


def _date(iso):
    try:
        return datetime.fromisoformat(str(iso)[:19])
    except (TypeError, ValueError):
        return None


def titre_jour(d, aujourd_hui=None):
    aujourd_hui = aujourd_hui or date.today()
    if d == aujourd_hui:
        return "Aujourd'hui"
    if d == aujourd_hui - timedelta(days=1):
        return "Hier"
    return f"{JOURS[d.weekday()]} {d:%d/%m}"


def grouper(evenements, filtre=None, aujourd_hui=None):
    """[(titre du jour, [événements])] dans l'ordre reçu (du plus récent au plus ancien), filtré par « qui »."""
    groupes = []
    for e in evenements:
        if filtre and e["qui"] != filtre:
            continue
        d = _date(e["quand"])
        titre = titre_jour(d.date(), aujourd_hui) if d else "Date inconnue"
        if not groupes or groupes[-1][0] != titre:
            groupes.append((titre, []))
        groupes[-1][1].append(e)
    return groupes


class Compteur(Verre):
    def __init__(self, qui, parent=None):
        super().__init__(parent, padding=(20, 14, 20, 14), survol=False)
        nom, ton = QUI[qui]
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.pastille = Pastille(ton, 11)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.nom = texte(nom, 13, DB, role="discret")     # « Louis (Monitoring) » : 3 cartes ne tenaient plus à 1000 px
        self.setToolTip({"louis": "Ordres donnés par Louis depuis Monitoring",
                         "claude": "Mises en service, travaux et essais de Claude",
                         "gardien": "Relances automatiques, pannes vues, démarrages des gardiens"}[qui])
        self.valeur = texte("—", 26, B, chiffres=True)
        v.addWidget(self.nom)
        v.addWidget(self.valeur)
        h.addWidget(self.pastille, 0, Qt.AlignmentFlag.AlignTop)
        h.addLayout(v, 1)

    def set(self, n):
        self.valeur.setText(str(n) if n is not None else "—")


class LigneEvenement(QWidget):
    def __init__(self, e, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 7, 0, 7)
        h.setSpacing(12)
        d = _date(e["quand"])
        heure = texte(d.strftime("%H:%M") if d else "—", 13, DB, chiffres=True)
        heure.setFixedWidth(48)
        nom, ton = QUI.get(e["qui"], ("?", None))
        self.qui = Puce(nom, ton)
        self.qui.setFixedWidth(92)
        site = texte(NOMS_SITES.get(e.get("site"), e.get("site") or "Serveur"), 12.5, role="discret")
        site.setFixedWidth(96)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.quoi = LabelElide(e["quoi"])
        self.quoi.setFont(texte("", 13.5, DB).font())
        v.addWidget(self.quoi)
        self.detail = LabelElide(e.get("detail") or "")
        self.detail.setFont(texte("", 12.5).font())
        definir_role(self.detail, "discret")
        self.detail.setVisible(bool(e.get("detail")))
        v.addWidget(self.detail)
        lib, ton_r = RESULTAT.get(e["resultat"], ("Info", None))
        if e.get("duree_s") is not None and e["resultat"] in ("ok", "echec"):
            lib += f" · {int(e['duree_s'])} s"
        self.resultat = Puce(lib, ton_r)
        h.addWidget(heure)
        h.addWidget(self.qui)
        h.addWidget(site)
        h.addLayout(v, 1)
        h.addWidget(self.resultat, 0, Qt.AlignmentFlag.AlignVCenter)


class PageHistorique(Page):
    titre = "Historique"
    sous_titre = "Qui a fait quoi sur le serveur : Louis, Claude, les gardiens"
    _recu = Signal(object, str)

    def __init__(self, connexion=None, parent=None):
        super().__init__(parent)
        self.cnx = connexion
        self.jours = 7
        self.filtre = None
        self.donnees = None
        self._signature = None
        self._en_cours = False
        self._relire = False
        self._demande = 0
        # en-tête : période + filtre
        # 2 lignes (1000×700 : sur une seule, les deux choix débordaient)
        self.c_tete = Verre(padding=(22, 14, 22, 14), survol=False)
        vt = QVBoxLayout(self.c_tete)
        vt.setContentsMargins(0, 0, 0, 0)
        vt.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(Icone("horloge", 34))
        self.info = LabelElide("")
        self.info.setFont(texte("", 12.5).font())
        definir_role(self.info, "discret")
        h.addWidget(self.info, 1)
        vt.addLayout(h)
        h2 = QHBoxLayout()
        h2.setSpacing(10)
        self.seg_qui = Segments(["Tout", "Louis", "Claude", "Gardiens"], 0, 82, 34)
        self.seg_qui.choisi.connect(self._filtre)
        self.seg = Segments([f"{j} j" for j in PERIODES], 1, 56, 34)
        self.seg.choisi.connect(self._periode)
        h2.addWidget(self.seg_qui)
        h2.addStretch(1)
        h2.addWidget(self.seg)
        vt.addLayout(h2)
        self.colonne.addWidget(self.c_tete)
        # compteurs
        self.grille = GrilleSouple(200, 6, 3, permises=(3, 1))
        self.compteurs = {q: Compteur(q) for q in ("louis", "claude", "gardien")}
        for c in self.compteurs.values():
            self.grille.ajouter(c)
        self.colonne.addWidget(self.grille)
        # liste
        self.c_liste = Verre(padding=(22, 16, 22, 14), survol=False)
        self.v_liste = QVBoxLayout(self.c_liste)
        self.v_liste.setContentsMargins(0, 0, 0, 0)
        self.v_liste.setSpacing(0)
        self.vide = texte("Chargement…", 13.5, role="discret", retour=True)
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

    def _connexion(self):
        return self.cnx or getattr(self.gestion, "cnx", None)

    def showEvent(self, e):
        super().showEvent(e)
        # la page devient courante AVANT le lancement de la transition (fenetre._montrer_page) : on regarde au tour
        # suivant de la boucle d'événements
        QTimer.singleShot(0, lambda: self._charger_apres_transition(0))

    def _charger_apres_transition(self, n):
        """Testeur 04/12 n° 4 : lire (et remplir la liste) seulement une fois la transition de page finie (1 s au
        plus), sinon la liste se reconstruit pendant le passage (gel de 70-100 ms)."""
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

    def _periode(self, i):
        self.jours = PERIODES[i]
        self.charger()

    def _filtre(self, i):
        self.filtre = FILTRES[i]
        self._signature = None
        if self.donnees is not None:
            self._remplir(self.donnees)

    def charger(self):
        cnx = self._connexion()
        if cnx is None or not cnx.relais:
            return
        if self._en_cours:
            self._relire = True
            return
        self._en_cours = True
        self._demande += 1
        num, relais, jeton, jours = self._demande, cnx.relais, cnx.jeton, self.jours

        def travail():
            try:
                self._recu.emit((num, client.lire_historique(relais, jeton, jours)), "")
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
            self.charger()
            return
        if num != self._demande:
            return
        if d is None:
            self.info.setText(erreur)
            definir_ton(self.info, "panne")
            if self.donnees is None:
                self.vide.setText("Historique indisponible : " + erreur)
            return
        definir_ton(self.info, None)
        self.donnees = d
        self._remplir(d)

    def _remplir(self, d):
        n = d["nb"]
        self.info.setText(f"{n} action{'s' if n > 1 else ''} sur {d['jours']} jour{'s' if d['jours'] > 1 else ''}"
                          f" · mis à jour à {d['heure'][11:16] if d['heure'] else '—'}")
        for q, c in self.compteurs.items():
            c.set(d["compte"].get(q, 0))
        evs = [e for e in d["evenements"] if not self.filtre or e["qui"] == self.filtre][:MAX_LIGNES]
        signature = (self.filtre, tuple((e["quand"], e["quoi"], e["resultat"], e["detail"]) for e in evs))
        if signature == self._signature:
            return
        self._signature = signature
        self.c_liste.setUpdatesEnabled(False)
        # Testeur 04/12 n° 4 : les lignes inchangées sont gardées (clé = contenu), seules les nouvelles sont créées ;
        # séparateurs et espaces réutilisés ; le reste est détruit.
        anciennes = {}
        for w in self._lignes:
            self.v_liste.removeWidget(w)
            anciennes.setdefault(getattr(w, "_cle", None), []).append(w)

        def prendre(cle, creer):
            pile = anciennes.get(cle)
            w = pile.pop(0) if pile else creer()
            w._cle = cle
            self._ajouter(w)

        self._lignes = []
        for i, (jour, liste) in enumerate(grouper(evs)):
            if i:
                prendre(("sep",), Separateur)
                prendre(("espace",), lambda: _espace(10))
            prendre(("jour", jour), lambda j=jour: etiquette(j))
            for k, e in enumerate(liste):
                if k:
                    prendre(("sep",), Separateur)
                prendre(("ligne", e["quand"], e["quoi"], e["resultat"], e.get("detail"), e.get("qui"), e.get("site"),
                         e.get("duree_s")), lambda e=e: LigneEvenement(e))
        for reste in anciennes.values():
            for w in reste:
                w.hide()                  # sinon visibles jusqu'au deleteLater (lignes superposées)
                w.setParent(None)
                w.deleteLater()
        self.vide.setVisible(not evs)
        qui = {"louis": "de Louis", "claude": "de Claude", "gardien": "des gardiens"}.get(self.filtre, "")
        self.vide.setText(f"Aucune action {qui} sur les {d['jours']} derniers jours.".replace("  ", " "))
        self.c_liste.setUpdatesEnabled(True)

    def _ajouter(self, w):
        self.v_liste.addWidget(w)
        self._lignes.append(w)


def _espace(h):
    w = QWidget()
    w.setFixedHeight(h)
    return w
