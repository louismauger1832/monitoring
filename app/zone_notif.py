"""Icône près de l'horloge et alertes Windows (add-ons 1 et 2 choisis par Louis le 03/12/2026).

- Icône de la zone de notification : logo de l'appli + point de couleur (vert / orange / violet / rouge / gris), infobulle
  avec le résumé, menu (Ouvrir, Alertes, Démarrer avec Windows, Garder ouvert à la fermeture, Quitter).
- La croix de la fenêtre la range près de l'horloge (si « Garder ouvert » est coché) : le suivi et les alertes continuent.
- Alertes : un site tombe en panne / revient, un gardien relance un site, batterie sous 15 % en décharge, relais
  injoignable depuis 30 s ; v0.7 (lot 1) : disque ≥ 90 %, température ≥ 80 °C et RAM ≥ 90 % (3 mesures de suite),
  avec réarmement sous 85 % / 72 °C / 85 % ; sauvegarde trop vieille, absente ou en échec (GET /v2/sauvegardes) ;
  v0.9 (J10 lot D) : certificat HTTPS d'un site sous 14 j / 3 j ou refusé (GET /v2/certificats).
  v0.9 (J10 lot F) : relance automatique d'un gardien par le relais, gardien suspendu (GET /v2/supervision).
  Chaque alerte n'est donnée qu'une fois par changement.
La logique des alertes (`Alertes.comparer`) est pure : testée sans écran.
"""
import os
import sys
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import config, theme
from .pages import etat_du_site

CLE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOM_RUN = "Monitoring"
SEUIL_BATTERIE = 15
DELAI_HORS_LIGNE = 30
# v0.7 (lot 1, choix de Louis « Alerte disque/temp/RAM ») : (seuil d'alerte, seuil de réarmement, mesures de suite).
# Une alerte par franchissement ; elle ne revient qu'après être repassé sous le seuil de réarmement (hystérésis).
SEUILS_RESSOURCES = {
    "disque": (90.0, 85.0, 1),          # % du disque utilisé
    "temperature": (80.0, 72.0, 3),     # °C, 3 mesures de suite (≈ 15 s) : pas pour un pic d'une seconde
    "ram": (90.0, 85.0, 3),             # % de la RAM utilisée, 3 mesures de suite
}
ETATS_SAUVEGARDE_MAUVAIS = ("vieille", "absente", "erreur")


def mesures_ressources(etat):
    """{"disque": %, "temperature": °C, "ram": %} (None si la mesure manque) depuis /v2/etat normalisé."""
    sy = etat.get("systeme") or {}

    def pct(d):
        d = d or {}
        u, t = d.get("utilise"), d.get("total")
        return 100.0 * u / t if isinstance(u, (int, float)) and isinstance(t, (int, float)) and t > 0 else None
    tc = sy.get("temperature_c")
    return {"disque": pct(sy.get("disque_go")), "ram": pct(sy.get("ram_mo")),
            "temperature": float(tc) if isinstance(tc, (int, float)) and not isinstance(tc, bool) else None}


