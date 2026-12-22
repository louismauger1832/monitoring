"""Sauvegardes du serveur (v0.7, lot 1, choix de Louis « sauvegarde ») : GET /v2/sauvegardes relu toutes les 10 min
dans un fil (SuiviSauvegardes, pour les alertes « trop vieille » même fenêtre cachée) et carte dans la page Serveur
(CarteSauvegardes : date, âge, taille et nombre de copies par élément, disque externe). Lecture seule : l'appli ne lance
aucune sauvegarde."""
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import client, formats as F
from .widgets import LabelElide, Pastille, Puce, Verre, definir_role, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
INTERVALLE_MS = 10 * 60 * 1000
TON = {"ok": "ok", "vieille": "attention", "absente": "panne", "erreur": "panne", "desactivee": "eteint",
       "inconnue": "inconnu"}
LIBELLE = {"ok": "À jour", "vieille": "Trop vieille", "absente": "Aucune", "erreur": "En échec",
           "desactivee": "Désactivée", "inconnue": "Inconnue"}


def age_texte(h):
    if h is None:
        return "—"
    if h < 1:
        return f"il y a {max(1, round(h * 60))} min"
    if h < 72:
        return f"il y a {round(h)} h"
    return f"il y a {round(h / 24)} j"


class SuiviSauvegardes(QObject):
    """Relit /v2/sauvegardes toutes les 10 min (et 6 s après le démarrage) ; jamais deux lectures à la fois."""
    recu = Signal(dict)
    echec = Signal(str)

    def __init__(self, connexion, parent=None, intervalle_ms=INTERVALLE_MS, premier_ms=6000):
        super().__init__(parent)
        self.cnx = connexion
        self.en_cours = False
        self.donnees = None
        self._t = QTimer(self)
        self._t.timeout.connect(self.lire)
        self._t.start(intervalle_ms)
        if premier_ms is not None:
            QTimer.singleShot(premier_ms, self.lire)

    def lire(self):
        if self.en_cours or self.cnx is None or not self.cnx.relais:
            return
        self.en_cours = True
        relais, jeton = self.cnx.relais, self.cnx.jeton

        def travail():
            try:
                d = client.lire_sauvegardes(relais, jeton)
                self.en_cours = False
                self.donnees = d
                self.recu.emit(d)
            except client.ErreurRelais as e:
                self.en_cours = False
                self.echec.emit(e.message)
            except Exception as e:  # noqa: BLE001
                self.en_cours = False
                self.echec.emit(f"Erreur inattendue : {type(e).__name__}")
        threading.Thread(target=travail, daemon=True).start()


class LigneSauvegarde(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(12)
        self.pastille = Pastille("inconnu", 9)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.nom = texte("", 14, DB)
        self.detail = LabelElide("")
        self.detail.setFont(texte("", 12.5).font())
        definir_role(self.detail, "discret")
        v.addWidget(self.nom)
        v.addWidget(self.detail)
        self.quand = texte("", 13.5, DB, chiffres=True)
        self.quand.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.sous = texte("", 12, role="tres_discret")
        self.sous.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        d = QVBoxLayout()
        d.setSpacing(0)
        d.addWidget(self.quand)
        d.addWidget(self.sous)
        self.etat = Puce("", None)
        h.addWidget(self.pastille)
        h.addLayout(v, 1)
        h.addLayout(d)
        h.addWidget(self.etat, 0, Qt.AlignmentFlag.AlignVCenter)

    def set(self, e):
        ton = TON.get(e["etat"], "inconnu")
        self.pastille.set_ton(ton)
        self.nom.setText(e["nom"])
        self.detail.setText(e["detail"] or "")
        if e["derniere"]:
            self.quand.setText(age_texte(e["age_h"]))
            definir_ton(self.quand, "attention" if e["etat"] == "vieille" else None)
            morceaux = [F.date_courte(e["derniere"])]
            if e["taille_o"] is not None:
                morceaux.append(F.taille(e["taille_o"]))
            if e["nb"] > 1:
                morceaux.append(f"{e['nb']} copies")
            self.sous.setText(" · ".join(morceaux))
        else:
            self.quand.setText("—")
            definir_ton(self.quand, None)
            self.sous.setText("")
        self.etat.set(LIBELLE.get(e["etat"], e["etat"]), ton if e["etat"] != "ok" else "ok")


class CarteSauvegardes(Verre):
    """Carte « Sauvegardes » de la page Serveur (remplace l'ancienne carte de /v2/etat quand la route répond)."""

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
        v.addSpacing(6)
        self.v_lignes = QVBoxLayout()
        self.v_lignes.setSpacing(0)
        v.addLayout(self.v_lignes)
        v.addSpacing(6)
        self.externe = texte("", 12.5, role="discret", retour=True)
        v.addWidget(self.externe)
        self.lignes = {}
        self.donnees = None
        from .depliant import rendre_repliable
        rendre_repliable(self, "Sauvegardes", "sauvegarde")

    def set(self, d):
        self.donnees = d
        ids = [e["id"] for e in d["elements"]]
        if list(self.lignes) != ids:
            for w in list(self.lignes.values()):
                self.v_lignes.removeWidget(w)
                w.hide()
                w.setParent(None)
                w.deleteLater()
            self.lignes = {}
            for i in ids:
                self.lignes[i] = LigneSauvegarde()
                self.v_lignes.addWidget(self.lignes[i])
        for e in d["elements"]:
            self.lignes[e["id"]].set(e)
        r = d["resume"]
        self.resume.set("À jour" if r["niveau"] == "ok" else "À regarder", "ok" if r["niveau"] == "ok" else "attention")
        self.resume.setToolTip(r["texte"])
        vieux = r["niveau"] != "ok"
        suivies = [e for e in d["elements"] if e["etat"] != "desactivee"]      # désactivée exprès : pas un oubli
        n, bons = len(suivies), sum(1 for e in suivies if e["etat"] == "ok")
        self.volet.entete.set_resume(f"à jour  ·  {n - bons} à regarder" if bons < n else
                                     ("à regarder" if vieux else "toutes à jour  ·  copies des sites"), "attention" if vieux else None,
                                     f"{bons}/{n}" if n else "—")
        self.volet.signaler(vieux)
        self.definir_teinte(None)
        de = d["disque_externe"]
        self.externe.setText(("Disque externe : " if de["present"] else "") + (de["detail"] or ""))
        definir_ton(self.externe, None if de["present"] else "attention")
