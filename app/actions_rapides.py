"""Actions rapides et tâches programmées (v0.9, J10 lot E, 04/12/2026), segment « Actions » de la page Admin.

Demandes de Louis (liste des add-ons du 04/12) :
- n° 11 « boutons rapides » : Tous les sites en vert, Relancer les gardiens, Vider le cache d'aperçu, Mesurer
  maintenant ; chacun avec confirmation. Les deux premiers passent par le relais (POST /v2/rapide, liste blanche en
  dur côté serveur, trace dans les ordres et l'Historique) ; « Vider le cache d'aperçu » est local (cache de CE PC) ;
  « Mesurer maintenant » vide les caches du relais (POST /v2/rapide mesurer) puis relit tout.
- n° 8 « tâches programmées » : éteindre / allumer / relancer un site à une heure donnée, une fois ou chaque jour,
  enregistrées sur le serveur (GET / POST /v2/programmation, 20 au plus) et exécutées par le relais via les ordres
  (le gardien du site agit, Historique : « Programmé »). L'appli ne fait que lire / ajouter / activer / supprimer.
Réseau toujours dans un fil ; résultats rendus par des signaux (fil de l'interface).
"""
import threading
from datetime import date, datetime, timedelta

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from . import client, theme
from .actions import Confirmation
from .pages import Icone, Separateur
from .widgets import (Bouton, BoutonRond, Interrupteur, LabelElide, Pastille, Segments, Verre, definir_role, definir_ton,
                      etiquette, texte)

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
ACTIONS = ("sites_vert", "relancer_gardiens", "mesurer")
SITES = ("devis", "site", "orbit", "cloud")
NOMS_SITES = {"devis": "Serveur de devis", "site": "Site familial", "orbit": "Orbit", "cloud": "Cloud (Nextcloud)"}
COURTS_SITES = ("Devis", "Famille", "Orbit", "Cloud")
SENS = ("on", "off", "relancer")
VERBES = {"on": "Allumer", "off": "Éteindre", "relancer": "Relancer"}
REPETITIONS = ("une_fois", "chaque_jour")
MAX_TACHES = 20
COULEURS_PASTILLE = {"modif": "orange", "relance": "orange", "gardien": "violet", "eteint": "gris"}
GARDIENS = "devis-ordres, orbit-gardien, famille-gardien, cloud-gardien et devis-gardien"


# ---------------------------------------------------------------------------------------------- client (relais)
def envoyer_rapide(relais, jeton, action, delai=client.DELAI_S):
    """POST /v2/rapide {"action"} -> réponse (202 avec id_action, ou 200 pour mesurer). Erreurs : ErreurRelais."""
    if action not in ACTIONS:
        raise client.ErreurRelais("requete", f"Action inconnue : {action}")
    brut, _ = client._requete(relais, jeton, "/v2/rapide", delai, corps={"action": action}, quoi="/v2/rapide")
    return brut if isinstance(brut, dict) else {}


def _tache(t):
    if not isinstance(t, dict) or not isinstance(t.get("id"), str):
        return None
    if t.get("cible") not in SITES or t.get("sens") not in SENS or t.get("repetition") not in REPETITIONS:
        return None
    der = t.get("derniere") if isinstance(t.get("derniere"), dict) else None
    if der is not None:
        der = {"prevue": client._s(der.get("prevue")), "quand": client._s(der.get("quand")),
               "id_action": client._s(der.get("id_action")), "ok": der.get("ok") if isinstance(der.get("ok"), bool)
               else None, "message": client._s(der.get("message")) or "",
               "resultat": der.get("resultat") if der.get("resultat") in
               ("ok", "echec", "en_cours", "sautee", "manquee") else "en_cours"}
    return {"id": t["id"], "cible": t["cible"], "sens": t["sens"], "heure": client._s(t.get("heure")) or "??:??",
            "repetition": t["repetition"], "date": client._s(t.get("date")), "actif": t.get("actif") is True,
            "prochaine": client._s(t.get("prochaine")), "derniere": der}