# ---------------------------------------------------------------------------------------------- alertes (pur)
class Alertes:
    """Compare deux états successifs et rend les alertes à montrer : [(titre, texte, niveau)].
    `reglages` (le config de l'appli, lu à chaque fois) : cases de la page Paramètres « alerte_disque »,
    « alerte_temperature », « alerte_ram », « alerte_sauvegarde » (et les anciennes clés générales « alertes_ressources »,
    « alertes_sauvegardes »), vraies par défaut ; le suivi continue (pas d'alerte en rafale quand on recoche)."""

    def __init__(self, reglages=None):
        self.reglages = reglages if reglages is not None else {}
        self.sites = {}                 # id -> dernier état connu
        self.batterie_basse = False
        self.hors_ligne_depuis = None
        self.hors_ligne_dit = False
        self.ressources = {k: {"haut": False, "suite": 0} for k in SEUILS_RESSOURCES}
        self.sauv = {}                  # id -> dernier état connu de la sauvegarde
        from .systeme import AlertesSysteme   # v0.8 (J9 lot A) : refus ssh, sécurité en attente, santé du disque
        self.systeme = AlertesSysteme(self.reglages)
        self.certs = {}                 # v0.9 (J10 lot D) : id -> dernier niveau du certificat HTTPS
        from .supervision import AlertesSupervision   # v0.9 (J10 lot F) : relances automatiques des gardiens
        self.superv = AlertesSupervision()

    def supervision(self, donnees):
        """v0.9 (J10 lot F) : GET /v2/supervision normalisé -> relance automatique (gardien), suspension (panne),
        retour (ok). Case « alerte_supervision » (le suivi continue quand elle est décochée)."""
        sortie = self.superv.comparer(donnees)
        return sortie if self.reglages.get("alerte_supervision", True) else []

    def certificats(self, donnees):
        """v0.9 (J10 lot D) : GET /v2/certificats normalisé (app/latence.py) -> alerte quand un certificat passe sous
        14 j (attention) ou 3 j / refusé (panne), une fois par changement ; « de nouveau valable » au retour.
        Illisible (site éteint) : rien (la panne du site a déjà son alerte). Case « alerte_certificat »."""
        sortie = []
        for sid, c in ((donnees or {}).get("sites") or {}).items():
            niveau, ancien = c.get("niveau"), self.certs.get(sid)
            if niveau == "inconnu":
                continue
            self.certs[sid] = niveau
            if niveau == ancien:
                continue
            nom, j = c.get("nom") or sid, c.get("jours_restants")
            if niveau == "panne" and ancien != "panne":
                sortie.append((f"Certificat HTTPS : {nom}", (f"Il expire dans {int(j)} j" if c.get("valide") and
                               j is not None else (c.get("erreur") or "Certificat refusé")) + " : le site ne sera plus "
                               "joignable en HTTPS. Relance « tailscale serve » du site.", "panne"))
            elif niveau == "attention" and ancien not in ("attention", "panne"):
                sortie.append((f"Certificat HTTPS bientôt expiré : {nom}", f"Il expire dans {int(j or 0)} j ; Tailscale "
                               "le renouvelle d'habitude seul, sinon relance « tailscale serve » du site.", "attention"))
            elif niveau == "ok" and ancien in ("attention", "panne"):
                sortie.append((f"Certificat HTTPS renouvelé : {nom}", f"Valable encore {int(j or 0)} j.", "ok"))
        return sortie if self.reglages.get("alerte_certificat", True) else []

    def _ressources(self, etat):
        sortie = []
        m = mesures_ressources(etat)
        for cle, (seuil, rearme, suite) in SEUILS_RESSOURCES.items():
            v, s = m[cle], self.ressources[cle]
            if v is None:
                s["suite"] = 0                  # mesure manquante : on ne compte pas, on ne réarme pas
                continue
            if v >= seuil:
                s["suite"] += 1
                if not s["haut"] and s["suite"] >= suite:
                    s["haut"] = True
                    sortie.append(self._texte_ressource(cle, v, etat))
            else:
                s["suite"] = 0
                if s["haut"] and v < rearme:
                    s["haut"] = False
        if not self.reglages.get("alertes_ressources", True):
            return []
        # réglages de la page Paramètres (lot 3) : une case par ressource
        cles = {"Disque": "alerte_disque", "Serveur à": "alerte_temperature", "Mémoire": "alerte_ram"}
        return [a for a in sortie if all(self.reglages.get(c, True) for debut, c in cles.items() if a[0].startswith(debut))]

    @staticmethod
    def _texte_ressource(cle, v, etat):
        sy = etat.get("systeme") or {}
        if cle == "disque":
            d = sy.get("disque_go") or {}
            libre = (d.get("total") or 0) - (d.get("utilise") or 0)
            return (f"Disque du serveur plein à {round(v)} %", f"Il reste environ {libre} Go : fais de la place "
                    "(archives, anciennes sauvegardes).", "attention")
        if cle == "temperature":
            return (f"Serveur à {round(v)} °C", "Le processeur chauffe depuis plusieurs mesures : regarde la charge "
                    "et l'aération du PC.", "panne")
        return (f"Mémoire du serveur à {round(v)} %", "La RAM est presque pleine depuis plusieurs mesures : un service "
                "consomme peut-être trop.", "attention")

    def sauvegardes(self, donnees):
        """Résultat de GET /v2/sauvegardes -> alertes « sauvegarde trop vieille / absente / en échec » (une par
        passage à un mauvais état, rien au premier passage si tout va bien ; « de nouveau à jour » au retour)."""
        sortie = []
        for e in (donnees or {}).get("elements") or []:
            ident, etat = e.get("id"), e.get("etat")
            ancien = self.sauv.get(ident)
            self.sauv[ident] = etat
            if etat == ancien:
                continue
            nom = e.get("nom") or ident
            if etat in ETATS_SAUVEGARDE_MAUVAIS and ancien not in ETATS_SAUVEGARDE_MAUVAIS:
                titre = {"vieille": f"Sauvegarde trop vieille : {nom}", "absente": f"Aucune sauvegarde : {nom}",
                         "erreur": f"Sauvegarde en échec : {nom}"}[etat]
                age = e.get("age_h")
                texte = (e.get("detail") or "") + (f" (dernière il y a {_age_texte(age)})" if age is not None else "")
                sortie.append((titre, texte.strip(), "attention"))
            elif etat == "ok" and ancien in ETATS_SAUVEGARDE_MAUVAIS:
                sortie.append((f"Sauvegarde de nouveau à jour : {nom}", e.get("detail") or "", "ok"))
        if not self.reglages.get("alertes_sauvegardes", True) or not self.reglages.get("alerte_sauvegarde", True):
            return []
        return sortie

    def comparer(self, etat):
        sortie = []
        if self.hors_ligne_dit:
            sortie.append(("Relais de nouveau joignable", "Monitoring reçoit de nouveau les mesures du serveur.", "ok"))
        self.hors_ligne_depuis, self.hors_ligne_dit = None, False
        for s in etat.get("sites") or []:
            sid = s.get("id") or s.get("nom")
            nouveau = etat_du_site(s, etat)
            ancien = self.sites.get(sid)
            self.sites[sid] = nouveau
            if ancien is None or ancien == nouveau:
                continue
            nom = s.get("nom") or sid
            if nouveau in ("panne", "vide") and ancien not in ("panne", "vide"):
                sortie.append((f"{nom} : en panne", "Le site ne répond plus. Le gardien va tenter de le relancer.",
                               "panne"))
            elif nouveau == "gardien" and ancien != "gardien":
                sortie.append((f"{nom} : relance par le gardien", "Le gardien relance le site.", "gardien"))
            elif nouveau == "ok" and ancien in ("panne", "vide", "gardien"):
                sortie.append((f"{nom} : de nouveau en ligne", "Le site répond normalement.", "ok"))
        b = ((etat.get("systeme") or {}).get("batterie")) or {}
        niveau, sens = b.get("niveau"), b.get("etat")
        if niveau is not None:
            if niveau < SEUIL_BATTERIE and sens == "decharge" and not self.batterie_basse:
                self.batterie_basse = True
                sortie.append((f"Batterie du serveur à {niveau} %", "Le PC serveur est sur batterie : branche-le.",
                               "panne"))
            elif self.batterie_basse and (niveau >= SEUIL_BATTERIE + 5 or sens != "decharge"):
                self.batterie_basse = False
        sortie += self._ressources(etat)            # v0.7 lot 1 : disque / température / RAM
        return sortie

    def echec(self, maintenant=None):
        maintenant = time.monotonic() if maintenant is None else maintenant
        if self.hors_ligne_depuis is None:
            self.hors_ligne_depuis = maintenant
        if not self.hors_ligne_dit and maintenant - self.hors_ligne_depuis >= DELAI_HORS_LIGNE:
            self.hors_ligne_dit = True
            return [("Relais injoignable", "Monitoring n'atteint plus le serveur depuis 30 s (réseau ou Tailscale ?).",
                     "inconnu")]
        return []


