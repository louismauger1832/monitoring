"""Supervision des gardiens par le relais (v0.9, J10 lot F, 04/12/2026) : GET /v2/supervision.

Décision de Louis (04/12/2026) : « oui le relais est le sup hiérarchique au gardien et peut donner l'ordre de les
relancer sans moi et sans claude uniquement si c'est justifié ». Le relais décide et agit seul
(tension_servs/monitoring_supervision.py) ; l'appli ne fait que MONTRER :
- un bloc discret « Supervision des gardiens » dans Admin › Actions (sous les actions rapides) : état de chacun des 5
  gardiens, dernier battement, dernières relances automatiques, suspendu ou non ;
- une alerte Windows à chaque relance automatique (niveau « gardien ») et quand un gardien est suspendu (niveau
  « panne » : 3 échecs dans l'heure) ; case « Relances automatiques des gardiens » (Paramètres › Alertes, cochée).
/v2/supervision est lu toutes les 2 min (alertes), toutes les 30 s quand le bloc est visible. Réseau dans un fil.
Relais d'avant v0.9 lot F (404) : « relais pas encore à jour », relu toutes les 10 min seulement.
"""
import threading
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import client
from .widgets import LabelElide, Pastille, Puce, definir_role, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
UNITES = ("devis-ordres", "orbit-gardien", "famille-gardien", "cloud-gardien", "devis-gardien")
ETATS = {"ok": ("Normal", "ok"), "arrete": ("Arrêté", "panne"), "fige": ("Figé", "panne"),
         "ignore": ("Laissé tel quel", "arret"), "attente": ("Garde-fou", "attention"),
         "suspendu": ("Suspendu", "panne"), "inconnu": ("Inconnu", "inconnu")}
LECTURE_FOND_MS = 120_000
LECTURE_VISIBLE_MS = 30_000
LECTURE_ANCIEN_MS = 600_000


# ---------------------------------------------------------------------------------------------- client
def _b(x):
    return x if isinstance(x, bool) else None


def normaliser(brut):
    """Réponse de /v2/supervision rendue sûre (champs absents ou abîmés tolérés)."""
    b = client._d(brut)
    gardiens = []
    for g in client._l(b.get("gardiens")):
        g = client._d(g)
        u = client._s(g.get("unite"))
        if not u:
            continue
        bat = client._d(g.get("battement"))
        relances = []
        for r in client._l(g.get("relances"))[:5]:
            r = client._d(r)
            relances.append({"id_action": client._s(r.get("id_action")), "quand": client._s(r.get("quand")),
                             "raison": client._s(r.get("raison")) or "", "ok": _b(r.get("ok")),
                             "message": client._s(r.get("message")) or ""})
        gardiens.append({
            "unite": u, "nom": client._s(g.get("nom")) or u, "site": client._s(g.get("site")),
            "etat": g.get("etat") if g.get("etat") in ETATS else "inconnu", "detail": client._s(g.get("detail")) or "",
            "systemd": client._s(g.get("systemd")), "enabled": _b(g.get("enabled")),
            "battement": {"disponible": bool(bat.get("disponible")), "dernier": client._s(bat.get("dernier")),
                          "age_s": client._n(bat.get("age_s")), "seuil_s": client._n(bat.get("seuil_s"))},
            "suspendu": g.get("suspendu") is True, "alerte": client._s(g.get("alerte")),
            "relances_heure": client._n(g.get("relances_heure")) or 0,
            "prochaine_possible": client._s(g.get("prochaine_possible")), "relances": relances})
    return {"active": b.get("active") is True, "mode": client._s(b.get("mode")) or "arretee",
            "raison": client._s(b.get("raison")) or "", "heure": client._s(b.get("heure")),
            "dernier_releve": client._s(b.get("dernier_releve")), "periode_s": client._n(b.get("periode_s")),
            "relances_24h": client._n(b.get("relances_24h")) or 0, "gardiens": gardiens}


def lire_supervision(relais, jeton, delai=client.DELAI_S):
    brut, _ = client._requete(relais, jeton, "/v2/supervision", delai, quoi="/v2/supervision")
    return normaliser(brut)