def normaliser_programmation(brut):
    b = brut if isinstance(brut, dict) else {}
    taches = [x for x in (_tache(t) for t in (b.get("taches") if isinstance(b.get("taches"), list) else [])) if x]
    return {"heure": client._s(b.get("heure")), "max": client._n(b.get("max")) or MAX_TACHES, "taches": taches,
            "id": client._s(b.get("id"))}


def lire_programmation(relais, jeton, delai=client.DELAI_S):
    brut, _ = client._requete(relais, jeton, "/v2/programmation", delai, quoi="/v2/programmation (tâches programmées)")
    return normaliser_programmation(brut)


def modifier_programmation(relais, jeton, corps, delai=client.DELAI_S):
    """corps : {"op": "ajouter"|"supprimer"|"activer", …} (contrat v0.9). Renvoie la liste à jour."""
    brut, _ = client._requete(relais, jeton, "/v2/programmation", delai, corps=corps,
                              quoi="/v2/programmation (tâches programmées)")
    return normaliser_programmation(brut)


# ---------------------------------------------------------------------------------------------- textes
def _dt(iso):
    try:
        return datetime.fromisoformat(str(iso)[:19])
    except (TypeError, ValueError):
        return None


def quand_court(iso, maintenant=None):
    """« aujourd'hui 23:00 », « demain 07:30 », « le 12/12 07:30 »."""
    d = _dt(iso)
    if d is None:
        return "—"
    auj = (maintenant or datetime.now()).date()
    if d.date() == auj:
        jour = "aujourd'hui"
    elif d.date() == auj + timedelta(days=1):
        jour = "demain"
    elif d.date() == auj - timedelta(days=1):
        jour = "hier"
    else:
        jour = f"le {d:%d/%m}"
    return f"{jour} {d:%H:%M}"


def titre_tache(t):
    return f"{VERBES[t['sens']]} {NOMS_SITES.get(t['cible'], t['cible'])}"


def detail_tache(t, maintenant=None):
    if t["repetition"] == "chaque_jour":
        quand = f"Chaque jour à {t['heure']}"
    else:
        d = _dt(f"{t['date']}T{t['heure']}") if t.get("date") else None
        quand = f"Une fois, le {d:%d/%m/%Y} à {d:%H:%M}" if d else f"Une fois à {t['heure']}"
    morceaux = [quand]
    if t["actif"] and t.get("prochaine"):
        morceaux.append("prochaine : " + quand_court(t["prochaine"], maintenant))
    elif not t["actif"]:
        morceaux.append("en pause" if t["repetition"] == "chaque_jour" or not t.get("derniere") else "faite")
    der = t.get("derniere")
    if der:
        lib = {"ok": "réussie", "echec": "échec", "en_cours": "en cours", "sautee": "sautée",
               "manquee": "manquée"}[der["resultat"]]
        morceaux.append(f"dernière : {lib} {quand_court(der.get('prevue') or der.get('quand'), maintenant)}")
    return " · ".join(morceaux)


def ton_tache(t):
    der = t.get("derniere") or {}
    if der.get("resultat") in ("echec", "sautee", "manquee") and (der.get("prevue") or "") >= \
            (datetime.now() - timedelta(days=1)).isoformat():
        return "attention"
    return "ok" if t["actif"] else "eteint"


def lire_heure(texte_):
    """« 7:05 », « 07h05 », « 0705 » -> « 07:05 », sinon None."""
    s = (texte_ or "").strip().lower().replace("h", ":").replace(".", ":")
    if s.isdigit() and len(s) in (3, 4):
        s = s[:-2] + ":" + s[-2:]
    if s.endswith(":"):
        s += "00"
    try:
        h, m = (int(x) for x in s.split(":"))
    except ValueError:
        return None
    return f"{h:02d}:{m:02d}" if 0 <= h <= 23 and 0 <= m <= 59 else None