def _age_texte(h):
    h = float(h)
    if h < 1:
        return f"{round(h * 60)} min"
    return f"{round(h)} h" if h < 72 else f"{round(h / 24)} j"


# ---------------------------------------------------------------------------------------------- démarrage Windows
def commande_lancement():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    script = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    return f'"{pyw if os.path.exists(pyw) else exe}" "{script}"'


def demarrage_actif():
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_RUN) as k:
            winreg.QueryValueEx(k, NOM_RUN)
        return True
    except OSError:
        return False


def regler_demarrage(actif):
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_RUN, 0, winreg.KEY_SET_VALUE) as k:
            if actif:
                winreg.SetValueEx(k, NOM_RUN, 0, winreg.REG_SZ, commande_lancement() + " --cache")
            else:
                try:
                    winreg.DeleteValue(k, NOM_RUN)
                except OSError:
                    pass
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------------------------- icône
def icone_ton(ton):
    base = QApplication.windowIcon().pixmap(64, 64) if not QApplication.windowIcon().isNull() else QPixmap(64, 64)
    if QApplication.windowIcon().isNull():
        base.fill(Qt.GlobalColor.transparent)
    pm = QPixmap(base)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(theme.ton(ton))
    c.setAlphaF(1.0)
    p.setPen(QColor(0, 0, 0, 150))
    p.setBrush(c)
    p.drawEllipse(36, 36, 26, 26)
    p.end()
    return QIcon(pm)