# ---------------------------------------------------------------------------------------------- alertes (pures)
class AlertesSupervision:
    """Compare deux lectures : [(titre, texte, niveau)]. Une alerte par relance automatique nouvelle (niveau
    « gardien »), une à la suspension (« panne »), une au retour (« ok »). Première lecture : les relances déjà
    faites ne sont pas annoncées (l'appli vient de s'ouvrir), une suspension en cours l'est."""

    def __init__(self):
        self.vues = None                 # ids des relances déjà connues (None : rien lu encore)
        self.suspendus = set()

    def comparer(self, d):
        sortie = []
        premier = self.vues is None
        vues = set() if premier else self.vues
        for g in (d or {}).get("gardiens") or []:
            u = g["unite"]
            for r in reversed(g.get("relances") or []):
                ident = r.get("id_action")
                if not ident or ident in vues:
                    continue
                if r.get("ok") is None:      # relance en cours : annoncée quand son résultat est connu
                    continue
                vues.add(ident)
                if not premier:
                    fin = ("relancé par le relais, actif" if r["ok"] else "relance en échec")
                    sortie.append((f"Relance automatique : {u}",
                                   f"{r.get('raison') or u} → {fin}. (Le relais a agi seul : c'était justifié.)",
                                   "gardien" if r["ok"] else "attention"))
            if g.get("suspendu") and u not in self.suspendus:
                self.suspendus.add(u)
                sortie.append((f"Gardien à voir : {u}", g.get("alerte") or f"{u} : relances automatiques suspendues "
                               "après 3 échecs dans l'heure.", "panne"))
            elif not g.get("suspendu") and u in self.suspendus:
                self.suspendus.discard(u)
                sortie.append((f"Gardien de nouveau normal : {u}", "Les relances automatiques sont de nouveau "
                               "permises.", "ok"))
        self.vues = vues
        return sortie


# ---------------------------------------------------------------------------------------------- suivi (réseau)
class SuiviSupervision(QObject):
    recu = Signal(dict)
    echec = Signal(str, str)              # (genre, message)

    def __init__(self, connexion_de, parent=None):
        super().__init__(parent)
        self.connexion_de = connexion_de
        self.en_cours = False
        self.visible = False
        self.ancien = False               # relais sans /v2/supervision (404)
        self._t = QTimer(self)
        self._t.timeout.connect(self.lire)
        self._regler()
        self._t.start()
        QTimer.singleShot(8000, self.lire)   # première lecture peu après l'ouverture

    def _regler(self):
        self._t.setInterval(LECTURE_ANCIEN_MS if self.ancien else
                            LECTURE_VISIBLE_MS if self.visible else LECTURE_FOND_MS)

    def montrer(self, visible):
        self.visible = visible
        self._regler()
        if visible:
            self.lire()

    def lire(self):
        cnx = self.connexion_de()
        if self.en_cours or cnx is None or not getattr(cnx, "relais", "") or not getattr(cnx, "jeton", ""):
            return
        self.en_cours = True
        relais, jeton = cnx.relais, cnx.jeton

        def travail():
            try:
                d = lire_supervision(relais, jeton)
                self.en_cours = False
                self.recu.emit(d)
            except client.ErreurRelais as e:
                self.en_cours = False
                self.echec.emit(e.genre, e.message)
            except Exception as e:  # noqa: BLE001
                self.en_cours = False
                self.echec.emit("format", f"Réponse inattendue ({type(e).__name__}).")
        threading.Thread(target=travail, daemon=True).start()


# ---------------------------------------------------------------------------------------------- affichage
def _heure(iso):
    try:
        return datetime.fromisoformat(str(iso)[:19]).strftime("%H:%M")
    except (TypeError, ValueError):
        return "—"


def _age(s):
    if s is None:
        return "—"
    s = int(s)
    return f"il y a {s} s" if s < 90 else f"il y a {s // 60} min" if s < 5400 else f"il y a {s // 3600} h"


def texte_battement(g):
    b = g["battement"]
    if not b["disponible"]:
        return "pas de battement (état systemd seulement)"
    if b["dernier"] is None:
        return "battement illisible"
    return f"battement {_age(b['age_s'])}"


def texte_relances(g):
    r = g.get("relances") or []
    if not r:
        return ""
    x = r[0]
    res = "en cours" if x["ok"] is None else "réussie" if x["ok"] else "échec"
    return f"Dernière relance auto {_heure(x['quand'])} ({res})" + (f", {len(r)} sur 24 h" if len(r) > 1 else "")