def lire_date(texte_, aujourd_hui=None):
    """« 05/12/2026 », « 5/12 » (année en cours, ou suivante si passée), « 2026-12-05 » -> date ISO, sinon None."""
    s = (texte_ or "").strip()
    auj = aujourd_hui or date.today()
    try:
        if "-" in s:
            return date.fromisoformat(s).isoformat()
        morceaux = [int(x) for x in s.replace(".", "/").split("/")]
        if len(morceaux) == 2:
            d = date(auj.year, morceaux[1], morceaux[0])
            if d < auj:
                d = date(auj.year + 1, morceaux[1], morceaux[0])
            return d.isoformat()
        if len(morceaux) == 3:
            a = morceaux[2] + 2000 if morceaux[2] < 100 else morceaux[2]
            return date(a, morceaux[1], morceaux[0]).isoformat()
    except ValueError:
        return None
    return None


# ---------------------------------------------------------------------------------------------- confirmation
class ConfirmationSimple(Confirmation):
    """Même fenêtre que les ordres On / Off / Relancer (voile + verre), texte libre ; valide() appelle le rappel."""

    def __init__(self, parent):
        super().__init__(parent)
        # texte gras de l'avertissement : la dernière lettre d'une ligne pleine était coupée (capture clair J10)
        self.avert_txt.setFixedWidth(self.avert_txt.maximumWidth() - 16)

    def ouvrir_texte(self, sur, titre, explication, bouton, icone="rafraichir", danger=False, avert="", note="",
                     rappel=None):
        self.cible = self.sens = self.nom = None
        self._rappel = rappel
        self.sur.setText(sur)
        self.titre.setText(titre.replace(" ?", " ?"))
        self.explication.setText(explication)
        self.avert_txt.setText(avert)
        self.avert.setVisible(bool(avert))
        self.claude.setText(note)
        self.claude.setVisible(bool(note))
        self.b_ok.setText(bouton)
        self.b_ok.genre = "danger" if danger else "principal"
        self.b_ok.icone = icone
        self.b_ok.updateGeometry()
        self.icone.set(icone, "panne" if danger else None)
        from .widgets import DOUX, anim_valeur, apparaitre
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self._placer()
        self.setFocus()
        self.b_annuler.setFocus()
        anim_valeur(self, 0.0, 1.0, 380, DOUX, self._voile)
        apparaitre([self.carte], 60, 0, 460)

    def _valider(self):
        rappel, self._rappel = getattr(self, "_rappel", None), None
        self.hide()
        if rappel:
            rappel()


def confirmation_de(widget):
    """Une ConfirmationSimple par fenêtre (posée sur toute la fenêtre, comme celle des ordres)."""
    fen = widget.window()
    c = getattr(fen, "_confirmation_simple", None)
    if c is None:
        c = ConfirmationSimple(fen)
        fen._confirmation_simple = c
    return c


def _cnx(page):
    g = getattr(page, "gestion", None)
    c = getattr(g, "cnx", None)
    if c is None or not getattr(c, "relais", "") or not getattr(c, "jeton", ""):
        return None
    return c


def taille_cache():
    """(nombre de fichiers, octets) du cache d'aperçu local."""
    from . import apercu
    d = apercu.dossier_cache()
    n = o = 0
    if d.is_dir():
        for f in d.iterdir():
            try:
                if f.is_file():
                    n += 1
                    o += f.stat().st_size
            except OSError:
                pass
    return n, o


def _mo(o):
    return f"{o / 1048576:.1f} Mo".replace(".", ",") if o >= 104858 else f"{max(0, o) // 1024} Ko"