class ZoneNotif(QObject):
    ouvrir = Signal()

    def __init__(self, fenetre):
        super().__init__(fenetre)
        self.f = fenetre
        self.conf = fenetre.conf
        self.alertes = Alertes(self.conf)   # v0.7 lot 1 : lit alertes_ressources / alertes_sauvegardes
        self.quitter_vraiment = False
        self.prevenu_rangement = False
        self._ton = None
        self.tray = None
        # J8 lot 3 : le menu est construit même sans zone de notification (essais) ; ses cases suivent la page
        # Paramètres dans les deux sens (parametres.regler + bus des réglages).
        from .parametres import bus
        from .raccourci import LIBELLE, disponible as raccourci_possible
        self.cases = {}
        m = QMenu()
        self.menu = m
        a = m.addAction("Ouvrir Monitoring")
        a.triggered.connect(self.montrer)
        a = m.addAction("Paramètres…")
        a.triggered.connect(self.ouvrir_parametres)
        m.addSeparator()
        self.a_alertes = self._case(m, "Alertes Windows", "alertes", True)
        self.a_garder = self._case(m, "Rester près de l'horloge à la fermeture", "garder_ouvert", True)
        if os.name == "nt":
            self.a_demarrage = self._case(m, "Démarrer avec Windows", "demarrage", demarrage_actif())
        m.addSeparator()
        self._case(m, "Résumé du matin", "resume_matin", False)
        if raccourci_possible():
            self._case(m, f"Raccourci {LIBELLE}", "raccourci", False)
        self._case(m, "Mode compact", "compact", False)
        m.addSeparator()
        q = m.addAction("Quitter")
        q.triggered.connect(self.quitter)
        bus(fenetre).change.connect(self._reglage_change)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return                                       # essais sans écran : alertes calculées, rien d'affiché
        self.tray = QSystemTrayIcon(self)
        self.tray.setToolTip("Monitoring")
        self.tray.activated.connect(self._active)
        self.tray.messageClicked.connect(self.montrer)
        self.tray.setContextMenu(m)
        self.regler("inconnu", "Monitoring · en attente de la première mesure")
        self.tray.show()
        QApplication.instance().setQuitOnLastWindowClosed(False)

    def _case(self, menu, texte, cle, defaut):
        a = QAction(texte, menu)
        a.setCheckable(True)
        a.setChecked(bool(defaut) if cle == "demarrage" else bool(self.conf.get(cle, defaut)))

        def changer(v):
            from .parametres import regler
            retenu = regler(self.f, cle, bool(v))        # config.json (ou registre) + page Paramètres
            if retenu != bool(v):
                self._reglage_change(cle, retenu)
        a.toggled.connect(changer)
        menu.addAction(a)
        self.cases[cle] = a
        return a

    def _reglage_change(self, cle, v):
        a = self.cases.get(cle)
        if a is not None and a.isChecked() != bool(v):
            a.blockSignals(True)
            a.setChecked(bool(v))
            a.blockSignals(False)

    def ouvrir_parametres(self):
        self.montrer()
        if "parametres" in getattr(self.f, "pages", {}):
            self.f.aller("parametres")

    # -- état -----------------------------------------------------------------------------------------------------
    def regler(self, ton, infobulle):
        if self.tray is None:
            return
        if ton != self._ton:
            self._ton = ton
            self.tray.setIcon(icone_ton(ton))
        self.tray.setToolTip(infobulle[:120])

    def recu(self, etat):
        r = etat.get("resume") or {}
        ton = {"ok": "ok", "attention": "attention", "panne": "panne"}.get(r.get("niveau"), "inconnu")
        if any(etat_du_site(s, etat) == "gardien" for s in etat.get("sites") or []):
            ton = "gardien" if ton != "panne" else ton
        self.regler(ton, "Monitoring · " + (r.get("texte") or r.get("titre") or "état reçu"))
        self._montrer_alertes(self.alertes.comparer(etat))

    def echec(self, message):
        self.regler("inconnu", "Monitoring · hors ligne · " + (message or ""))
        self._montrer_alertes(self.alertes.echec())

    def sauvegardes_recues(self, donnees):
        """v0.7 lot 1 : résultat de GET /v2/sauvegardes (relu toutes les 10 min) -> alerte si trop vieille."""
        self._montrer_alertes(self.alertes.sauvegardes(donnees))

    def systeme_recu(self, quoi, donnees):
        """v0.8 (J9 lot A) : /v2/securite, /v2/majsys, /v2/disque (page Système) -> alertes."""
        self._montrer_alertes(self.alertes.systeme.comparer(quoi, donnees))

    def certificats_recus(self, donnees):
        """v0.9 (J10 lot D) : /v2/certificats (lu toutes les heures par la page Sites) -> alerte certificat."""
        self._montrer_alertes(self.alertes.certificats(donnees))

    def supervision_recue(self, donnees):
        """v0.9 (J10 lot F) : /v2/supervision (bloc d'Admin › Actions, toutes les 2 min) -> alertes."""
        self._montrer_alertes(self.alertes.supervision(donnees))

    def _montrer_alertes(self, liste):
        if not liste or self.tray is None or not self.conf.get("alertes", True):
            return
        icone = {"panne": QSystemTrayIcon.MessageIcon.Critical, "gardien": QSystemTrayIcon.MessageIcon.Warning,
                 "inconnu": QSystemTrayIcon.MessageIcon.Warning, "attention": QSystemTrayIcon.MessageIcon.Warning}
        if len(liste) > 2:                                # plusieurs d'un coup : une seule bulle
            titre = f"{len(liste)} changements sur le serveur"
            texte = " · ".join(t for t, _, _ in liste)
            niveau = "panne" if any(n == "panne" for _, _, n in liste) else "inconnu"
            liste = [(titre, texte, niveau)]
        for titre, texte, niveau in liste:
            self.tray.showMessage(titre, texte, icone.get(niveau, QSystemTrayIcon.MessageIcon.Information), 8000)

    # -- fenêtre --------------------------------------------------------------------------------------------------
    def _active(self, raison):
        if raison in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.f.isVisible() and not self.f.isMinimized() and self.f.isActiveWindow():
                self.f.hide()
            else:
                self.montrer()

    def montrer(self):
        prep = getattr(self.f, "preparer_apparition", None)
        if prep is not None:
            prep()                                       # 1re apparition après un lancement --cache : sans gris
        self.f.showNormal()
        self.f.raise_()
        self.f.activateWindow()

    def garder_a_la_fermeture(self):
        """Vrai si la croix doit ranger la fenêtre près de l'horloge au lieu de quitter."""
        if self.tray is None or self.quitter_vraiment or not self.conf.get("garder_ouvert", True):
            return False
        if not self.prevenu_rangement:
            self.prevenu_rangement = True
            self.tray.showMessage("Monitoring reste ouvert", "Il continue de surveiller le serveur près de l'horloge. "
                                  "Clic droit sur l'icône → Quitter pour le fermer.",
                                  QSystemTrayIcon.MessageIcon.Information, 6000)
        return True

    def quitter(self):
        """J10 lot I : arrêt propre (minuteurs, ssh, icône) puis sortie garantie du processus (app/sortie.py)."""
        self.quitter_vraiment = True
        if self.tray is not None:
            self.tray.hide()
        from . import sortie
        sortie.quitter(self.f)