class LigneGardien(QWidget):
    def __init__(self, unite, parent=None):
        super().__init__(parent)
        self.unite = unite
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 5, 0, 5)
        h.setSpacing(10)
        self.pastille = Pastille("inconnu", 9)
        h.addWidget(self.pastille, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.l_nom = texte(unite, 13, DB)
        self.l_detail = LabelElide("—")
        self.l_detail.setFont(texte("", 12).font())
        definir_role(self.l_detail, "discret")
        v.addWidget(self.l_nom)
        v.addWidget(self.l_detail)
        h.addLayout(v, 1)
        self.puce = Puce("Inconnu", "inconnu")
        self.puce.setFixedWidth(134)
        h.addWidget(self.puce, 0, Qt.AlignmentFlag.AlignVCenter)

    def poser(self, g):
        lib, ton = ETATS.get(g["etat"], ETATS["inconnu"])
        self.pastille.set_ton(ton)
        self.l_nom.setText(f"{g['unite']} · {g['nom']}")
        morceaux = [g["systemd"] or "?", texte_battement(g)]
        rel = texte_relances(g)
        if rel:
            morceaux.append(rel)
        if g["etat"] != "ok" and g["detail"]:
            morceaux.append(g["detail"].split(" ; ", 1)[-1] if " ; " in g["detail"] else g["detail"])
        self.l_detail.setText(" · ".join(morceaux))
        self.setToolTip(g["detail"] or "")
        self.puce.set(lib, ton)


class BlocSupervision(QWidget):
    """Bloc discret posé sous les actions rapides (Admin › Actions). connexion_de() -> cnx (relais, jeton)."""

    def __init__(self, connexion_de, parent=None):
        super().__init__(parent)
        self.donnees = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(2)
        tete = QHBoxLayout()
        tete.addWidget(etiquette("Supervision des gardiens"))
        tete.addStretch(1)
        self.l_etat = texte("", 12, role="discret")
        tete.addWidget(self.l_etat)
        v.addLayout(tete)
        self.l_regle = texte("Le relais relève les 5 gardiens chaque minute et en relance un seul, de lui-même, "
                             "uniquement si c'est justifié (arrêté ou figé, confirmé 2 fois ; jamais un site éteint "
                             "par toi, des travaux de Claude ou pendant un ordre). 1 relance / 15 min, 3 / h au plus.",
                             12, role="discret", retour=True)
        v.addWidget(self.l_regle)
        self.lignes = {u: LigneGardien(u) for u in UNITES}
        for l in self.lignes.values():
            v.addWidget(l)
        self.l_msg = texte("", 12, retour=True)
        self.l_msg.hide()
        v.addWidget(self.l_msg)
        self.alertes = AlertesSupervision()
        self.suivi = SuiviSupervision(connexion_de, self)
        self.suivi.recu.connect(self.poser)
        self.suivi.echec.connect(self.erreur)

    def showEvent(self, e):
        super().showEvent(e)
        self.suivi.montrer(True)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.suivi.montrer(False)

    def dire(self, message, ton=None):
        self.l_msg.setText(message)
        self.l_msg.setVisible(bool(message))
        definir_ton(self.l_msg, ton)

    def poser(self, d):
        self.donnees = d
        if self.suivi.ancien:
            self.suivi.ancien = False
            self.suivi._regler()
        if d["mode"] == "supervision":
            self.l_etat.setText(f"relevé à {_heure(d['dernier_releve'])} · {d['relances_24h']} relance(s) auto sur 24 h"
                                if d["dernier_releve"] else "en route (premier relevé dans la minute)")
            self.dire("")
        else:
            self.l_etat.setText("arrêtée" if d["mode"] == "arretee" else "observation seulement")
            self.dire(f"Supervision {('arrêtée' if d['mode'] == 'arretee' else 'en observation')} : "
                      f"{d['raison'] or 'raison inconnue'}.", "attention")
        par_u = {g["unite"]: g for g in d["gardiens"]}
        for u, l in self.lignes.items():
            if u in par_u:
                l.poser(par_u[u])
        zn = getattr(self.window(), "zone_notif", None)
        if zn is not None and hasattr(zn, "supervision_recue"):
            zn.supervision_recue(d)

    def erreur(self, genre, message):
        if genre == "introuvable":
            self.suivi.ancien = True
            self.suivi._regler()
            self.l_etat.setText("relais pas encore à jour")
            self.dire("Le relais en service ne connaît pas encore la supervision (v0.9 lot F) : elle démarrera à sa "
                      "prochaine relance.", "info")
        else:
            self.l_etat.setText("illisible")
            self.dire(message, "attention")