# ---------------------------------------------------------------------------------------------- carte actions rapides
class LigneRapide(QWidget):
    def __init__(self, icone, titre, detail, bouton, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(12)
        h.addWidget(Icone(icone, 38), 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(texte(titre, 14.5, DB))
        self.detail = texte(detail, 12.5, role="discret", retour=True)
        v.addWidget(self.detail)
        h.addLayout(v, 1)
        self.bouton = Bouton(bouton, "normal", icone, petit=True)
        h.addWidget(self.bouton, 0, Qt.AlignmentFlag.AlignVCenter)


class CarteActionsRapides(Verre):
    """4 boutons, chacun avec confirmation. page : la PageAdmin (gestion.cnx, fenêtre)."""
    _fin = Signal(str, object, str, str)       # action, réponse, genre d'erreur, message

    def __init__(self, page, parent=None):
        super().__init__(parent, padding=(24, 18, 22, 16), survol=False)
        self.page = page
        self.attendu = {}                     # id_action -> action (résultat lu dans /v2/etat)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        v.addWidget(etiquette("Actions rapides"))
        self.lignes = {
            "sites_vert": LigneRapide("check", "Tous les sites en vert",
                                      "Remet au vert les pastilles orange ou violettes (devis, Orbit, site familial, "
                                      "cloud). Les sites éteints par toi restent gris.", "Mettre au vert"),
            "relancer_gardiens": LigneRapide("bouclier", "Relancer les gardiens",
                                             "Relance les 5 gardiens des sites (systemctl --user restart). Les sites "
                                             "ne sont pas coupés.", "Relancer"),
            "cache": LigneRapide("poubelle", "Vider le cache d'aperçu",
                                 "Efface les copies temporaires des aperçus du Cloud sur CE PC.", "Vider"),
            "mesurer": LigneRapide("rafraichir", "Mesurer maintenant",
                                   "Le relais oublie ses mesures en cache ; l'appli relit tout de suite l'état, les "
                                   "sauvegardes et la page Système.", "Mesurer"),
        }
        premier = True
        for cle, l in self.lignes.items():
            if not premier:
                v.addWidget(Separateur())
            premier = False
            l.bouton.clicked.connect(lambda _=False, c=cle: self.demander(c))
            v.addWidget(l)
        self.l_msg = texte("", 12.5, retour=True)
        self.l_msg.hide()
        v.addSpacing(4)
        v.addWidget(self.l_msg)
        self._fin.connect(self._reponse)
        from .supervision import BlocSupervision   # v0.9 (J10 lot F) : supervision des gardiens par le relais
        v.addWidget(Separateur())
        self.supervision = BlocSupervision(lambda: _cnx(self.page))
        v.addWidget(self.supervision)

    def dire(self, message, ton=None):
        self.l_msg.setText(message)
        self.l_msg.setVisible(bool(message))
        definir_ton(self.l_msg, ton)

    # ---------------------------------------------------------------- confirmation
    def demander(self, cle):
        c = confirmation_de(self)
        etat = getattr(self.page, "etat", None) or {}
        if cle == "sites_vert":
            pas_vert = []
            claude = []
            for s in etat.get("sites") or []:
                p = client.etat_pastille(s.get("pastille"))
                if p and p != "normal":
                    pas_vert.append(f"{s.get('nom') or s.get('id')} ({COULEURS_PASTILLE.get(p, p)})")
                if p in ("modif", "relance"):
                    claude.append(s.get("nom") or s.get("id"))
            expl = ("Le relais remet au vert (« normal ») les pastilles orange ou violettes ; les sites éteints par toi "
                    "restent gris (J10). À utiliser quand une pastille orange "
                    "ou violette est restée alors que le travail est fini. "
                    + ("Pastilles qui ne sont pas vertes : " + ", ".join(pas_vert) + "." if pas_vert
                       else "Toutes les pastilles sont déjà vertes."))
            avert = ""   # J10 correction 9 : une pastille grise n'est plus touchée (dit dans l'explication)
            note = ("Claude travaille peut-être encore sur : " + ", ".join(claude) + " (pastille orange effacée).") \
                if claude else ""
            c.ouvrir_texte("ACTION RAPIDE · PASTILLES", "Mettre tous les sites au vert ?", expl, "Mettre au vert",
                           "check", avert=avert, note=note, rappel=lambda: self.envoyer("sites_vert"))
        elif cle == "relancer_gardiens":
            c.ouvrir_texte("ACTION RAPIDE · GARDIENS", "Relancer les 5 gardiens ?",
                           f"Le relais relance {GARDIENS} (systemctl --user restart), puis vérifie qu'ils sont "
                           "actifs (quelques secondes). Les sites eux-mêmes ne sont pas coupés. Refusé si un ordre est "
                           "en cours.", "Relancer", "rafraichir", rappel=lambda: self.envoyer("relancer_gardiens"))
        elif cle == "cache":
            n, o = taille_cache()
            c.ouvrir_texte("ACTION RAPIDE · CE PC", "Vider le cache d'aperçu ?",
                           "Efface les copies temporaires des images et PDF ouverts dans l'aperçu du Cloud, sur ce PC "
                           f"seulement ({n} fichier{'s' if n > 1 else ''}, {_mo(o)}). Rien n'est effacé sur le serveur "
                           "ni dans le cloud.", "Vider", "poubelle", danger=False, rappel=self.vider_cache)
        else:
            c.ouvrir_texte("ACTION RAPIDE · MESURE", "Mesurer maintenant ?",
                           "Le relais oublie ses mesures en cache (état, incidents, historique, processus) et l'appli "
                           "relit tout de suite l'état des sites, les sauvegardes et la page Système. Rien n'est "
                           "modifié sur le serveur.", "Mesurer", "rafraichir", rappel=lambda: self.envoyer("mesurer"))

    # ---------------------------------------------------------------- exécutions
    def vider_cache(self):
        from . import apercu
        n, o = taille_cache()
        apercu.vider_cache()
        n2, _ = taille_cache()
        if n == 0:
            self.dire("Cache d'aperçu déjà vide.", "ok")
        elif n2 == 0:
            self.dire(f"Cache d'aperçu vidé : {n} fichier{'s' if n > 1 else ''} ({_mo(o)}).", "ok")
        else:
            self.dire(f"{n - n2} fichier(s) effacé(s) ; {n2} encore ouvert(s) par un aperçu : réessaie après l'avoir "
                      "fermé.", "attention")

    def envoyer(self, action):
        cnx = _cnx(self.page)
        if cnx is None:
            self.dire("Relais non configuré (Paramètres).", "panne")
            return
        self.lignes[action].bouton.setEnabled(False)
        self.dire("Envoi au relais…", "info")
        relais, jeton = cnx.relais, cnx.jeton

        def travail():
            try:
                rep = envoyer_rapide(relais, jeton, action)
                self._fin.emit(action, rep, "", "")
            except client.ErreurRelais as e:
                self._fin.emit(action, None, e.genre, e.message)
            except Exception as e:  # noqa: BLE001  jamais de plantage pour une réponse bizarre
                self._fin.emit(action, None, "format", f"Réponse inattendue ({type(e).__name__}).")
        threading.Thread(target=travail, daemon=True).start()

    def _reponse(self, action, rep, genre, message):
        self.lignes[action].bouton.setEnabled(True)
        fen = self.page.window()
        if action == "mesurer":
            if genre in ("", "occupe", "introuvable"):
                # 409 : une mesure vient d'être faite ; 404 : relais d'avant v0.9 : on relit quand même
                for f in (getattr(fen, "sonder", None),
                          getattr(getattr(fen, "suivi_sauvegardes", None), "lire", None),
                          getattr(getattr(getattr(fen, "pages", {}).get("systeme"), "suivi", None), "lire", None)):
                    if callable(f):
                        f()
                self.dire(f"Mesure relancée à {datetime.now():%H:%M:%S} : état, sauvegardes et Système relus."
                          + (" (relais pas encore à jour : caches du relais gardés)" if genre == "introuvable" else ""),
                          "ok")
            else:
                self.dire(message, "panne")
            return
        if genre:
            self.dire(message, "attention" if genre in ("occupe", "refus") else "panne")
            return
        ident = (rep or {}).get("id_action")
        if ident:
            self.attendu[ident] = action
        self.dire("Envoyé : le relais s'en occupe (résultat ci-dessous dans quelques secondes, et dans l'Historique).",
                  "info")
        if callable(getattr(fen, "sonder", None)):
            fen.sonder()

    def maj(self, etat):
        """Résultat des actions envoyées, lu dans dernieres_actions de /v2/etat."""
        if not self.attendu:
            return
        for a in (etat or {}).get("dernieres_actions") or []:
            action = self.attendu.pop(a.get("id_action"), None)
            if action:
                lib = "Tous les sites en vert" if action == "sites_vert" else "Relancer les gardiens"
                self.dire(f"{lib} : {a.get('message') or ('réussi' if a.get('ok') else 'échec')}",
                          "ok" if a.get("ok") else "panne")


# ---------------------------------------------------------------------------------------------- programmation
class LigneTache(QWidget):
    basculer = Signal(str, bool)
    supprimer = Signal(str)

    def __init__(self, t, parent=None):
        super().__init__(parent)
        self.t = t
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 7, 0, 7)
        h.setSpacing(10)
        self.pastille = Pastille(ton_tache(t), 9)
        h.addWidget(self.pastille, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(1)
        self.l_titre = texte(titre_tache(t), 14, DB)
        # une ligne chacun, coupée par « … » (texte entier en bulle) : à 1000 px, un texte à la ligne débordait
        self.l_detail = LabelElide(detail_tache(t))
        self.l_detail.setFont(texte("", 12.5).font())
        definir_role(self.l_detail, "discret")
        self.l_detail.setToolTip(detail_tache(t))
        v.addWidget(self.l_titre)
        v.addWidget(self.l_detail)
        der = t.get("derniere") or {}
        self.l_msg = LabelElide(der.get("message") or "")
        self.l_msg.setFont(texte("", 12).font())
        definir_role(self.l_msg, "tres_discret")
        self.l_msg.setVisible(bool(der.get("message")) and der.get("resultat") != "en_cours")
        v.addWidget(self.l_msg)
        h.addLayout(v, 1)
        self.inter = Interrupteur("Active", t["actif"])
        self.inter.setEnabled(t["actif"] or t["repetition"] == "chaque_jour" or not t.get("derniere"))
        self.inter.toggled.connect(lambda v_: self.basculer.emit(t["id"], bool(v_)))
        self.b_suppr = BoutonRond("poubelle", 34, "Supprimer (demande confirmation)")
        self.b_suppr.clicked.connect(lambda: self.supprimer.emit(t["id"]))
        h.addWidget(self.inter, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.b_suppr, 0, Qt.AlignmentFlag.AlignVCenter)


class CarteProgrammation(Verre):
    _fin = Signal(object, str, str, str)       # données, genre d'erreur, message, quoi

    def __init__(self, page, parent=None):
        super().__init__(parent, padding=(24, 18, 22, 16), survol=False)
        self.page = page
        self.donnees = None
        self._signature = None
        self._occupe = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        tete = QHBoxLayout()
        tete.addWidget(etiquette("Programmation"))
        tete.addStretch(1)
        self.l_compte = texte("", 12.5, role="tres_discret", chiffres=True)
        tete.addWidget(self.l_compte)
        v.addLayout(tete)
        v.addWidget(texte("Éteindre, allumer ou relancer un site à une heure donnée. Les tâches sont gardées par le "
                          "serveur : le relais dépose l'ordre à l'heure dite et le gardien du site l'exécute, même si "
                          "Monitoring est fermé. Jamais exécutée en retard (plus de 5 min : « manquée »).", 13,
                          role="discret", retour=True))
        # formulaire
        self.seg_site = Segments(COURTS_SITES, choix=2, largeur=82, hauteur=34)
        self.seg_sens = Segments([VERBES[s] for s in SENS], choix=2, largeur=92, hauteur=34)
        self.seg_rep = Segments(["Une fois", "Chaque jour"], choix=1, largeur=104, hauteur=34)
        self.seg_rep.choisi.connect(self._rep)
        self.e_heure = QLineEdit()
        self.e_heure.setPlaceholderText("HH:MM")
        self.e_heure.setFont(theme.police(13.5))
        self.e_heure.setFixedWidth(84)
        self.e_heure.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.e_date = QLineEdit()
        self.e_date.setPlaceholderText("JJ/MM/AAAA")
        self.e_date.setFont(theme.police(13.5))
        self.e_date.setFixedWidth(118)
        self.e_date.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.e_date.setText(f"{date.today() + timedelta(days=1):%d/%m/%Y}")
        self.b_ajouter = Bouton("Programmer", "principal", "horloge", petit=True)
        self.b_ajouter.clicked.connect(self.demander_ajout)
        self.e_heure.returnPressed.connect(self.demander_ajout)
        self.e_date.returnPressed.connect(self.demander_ajout)
        l1 = QHBoxLayout()
        l1.setSpacing(10)
        l1.addWidget(self.seg_site)
        l1.addWidget(self.seg_sens)
        l1.addStretch(1)
        l2 = QHBoxLayout()
        l2.setSpacing(10)
        l2.addWidget(self.seg_rep)
        l2.addWidget(texte("à", 13.5, role="discret"))
        l2.addWidget(self.e_heure)
        self.l_le = texte("le", 13.5, role="discret")
        l2.addWidget(self.l_le)
        l2.addWidget(self.e_date)
        l2.addStretch(1)
        l2.addWidget(self.b_ajouter)
        v.addLayout(l1)
        v.addLayout(l2)
        self.l_msg = texte("", 12.5, retour=True)
        self.l_msg.hide()
        v.addWidget(self.l_msg)
        v.addWidget(Separateur())
        self.v_lignes = QVBoxLayout()
        self.v_lignes.setSpacing(0)
        v.addLayout(self.v_lignes)
        self.vide = texte("Chargement…", 13, role="tres_discret", retour=True)
        v.addWidget(self.vide)
        self._lignes = []
        self._rep(self.seg_rep.choix)
        self._fin.connect(self._recu)
        self.minuteur = QTimer(self)                  # relue toutes les 30 s quand la carte est visible
        self.minuteur.timeout.connect(lambda: self.isVisible() and self.charger())
        self.minuteur.start(30_000)

    def _rep(self, i):
        une = i == 0
        self.l_le.setVisible(une)
        self.e_date.setVisible(une)

    def dire(self, message, ton=None):
        self.l_msg.setText(message)
        self.l_msg.setVisible(bool(message))
        definir_ton(self.l_msg, ton)

    def showEvent(self, e):
        super().showEvent(e)
        self.charger()

    # ---------------------------------------------------------------- réseau
    def _lancer(self, quoi, corps=None):
        cnx = _cnx(self.page)
        if cnx is None:
            self.vide.setText("Relais non configuré (Paramètres).")
            self.vide.show()
            return
        if self._occupe and corps is None:
            return
        self._occupe = True
        relais, jeton = cnx.relais, cnx.jeton

        def travail():
            try:
                d = modifier_programmation(relais, jeton, corps) if corps else lire_programmation(relais, jeton)
                self._fin.emit(d, "", "", quoi)
            except client.ErreurRelais as e:
                self._fin.emit(None, e.genre, e.message, quoi)
            except Exception as e:  # noqa: BLE001
                self._fin.emit(None, "format", f"Réponse inattendue ({type(e).__name__}).", quoi)
        threading.Thread(target=travail, daemon=True).start()

    def charger(self):
        self._lancer("lire")

    def _recu(self, d, genre, message, quoi):
        self._occupe = False
        self.b_ajouter.setEnabled(True)
        if genre:
            if quoi == "lire":
                self.vide.setText("Programmation indisponible : relais pas encore à jour (v0.9)." if genre ==
                                  "introuvable" else message)
                self.vide.show()
            else:
                self.dire(message, "attention" if genre in ("requete", "occupe", "refus") else "panne")
                if self._signature is not None:
                    self._signature = None
                    self.afficher(self.donnees)          # interrupteur remis comme sur le serveur
            return
        if quoi == "ajouter":
            self.dire("Tâche programmée : enregistrée sur le serveur.", "ok")
        elif quoi == "supprimer":
            self.dire("Tâche supprimée.", "ok")
        elif quoi == "activer":
            self.dire("", None)
        self.afficher(d)

    def afficher(self, d):
        self.donnees = d
        if d is None:
            return
        taches = d["taches"]
        self.l_compte.setText(f"{len(taches)} / {d['max']}")
        sig = tuple((t["id"], t["actif"], t.get("prochaine"), str(t.get("derniere"))) for t in taches)
        if sig == self._signature:
            return
        self._signature = sig
        for w in self._lignes:
            self.v_lignes.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._lignes = []
        for i, t in enumerate(sorted(taches, key=lambda x: (not x["actif"], x.get("prochaine") or "9", x["heure"]))):
            if i:
                s = Separateur()
                self._lignes.append(s)
                self.v_lignes.addWidget(s)
            l = LigneTache(t)
            l.basculer.connect(self.activer)
            l.supprimer.connect(self.demander_suppression)
            self._lignes.append(l)
            self.v_lignes.addWidget(l)
        self.vide.setText("Aucune tâche programmée.")
        self.vide.setVisible(not taches)
        self.b_ajouter.setEnabled(len(taches) < d["max"])

    # ---------------------------------------------------------------- actions
    def lire_formulaire(self):
        """(corps, erreur)."""
        heure = lire_heure(self.e_heure.text())
        if heure is None:
            return None, "Heure attendue : HH:MM (ex. 23:00)."
        corps = {"op": "ajouter", "cible": SITES[self.seg_site.choix], "sens": SENS[self.seg_sens.choix],
                 "heure": heure, "repetition": REPETITIONS[self.seg_rep.choix]}
        if corps["repetition"] == "une_fois":
            jour = lire_date(self.e_date.text())
            if jour is None:
                return None, "Date attendue : JJ/MM/AAAA (ex. 24/12/2026)."
            if datetime.fromisoformat(f"{jour}T{heure}") <= datetime.now():
                return None, "Cette date et cette heure sont déjà passées."
            corps["date"] = jour
        return corps, None

    def demander_ajout(self):
        corps, erreur = self.lire_formulaire()
        if erreur:
            self.dire(erreur, "attention")
            return
        self.dire("", None)
        t = {"cible": corps["cible"], "sens": corps["sens"], "heure": corps["heure"], "repetition": corps["repetition"],
             "date": corps.get("date"), "actif": True, "prochaine": None, "derniere": None}
        quand = detail_tache(t).lower()
        expl = (f"À l'heure dite, le relais dépose l'ordre « {VERBES[corps['sens']]} » pour le gardien du site, comme "
                f"un clic sur le bouton de sa carte ({quand}). Visible dans l'Historique (« Programmé »).")
        avert = ""
        if corps["sens"] == "off":
            avert = ("Le site restera éteint jusqu'à ce que tu le rallumes (ou une autre tâche « Allumer »)."
                     if corps["cible"] != "cloud" else
                     "Coupe l'accès au cloud par Tailscale : personne ne pourra l'ouvrir de l'extérieur.")
        confirmation_de(self).ouvrir_texte(
            "PROGRAMMATION · " + corps["cible"].upper(), titre_tache(corps) + " " + quand + " ?", expl, "Programmer",
            "horloge", danger=corps["sens"] == "off", avert=avert, rappel=lambda: self._envoyer_ajout(corps))

    def _envoyer_ajout(self, corps):
        self.b_ajouter.setEnabled(False)
        self.dire("Envoi au relais…", "info")
        self._lancer("ajouter", corps)

    def activer(self, ident, actif):
        self._lancer("activer", {"op": "activer", "id": ident, "actif": bool(actif)})

    def demander_suppression(self, ident):
        t = next((x for x in (self.donnees or {}).get("taches", []) if x["id"] == ident), None)
        if t is None:
            return
        confirmation_de(self).ouvrir_texte(
            "PROGRAMMATION", f"Supprimer « {titre_tache(t)} » ?", detail_tache(t) + ". La tâche est retirée du "
            "serveur ; les ordres déjà exécutés restent dans l'Historique.", "Supprimer", "poubelle", danger=True,
            rappel=lambda: self._lancer("supprimer", {"op": "supprimer", "id": ident}))
