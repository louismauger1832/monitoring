"""Vue d'ensemble (J3 lot V) : alertes, cartes Batterie / Consommation / Processeur / Mémoire, courbe 12 h, les 5
processus les plus gourmands avec « Arrêter ».

Besoin (Louis, points 1, 3, 14, 20) : en ouvrant l'appli, sans cliquer, il voit la batterie et la conso, le processeur
et les gourmands, et un résumé « tout va bien » ou ce qui cloche. Face à un pic, il voit le coupable et peut l'arrêter.
Chaque chiffre l'emmène à sa cause (l'onglet, déjà filtré).

Règles toujours vraies :
  1. Un mot = une mesure : « Processeur » = cpu.pct (utilisation réelle 0-100 % de la machine) ; la charge Linux est
     appelée « charge », jamais un %. « Consommation » = watts : RAPL (processeur seul) + batterie (machine entière).
  2. Rien ne bouge sous la souris : tailles fixes (bandeau, cartes, lignes du top 5) ; l'ordre du top 5 suit la
     règle commune (ui.listes.OrdreStable : GELÉ souris dessus ou confirmation en cours, sinon écart minimal) ;
     une confirmation d'arrêt vise le processus vu au 1er clic (pid + nom + début), jamais celui qui a pris sa place,
     et « Confirmer » n'apparaît jamais sous le curseur (un double-clic tombe sur « Annuler »).
  3. Une alerte n'est jamais une coupure voulue : site éteint par Louis (pastille « eteint ») ou annoncé (travaux,
     relance, gardien) = pas une panne ; batterie faible seulement SUR BATTERIE ; un arrêt du PC n'est pas une alerte.
     Grave = notification Windows (une fois par apparition) ; mineur = couleur dans le bandeau.
  4. Une page cachée ne dessine rien et ne demande rien au relais ; l'historique est demandé par morceaux (seulement
     les minutes qui manquent), une fois par minute tant que la page est visible.
  5. Hors ligne, les derniers chiffres restent, grisés.
  6. (J22, Louis 01/01/2027) Au survol de « Tout va bien · 4 sites en ligne · 25 services actifs », une bulle dit
     quels sites sont en ligne (et ceux qui ne le sont pas), quels services sont actifs et depuis quand. Elle est
     faite UNIQUEMENT avec l'état déjà reçu (flux : sites[], services[], champ `depuis` epoch ou ISO ; absent ou
     illisible -> « depuis ? », jamais d'exception) ; « en ligne » = même règle que les alertes (site_en_ligne) ;
     la bulle est fille de la fenêtre et transparente à la souris (rien ne bouge, rien ne se clique dessous) ; elle
     disparaît quand la souris quitte le résumé, quand une alerte remplace « Tout va bien » ou quand la page se
     cache ; les services sont rangés en colonnes pour tenir dans la fenêtre (noms coupés « … »).
Architecture : les alertes sont calculées par un objet sans dessin (Alertes) abonné à l'état central même quand la
page est cachée (une notification grave ne doit pas attendre qu'on revienne sur la Vue) ; le dessin (BandeauAlertes)
ne suit que si la page est visible. Comparé à : alertes calculées par le relais (rejeté : le résumé v2 est un seul
texte, sans gravité par cause ni cible cliquable) ; alertes recalculées dans le bandeau (rejeté : rien quand la page
est cachée).

Navigation : `ouvrir(cle, filtre)` -> page.filtrer(filtre) si la page sait filtrer, puis Cadre.aller(cle).
Filtres posés : processus {"tri": "cpu" | "ram"} · {"pid", "nom", "debut"} · {"historique": t} ; batterie {"vue": "apercu" |
"watts" | "stats"} ; sites {"site": id} · {"service": nom} ; tailscale {} ; systeme {}.
"""
import json
import math
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QFontMetricsF, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QSizePolicy, QSystemTrayIcon, QVBoxLayout, QWidget

from .requetes import en_dict
from .ui import cartes, graphique, icones, theme
from .ui.graphique import Graphique, Serie
from .ui.listes import CONFIRMATION_S, OrdreStable
from .ui.theme import duree_txt, nombre

CLES_SUIVIES = frozenset({"*", "batterie", "conso_w", "cpu", "ram", "processus"})
CLES_ALERTES = frozenset({"*", "batterie", "cpu", "sites", "services", "tailscale", "v2"})
CLES_LENTES = frozenset({"*", "sites", "services", "tailscale", "v2"})
LIGNES_DETAIL = 3
NB_GOURMANDS = 5
DUREE_COURBE_S = 12 * 3600
PERIODE_HISTO_MS = 60_000
RESULTAT_MS = 6000

# Seuils des alertes (une seule table, lue par alertes())
SEUILS = {"cpu_mineur": (80.0, 60), "cpu_grave": (90.0, 300),        # (%, secondes d'affilée)
          "batterie_mineur": 20, "batterie_grave": 10, "temp_mineur": 85, "disque_mineur": 0.90}
ANNONCES = {"modif": "travaux annoncés", "relance": "relance annoncée", "gardien": "un gardien agit"}
VOULU = {"eteint"}             # pastille posée par Louis : coupure voulue, jamais une alerte


# ------------------------------------------------------------------ formats (virgule française : theme.nombre)
def duree_min(m):
    if not isinstance(m, (int, float)) or isinstance(m, bool) or m < 0:
        return None
    m = int(round(m))
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


ETATS_BATTERIE = {"decharge": "En décharge", "charge": "En charge", "pleine": "Pleine", "secteur": "Sur secteur",
                  "inconnu": "État inconnu"}


def textes_batterie(b):
    """(chiffre, unité, légende, [détails]) de la carte Batterie à partir de etat["batterie"]."""
    b = b if isinstance(b, dict) else {}
    pct = b.get("pct")
    etat = ETATS_BATTERIE.get(b.get("etat"), "État inconnu" if b.get("etat") is None else str(b.get("etat")))
    if b.get("secteur") and b.get("etat") not in ("charge", "pleine"):
        etat += " · secteur"
    details = []
    reste = duree_min(b.get("autonomie_min"))
    pleine = duree_min(b.get("pleine_dans_min"))
    if b.get("etat") == "decharge" and reste:
        details.append(f"Autonomie ≈ {reste}")
    elif b.get("etat") == "charge" and pleine:
        details.append(f"Pleine dans ≈ {pleine}")
    elif b.get("etat") in ("pleine", "secteur", "charge") or (b.get("secteur") is True and b.get("etat") != "decharge"):
        details.append("Sur secteur")
    else:
        details.append("Autonomie : —")          # en décharge sans estimation, ou état inconnu : rien n'est affirmé
    details.append(f"{nombre(b.get('energie_wh'), 1)} / {nombre(b.get('pleine_wh'), 1)} Wh")
    sante = b.get("sante_pct")
    details.append(f"Santé {nombre(sante)} % · {nombre(b.get('cycles'))} cycles" if sante is not None else "Santé —")
    return nombre(pct), "%", etat, details


def textes_conso(c, b):
    """Carte Consommation : RAPL (processeur seul, toujours mesuré) + batterie (machine entière, en décharge)."""
    c = c if isinstance(c, dict) else {}
    b = b if isinstance(b, dict) else {}
    rapl, bat = c.get("cpu_rapl"), c.get("batterie")
    if isinstance(bat, (int, float)) and bat > 0:
        valeur, legende = nombre(bat, 1), "Machine (batterie)"
    elif rapl is not None:
        valeur, legende = nombre(rapl, 2), "Processeur seul (RAPL)"
    else:
        valeur, legende = "—", "Consommation non mesurée"
    details = [f"Processeur (RAPL) : {nombre(rapl, 2)} W" if rapl is not None else "Processeur (RAPL) : —",
               f"Batterie : {nombre(bat, 1)} W" if bat is not None else
               ("Batterie : sur secteur, non mesurée" if b.get("secteur") else "Batterie : —"),
               ""]
    return valeur, "W", legende, details


def textes_cpu(c):
    c = c if isinstance(c, dict) else {}
    pct = c.get("pct")
    fils = c.get("par_fil")
    fils_txt = " · ".join(nombre(x) for x in fils) + " %" if isinstance(fils, list) and fils else "—"
    charge = c.get("charge")
    charge_txt = " · ".join(nombre(x, 1) for x in charge) if isinstance(charge, list) and charge else "—"  # tient en vif
    temp = c.get("temp_c")
    return nombre(pct, 1), "%", "Usage réel", [
        f"Par fil : {fils_txt}",
        f"Température : {nombre(temp, 0)} °C" if temp is not None else "Température : —",
        f"Charge 1·5·15 min : {charge_txt}"]


def textes_ram(r):
    r = r if isinstance(r, dict) else {}
    u, t = r.get("utilise_mo"), r.get("total_mo")
    ok = isinstance(u, (int, float)) and isinstance(t, (int, float)) and t > 0
    go = f"{nombre(u / 1024, 1)} / {nombre(t / 1024, 1)} Go" if ok else "Utilisée : —"     # court : entier à 960 en vif
    s, st = r.get("swap_mo"), r.get("swap_total_mo")
    swap = f"Swap : {nombre(s)} / {nombre(st)} Mo" if s is not None and st is not None else "Swap : —"
    return nombre(100 * u / t, 0) if ok else "—", "%", go, [f"{nombre(u)} / {nombre(t)} Mo", swap, ""]


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# ------------------------------------------------------------------ alertes (sans Qt : testables seules)
class Alerte(tuple):
    """(gravite, cle, texte, onglet, filtre) ; gravite ∈ grave | mineur. cle : stable tant que la cause dure."""
    __slots__ = ()

    def __new__(cls, gravite, cle, texte, onglet, filtre=None):
        return tuple.__new__(cls, (gravite, cle, texte, onglet, filtre or {}))

    gravite = property(lambda s: s[0])
    cle = property(lambda s: s[1])
    texte = property(lambda s: s[2])
    onglet = property(lambda s: s[3])
    filtre = property(lambda s: s[4])


def alertes_lentes(d):
    """Alertes des données lentes (sites, services, Tailscale, disque : 5 s) ; recalculées seulement quand elles
    changent (Alertes._sur_change)."""
    d = d if isinstance(d, dict) else {}
    res = []
    pastilles_eteintes = set()
    for s in d.get("sites") or []:
        if not isinstance(s, dict):
            continue
        nom, sid = s.get("nom") or s.get("id") or "site", s.get("id")
        p = (s.get("pastille") or {}).get("etat") if isinstance(s.get("pastille"), dict) else None
        if p in VOULU:
            pastilles_eteintes.update(s.get("services") or [])
            continue
        if p in ANNONCES:
            pastilles_eteintes.update(s.get("services") or [])
            res.append(Alerte("mineur", f"annonce:{sid}", f"{nom} : {ANNONCES[p]}", "sites", {"site": sid}))
            continue
        local, https = s.get("local"), s.get("https")
        if isinstance(local, dict) and (local.get("code") is None or local.get("code") >= 500):
            res.append(Alerte("grave", f"site:{sid}", f"{nom} ne répond pas", "sites", {"site": sid}))
        elif isinstance(https, dict) and (https.get("code") is None or https.get("code") >= 500):
            res.append(Alerte("mineur", f"https:{sid}", f"{nom} injoignable en HTTPS", "sites", {"site": sid}))
        if s.get("page_vide"):
            res.append(Alerte("mineur", f"vide:{sid}", f"{nom} : page d'accueil vide", "sites", {"site": sid}))
    for sv in d.get("services") or []:
        if not isinstance(sv, dict) or sv.get("nom") in pastilles_eteintes:
            continue
        if sv.get("actif") is not None and sv.get("actif") != "active":
            res.append(Alerte("mineur", f"service:{sv.get('nom')}", f"Service {sv.get('nom')} : {sv.get('actif')}",
                              "sites", {"service": sv.get("nom")}))
    ts = d.get("tailscale") if isinstance(d.get("tailscale"), dict) else {}
    if ts.get("dns_ok") is False:
        res.append(Alerte("mineur", "dns", f"DNS réécrit ({ts.get('dns')})", "tailscale"))
    for a in ts.get("appareils") or []:
        if isinstance(a, dict) and a.get("role") == "serveur" and a.get("en_ligne") is False:
            res.append(Alerte("mineur", f"ts:{a.get('nom')}", f"Tailscale : {a.get('nom')} hors ligne", "tailscale"))
    sys_ = ((d.get("v2") or {}).get("systeme") or {}) if isinstance(d.get("v2"), dict) else {}
    disque = sys_.get("disque_go") if isinstance(sys_, dict) else None
    if isinstance(disque, dict) and _num(disque.get("total")) and disque["total"] and _num(disque.get("utilise")) \
            and disque["utilise"] / disque["total"] > SEUILS["disque_mineur"]:
        res.append(Alerte("mineur", "disque", "Disque presque plein", "systeme"))
    return res


def alertes_vives(d, cpu_depuis=None):
    """Alertes des chiffres vivants (processeur, température, batterie : 0,7 s)."""
    d = d if isinstance(d, dict) else {}
    res = []
    t = d.get("t") if _num(d.get("t")) else None
    cpu = d.get("cpu") if isinstance(d.get("cpu"), dict) else {}
    depuis = cpu_depuis or {}
    for cle, gravite in (("cpu_grave", "grave"), ("cpu_mineur", "mineur")):
        seuil, duree = SEUILS[cle]
        t0 = depuis.get(cle)
        if t is not None and t0 is not None and t - t0 >= duree and _num(cpu.get("pct")) and cpu["pct"] >= seuil:
            minutes = int((t - t0) // 60)
            res.append(Alerte(gravite, "cpu", f"Processeur à {nombre(cpu['pct'], 0)} % depuis {minutes} min",
                              "processus", {"tri": "cpu"}))
            break
    if _num(cpu.get("temp_c")) and cpu["temp_c"] >= SEUILS["temp_mineur"]:
        res.append(Alerte("mineur", "temp", f"Processeur chaud : {nombre(cpu['temp_c'], 0)} °C", "processus",
                          {"tri": "cpu"}))
    b = d.get("batterie") if isinstance(d.get("batterie"), dict) else {}
    if b.get("etat") == "decharge" and not b.get("secteur") and _num(b.get("pct")):
        reste = duree_min(b.get("autonomie_min"))
        suite = f" (≈ {reste})" if reste else ""
        if b["pct"] <= SEUILS["batterie_grave"]:
            res.append(Alerte("grave", "batterie", f"Batterie faible : {nombre(b['pct'])} % sur batterie{suite}",
                              "batterie", {"vue": "apercu"}))
        elif b["pct"] <= SEUILS["batterie_mineur"]:
            res.append(Alerte("mineur", "batterie", f"Batterie basse : {nombre(b['pct'])} % sur batterie{suite}",
                              "batterie", {"vue": "apercu"}))
    return res


def alertes(d, cpu_depuis=None):
    """Liste des alertes de l'état v3 `d`, graves d'abord. cpu_depuis : {"cpu_mineur": t0, "cpu_grave": t0} = heure
    (serveur) depuis laquelle le processeur est au-dessus de chaque seuil sans interruption (Alertes le tient)."""
    graves_d_abord = alertes_vives(d, cpu_depuis) + alertes_lentes(d)
    graves_d_abord.sort(key=lambda a: 0 if a.gravite == "grave" else 1)
    return graves_d_abord


def _liste(x):
    return x if isinstance(x, list) else []


def site_en_ligne(s):
    """Même règle que alertes_lentes : ni éteint par Louis, ni annoncé, répond en local ET en HTTPS (code < 500)."""
    p = (s.get("pastille") or {}).get("etat") if isinstance(s.get("pastille"), dict) else None
    if p in VOULU or p in ANNONCES:
        return False
    local, https = s.get("local"), s.get("https")
    for r in (local, https):
        if isinstance(r, dict) and (not _num(r.get("code")) or r.get("code") >= 500):
            return False
    return True


def resume_ok(d):
    """Sous-texte de « Tout va bien » : « 4 sites en ligne · 18 services actifs » (sites comptés s'ils sont
    vraiment en ligne : un site éteint par Louis n'est pas une alerte, mais il n'est pas « en ligne » non plus)."""
    d = d if isinstance(d, dict) else {}
    sites = [s for s in _liste(d.get("sites")) if isinstance(s, dict)]
    services = [s for s in _liste(d.get("services")) if isinstance(s, dict) and s.get("actif") == "active"]
    morceaux = []
    if sites:
        n = sum(1 for s in sites if site_en_ligne(s))
        morceaux.append(f"{n} site{'s' if n > 1 else ''} en ligne")
        if n < len(sites):
            morceaux.append(f"{len(sites) - n} hors ligne")
    if services:
        morceaux.append(f"{len(services)} services actifs")
    return " · ".join(morceaux)


def instant(x):
    """Epoch (s) d'un champ `depuis` : nombre (epoch, lot S1 du J22) ou date ISO locale (relais d'avant) ; None si
    absent ou illisible."""
    if _num(x):
        return float(x) if x > 0 else None
    if isinstance(x, str) and x:
        try:
            from datetime import datetime
            return datetime.fromisoformat(x[:19]).timestamp()
        except ValueError:
            return None
    return None


def depuis_txt(x, maintenant):
    """« depuis 3 j 4 h » ; « depuis ? » si l'heure manque, est illisible ou dans l'avenir (horloges décalées)."""
    t = instant(x)
    if t is None or not _num(maintenant) or t > maintenant + 60:
        return "depuis ?"
    return "depuis " + duree_txt(max(0.0, maintenant - t))


def details_resume(d):
    """Contenu de la bulle du résumé (sans Qt, testé seul) : {"sites": [(nom, en_ligne, état, depuis)],
    "actifs": [(nom, depuis)], "inactifs": [(nom, état)]}. Tout vient de l'état déjà reçu."""
    d = d if isinstance(d, dict) else {}
    m = d.get("t") if _num(d.get("t")) else time.time()
    sites = []
    for s in _liste(d.get("sites")):
        if not isinstance(s, dict):
            continue
        nom = borner(str(s.get("nom") or s.get("id") or "site"), 60)
        oui = site_en_ligne(s)
        p = (s.get("pastille") or {}).get("etat") if isinstance(s.get("pastille"), dict) else None
        etat = "en ligne" if oui else ("éteint" if p in VOULU else ANNONCES.get(p, "hors ligne"))
        sites.append((nom, oui, etat, depuis_txt(s.get("depuis"), m) if oui else ""))
    actifs, inactifs = [], []
    for sv in _liste(d.get("services")):
        if not isinstance(sv, dict) or not sv.get("nom"):
            continue
        nom = borner(str(sv["nom"]), 60)
        if sv.get("actif") == "active":
            actifs.append((nom, depuis_txt(sv.get("depuis"), m)))
        else:
            inactifs.append((nom, borner(str(sv.get("actif") or "inconnu"), 30)))
    return {"sites": sites, "actifs": actifs, "inactifs": inactifs}


class Notifieur:
    """Notification Windows (zone de notification) pour une alerte grave. Rien si le système n'en a pas (hors
    écran, Linux sans barre) : QSystemTrayIcon.isSystemTrayAvailable() / supportsMessages(). L'icône n'est visible
    que tant qu'une alerte grave dure."""

    def __init__(self):
        self.icone = None
        self.envoyees = []          # (titre, texte) : tests

    def disponible(self):
        return QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()

    def notifier(self, titre, texte):
        self.envoyees.append((titre, texte))
        if not self.disponible():
            return False
        if self.icone is None:
            from PySide6.QtGui import QIcon
            self.icone = QSystemTrayIcon(QIcon(icones.pixmap("ensemble", theme.c("danger"), 32)),
                                         QApplication.instance())
            self.icone.setToolTip("Monitoring : alerte")
        self.icone.show()
        self.icone.showMessage(titre, texte, QSystemTrayIcon.MessageIcon.Warning, 10000)
        return True

    def calmer(self):
        if self.icone is not None:
            self.icone.hide()


class Alertes(QObject):
    """Tient la liste des alertes à jour à partir de l'état central (même page cachée) ; notifie les graves."""
    changees = Signal()
    REPRISE_S = 600          # une alerte grave qui revient moins de 10 min après sa fin n'est pas renotifiée

    def __init__(self, etat, notifieur=None, parent=None):
        super().__init__(parent)
        self.etat = etat
        self.notifieur = notifieur if notifieur is not None else Notifieur()
        self.liste = []
        self.cpu_depuis = {}
        self._graves_actives = set()
        self._fin_grave = {}          # cle -> heure locale de fin (anti-rebond)
        self._lentes = None           # alertes des données lentes, recalculées quand elles changent
        self.externes = []            # J16 lot A : alertes hors flux (pastille « Charge », page_batterie.SuiviCharge)
        etat.change.connect(self._sur_change)

    def poser_externes(self, liste):
        """J16 lot A : alertes venues d'ailleurs que le flux (charge : page_batterie.alertes_vue) ; une grave est
        notifiée comme les autres."""
        liste = list(liste)
        if liste != self.externes:
            self.externes = liste
            self.recalculer()

    def _suivre_cpu(self, d):
        t = d.get("t")
        pct = (d.get("cpu") or {}).get("pct") if isinstance(d.get("cpu"), dict) else None
        if not _num(t):
            return
        for cle in ("cpu_mineur", "cpu_grave"):
            seuil = SEUILS[cle][0]
            if _num(pct) and pct >= seuil:
                self.cpu_depuis.setdefault(cle, t)
            else:
                self.cpu_depuis.pop(cle, None)

    def _sur_change(self, cles):
        if not (cles & CLES_ALERTES):
            return
        d = self.etat.donnees
        if "*" in cles or "cpu" in cles:
            self._suivre_cpu(d)
        if self._lentes is None or cles & CLES_LENTES:
            self._lentes = alertes_lentes(d)
        self.recalculer()

    def recalculer(self):
        """Liste complète (vives + lentes déjà calculées + externes), notification des graves nouvelles."""
        d = self.etat.donnees
        if self._lentes is None:
            self._lentes = alertes_lentes(d)
        nouvelle = alertes_vives(d, self.cpu_depuis) + self._lentes + self.externes
        nouvelle.sort(key=lambda a: 0 if a.gravite == "grave" else 1)
        self._notifier(nouvelle)
        if nouvelle != self.liste:
            self.liste = nouvelle
            self.changees.emit()

    def _notifier(self, liste):
        graves = {a.cle: a for a in liste if a.gravite == "grave"}
        maintenant = time.monotonic()
        for cle in self._graves_actives - set(graves):
            self._fin_grave[cle] = maintenant
        for cle, a in graves.items():
            if cle in self._graves_actives:
                continue
            fin = self._fin_grave.get(cle)
            if fin is None or maintenant - fin >= self.REPRISE_S:
                self.notifieur.notifier("Monitoring : alerte grave", a.texte)
        if self._graves_actives and not graves:
            self.notifieur.calmer()
        self._graves_actives = set(graves)


# ------------------------------------------------------------------ historique (morceaux qui manquent seulement)
TEXTE_RECU_MAX = 300              # caractères : au-delà, un texte reçu est coupé avant toute mise en page


def _sans_long_texte(x, n):
    """Aucun texte de plus de n caractères ? Un seul json.dumps et un découpage sur « " », en C : rapide même sur une
    réponse de 300 × 300 éléments. Un long morceau qui n'est pas un texte (liste de nombres) donne un faux « non » :
    on borne alors pour rien, sans erreur."""
    try:
        return max(map(len, json.dumps(x, ensure_ascii=False).split('"')), default=0) <= n
    except (TypeError, ValueError):
        return False


def borner(x, n=TEXTE_RECU_MAX):
    """Réponse du relais avec chaque texte coupé à n caractères (« … ») (J6, D3 : des textes de 2 000 caractères
    gelaient un onglet 0,5 s à la mise en page). Les listes et les nombres sont gardés tels quels. Cas courant
    (aucun texte trop long) : un seul passage en C (json), aucune copie."""
    if isinstance(x, (dict, list)) and _sans_long_texte(x, n):
        return x
    return _borner(x, n)


def _borner(x, n):
    if isinstance(x, str):
        return x if len(x) <= n else x[:n - 1] + "…"
    if isinstance(x, dict):
        return {k: _borner(v, n) for k, v in x.items()}
    if isinstance(x, list):
        return [_borner(v, n) for v in x]
    return x


def legende_courbe(etats, couleurs):
    """Légende de la courbe 12 h : « batterie » de la couleur de son trait au dernier point (orange en décharge,
    vert sinon), comme la courbe elle-même."""
    dernier = etats[-1] if etats else None
    return [("processeur", "accent"), ("batterie", couleurs.get(dernier, "ok"))]


def points_valides(ts, vs):
    """Points (t entier, v) d'une réponse /v3/historique, par LA règle commune des points du socle
    (ui.graphique.points_valides : t non fini écarté, v non fini = trou). Une réponse abîmée (listes absentes, nulls)
    ne lève jamais : sans cela l'exception arrêtait la lecture et la courbe restait « en cours de lecture »."""
    ts = ts if isinstance(ts, list) else []
    vs = vs if isinstance(vs, list) else []
    return [(int(t), v) for _i, (t, v) in graphique.points_valides(zip(ts, vs))]


class Histo:
    """Cache d'une série /v3/historique au pas fixe : la 1re demande lit `duree_s`, les suivantes seulement depuis le
    dernier point reçu (inclus : un dernier seau de 5 min peut grossir). points = {t: v}."""

    def __init__(self, acces, serie, duree_s, pas, rappel):
        self.acces, self.serie, self.duree_s, self.pas, self.rappel = acces, serie, duree_s, pas, rappel
        self.points = {}
        self.dernier = None
        self.en_cours = False
        self.erreur = None
        self.nb_lectures = 0

    def changer(self, duree_s, pas):
        if (duree_s, pas) != (self.duree_s, self.pas):
            self.duree_s, self.pas = duree_s, pas
            self.points, self.dernier = {}, None

    def demander(self, maintenant):
        if self.acces is None or self.en_cours:
            return False
        de = maintenant - self.duree_s
        if self.dernier is not None and self.dernier > de:
            de = self.dernier
        self.en_cours = True
        self.nb_lectures += 1
        self.acces.lire(f"/v3/historique?serie={self.serie}&de={int(de)}&pas={self.pas}", self._recu)
        return True

    def _recu(self, code, d, erreur):
        self.en_cours = False
        if code != 200 or not isinstance(d, dict):
            self.erreur = (d.get("erreur") if isinstance(d, dict) else None) or erreur \
                or f"Historique indisponible ({code})"
            self.rappel(self)
            return
        self.erreur = None
        recus = points_valides(d.get("t"), d.get("v"))
        for t, v in recus:
            self.points[t] = v
        if recus:
            self.dernier = max(max(t for t, _v in recus), self.dernier or 0)
        a = d.get("a")
        limite = (a if _num(a) else time.time()) - self.duree_s - self.pas
        for t in [t for t in self.points if t < limite]:
            del self.points[t]
        self.rappel(self)

    def liste(self):
        return sorted(self.points.items())


def etats_batterie(bat, conso):
    """États par point de la courbe batterie, déduits de l'historique (la route ne donne pas batterie_etat) :
    une minute avec des watts de batterie = « en décharge » ; dans une suite de minutes sans watts, « en charge »
    jusqu'au dernier point qui monte, puis « sur secteur » (pleine ou maintenue)."""
    decharge = {t for t, v in conso if _num(v) and v > 0}
    etats = [None] * len(bat)
    i, n = 0, len(bat)
    while i < n:
        if bat[i][0] in decharge:
            etats[i] = "en décharge"
            i += 1
            continue
        j = i
        while j + 1 < n and bat[j + 1][0] not in decharge:
            j += 1
        dernier_monte = None
        for k in range(i + 1, j + 1):
            if _num(bat[k][1]) and _num(bat[k - 1][1]) and bat[k][1] > bat[k - 1][1]:
                dernier_monte = k
        if dernier_monte is None and i > 0 and _num(bat[i][1]) and _num(bat[i - 1][1]) and bat[i][1] > bat[i - 1][1]:
            dernier_monte = i
        for k in range(i, j + 1):
            etats[k] = "en charge" if dernier_monte is not None and k <= dernier_monte else "sur secteur"
        i = j + 1
    return etats


# ------------------------------------------------------------------ navigation commune
def ouvrir(widget, cle, filtre=None):
    """Ouvre l'onglet `cle` de la fenêtre de `widget`, en posant d'abord le filtre si la page sait filtrer."""
    fen = widget.window()
    page = getattr(fen, "pages", {}).get(cle)
    if page is not None and filtre is not None and hasattr(page, "filtrer"):
        page.filtrer(dict(filtre))
    if hasattr(fen, "aller"):
        fen.aller(cle)


class _Clic(QObject):
    """Filtre d'événements : un clic gauche relâché sur le widget appelle `action` (cartes cliquables)."""

    def __init__(self, widget, action):
        super().__init__(widget)
        self.action = action
        widget.installEventFilter(self)
        widget.setCursor(Qt.CursorShape.PointingHandCursor)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.MouseButtonRelease and e.button() == Qt.MouseButton.LeftButton \
                and obj.rect().contains(e.position().toPoint()):
            self.action()
            return True
        return False


# ------------------------------------------------------------------ widgets
def _poser(etiquette, texte):
    if etiquette.text() != texte:
        etiquette.setText(texte)


class _Bord(QObject):
    """Recoupe un texte à chaque redimensionnement de son étiquette (couper_au_bord)."""

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Resize:
            _recouper(obj)
        return False


_BORD = []


def _recouper(label):
    plein = borner(getattr(label, "_texte_plein", ""), 200)
    w = label.contentsRect().width()
    fm = QFontMetricsF(label.font())
    t = plein if w <= 0 or fm.horizontalAdvance(plein) <= w else fm.elidedText(plein, Qt.TextElideMode.ElideRight, w)
    if label._texte_montre != t:
        label._texte_montre = t
        label._poser_qt(t)


def couper_au_bord(label):
    """Un QLabel d'une ligne (légende d'une carte, résumé de latence) devient coupé par « … » à sa largeur, le texte
    entier en infobulle, sans jamais pousser sa carte (à 960 px en vif, un QLabel est sinon rogné sans « … »).
    Son setText est remplacé : tout code qui le remplit (ui.cartes.CarteChiffre.definir compris) passe par ici."""
    if getattr(label, "_texte_plein", None) is not None:
        return label
    if not _BORD:
        _BORD.append(_Bord(QApplication.instance()))
    label._texte_plein = label.text()
    label._texte_montre = None
    label._poser_qt = label.setText
    label.setWordWrap(False)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, label.sizePolicy().verticalPolicy())
    label.setMinimumWidth(0)

    def poser(t):
        t = "" if t is None else str(t)
        if t != label._texte_plein:
            label._texte_plein = t
            label.setToolTip(t)
            # un texte court (« En décharge ») reste entier ; un long garde au moins 120 px puis se coupe par « … »
            label.setMinimumWidth(int(min(QFontMetricsF(label.font()).horizontalAdvance(borner(t, 200)) + 2, 120)))
        _recouper(label)
    label.setText = poser
    label.installEventFilter(_BORD[0])
    theme.coller(label, lambda *_a: _recouper(label))
    _recouper(label)
    return label


class CarteVue:
    """Une carte de la vue (ui.cartes.CarteChiffre + 3 lignes de détail). `montrer()` ne touche un texte que s'il
    change (pas de dessin ni de mise en page pour rien) ; `griser()` passe le grand chiffre en gris (hors ligne)."""

    def __init__(self, titre, parent, lignes=LIGNES_DETAIL):
        self.widget = cartes.CarteChiffre(titre, parent=parent)
        couper_au_bord(self.widget.detail)       # une légende trop longue : coupée par « … », jamais rognée
        self.lignes = [cartes.TexteLeger("", "doux", "detail_px", 500) for _ in range(lignes)]
        for w in self.lignes:                   # changent toutes les 0,7 s : pas de remise en page de la carte
            self.widget.corps.addWidget(w)
        self.widget.corps.addStretch(1)
        self.affiche = None
        self.gris = False

    def _ton(self):
        return "eteint" if self.gris else None

    def montrer(self, valeur, unite, legende, details):
        if self.affiche != (valeur, unite, legende):
            self.affiche = (valeur, unite, legende)
            self.widget.definir(valeur, unite, legende, self._ton())
        for e, t in zip(self.lignes, list(details) + [""] * len(self.lignes)):
            _poser(e, t)

    def griser(self, oui):
        if oui != self.gris:
            self.gris = oui
            if self.affiche is not None:
                self.widget.definir(*self.affiche, self._ton())

    def texte(self):
        """« 23,4 % » : ce que montre le grand chiffre (tests)."""
        return f"{self.affiche[0]} {self.affiche[1]}".strip() if self.affiche else ""

    def details(self):
        return [e.text() for e in self.lignes]


class BulleResume(QWidget):
    """Bulle du résumé « Tout va bien » (règle 6) : fille de la FENÊTRE (elle déborde du bandeau sur les cartes),
    transparente à la souris, dessinée à la main. definir(details) puis placer(x, y) (coordonnées de la fenêtre)."""
    OMBRE = 14
    PAD = 14
    LH = 20
    MAX_COLONNES = 3

    @staticmethod
    def fond():
        """Fond de CETTE bulle : la couleur des bulles du thème, rendue opaque (suggestion b : elle passe sur les
        cartes, un fond à 96 % laissait deviner leur texte dessous). Les autres bulles ne changent pas."""
        q = QColor(theme.c("bulle_fond"))
        q.setAlpha(255)
        return q

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.details = self.details_recus = {"sites": [], "actifs": [], "inactifs": []}
        self.colonnes = 1
        self.hide()

    def _polices(self):
        px = theme.m("bulle_px")
        self.f_titre = theme.police("texte", px - 1, 650 if not theme.est_vif() else 500)
        self.f_nom = theme.police("texte", px, 600 if not theme.est_vif() else 500)
        self.f = theme.police("texte", px - .5, 500)
        self.f_duree = theme.police("mono" if theme.est_vif() else "texte", px - .5, 500)

    def definir(self, details, largeur_max, hauteur_max=10000):
        """Mesure la bulle : services en 1 à 3 colonnes, autant que la largeur permet (noms coupés à 170 px) ;
        si la hauteur ne suffit pas, les derniers sont remplacés par « … et N autres » (jamais hors de la fenêtre)."""
        self.details = self.details_recus = details
        self.caches = 0
        self._polices()
        fmn, fm, fmd = QFontMetricsF(self.f_nom), QFontMetricsF(self.f), QFontMetricsF(self.f_duree)
        sites = details["sites"]
        w_sites = max([16 + fmn.horizontalAdvance(n) + 14 + fm.horizontalAdvance(e + (" · " + dp if dp else ""))
                       for n, _o, e, dp in sites] + [0])
        actifs = details["actifs"]
        self.w_nom = min(170.0, max([fm.horizontalAdvance(n) for n, _dp in actifs] + [60.0]))
        self.w_duree = max([fmd.horizontalAdvance(dp) for _n, dp in actifs] + [40.0])
        w_col = self.w_nom + 12 + self.w_duree
        dispo = max(200.0, largeur_max - 2 * self.PAD - 2 * self.OMBRE)
        self.colonnes = 1
        for k in range(self.MAX_COLONNES, 0, -1):
            if k * w_col + (k - 1) * 22 <= dispo or k == 1:
                self.colonnes = k
                break
        self.w_col = min(w_col, dispo) if self.colonnes == 1 else w_col
        w = max(w_sites, self.colonnes * self.w_col + (self.colonnes - 1) * 22, 240.0)
        w = min(w, dispo)
        fixe = self.PAD + self.LH + self.LH * max(1, len(sites)) + 10 + self.LH + self.PAD - 4 + 2 * self.OMBRE
        if details["inactifs"]:
            fixe += 6 + self.LH
        max_lignes = max(1, int((hauteur_max - fixe) // self.LH) - 1)
        self.lignes_services = math.ceil(len(actifs) / self.colonnes) if actifs else 0
        if self.lignes_services > max_lignes:
            garde = max_lignes * self.colonnes - 1
            self.caches = len(actifs) - garde
            self.details = dict(details, actifs=actifs[:garde] + [(f"… et {self.caches} autres", "")])
            self.lignes_services = max_lignes
        h = fixe - 2 * self.OMBRE + self.LH * max(1, self.lignes_services)
        self.boite = QRectF(0, 0, math.ceil(w + 2 * self.PAD), math.ceil(h))
        o = self.OMBRE
        self.resize(int(self.boite.width() + 2 * o), int(self.boite.height() + 2 * o))
        self.update()

    def placer(self, x, y):
        o = self.OMBRE
        par = self.parentWidget()
        if par is not None:
            x = max(4, min(x, par.width() - self.boite.width() - 4))
            y = max(4, min(y, par.height() - self.boite.height() - 4))
        self.move(int(x - o), int(y - o))
        self.raise_()
        self.show()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        o = self.OMBRE
        r = QRectF(o + .5, o + .5, self.boite.width() - 1, self.boite.height() - 1)
        vif = theme.est_vif()
        ray = 0 if vif else 12
        if not vif:
            p.setPen(Qt.PenStyle.NoPen)
            for k in range(6, 0, -1):
                q = theme.alpha(theme.c("fort"), .14 / 6 * 1.3)
                p.setBrush(q)
                sp = k * 1.6
                p.drawRoundedRect(r.adjusted(-sp + 2, -sp + 6, sp - 2, sp + 4), ray + sp, ray + sp)
        p.setBrush(self.fond())
        p.setPen(QPen(theme.c("bulle_bord"), 1))
        p.drawRoundedRect(r, ray, ray)
        al = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        ad = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        x0 = r.left() + self.PAD
        lw = r.width() - 2 * self.PAD
        y = r.top() + self.PAD - 4
        fm, fmn = QFontMetricsF(self.f), QFontMetricsF(self.f_nom)
        d = self.details

        def titre(texte, y):
            p.setFont(self.f_titre)
            p.setPen(theme.c("titre_carte" if vif else "doux"))
            p.drawText(QRectF(x0, y, lw, self.LH), al, texte.upper() if vif else texte)

        n_ok = sum(1 for _n, oui, _e, _d in d["sites"] if oui)
        titre(f"Sites · {n_ok} en ligne sur {len(d['sites'])}" if d["sites"] else "Sites", y)
        y += self.LH
        if not d["sites"]:
            p.setFont(self.f)
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(x0, y, lw, self.LH), al, "aucun site dans l'état reçu")
            y += self.LH
        for nom, oui, etat, dp in d["sites"]:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.c("ok" if oui else ("eteint" if etat == "éteint" else "danger")))
            p.drawEllipse(QPointF(x0 + 4, y + self.LH / 2), 3.5, 3.5)
            p.setFont(self.f_nom)
            p.setPen(theme.c("texte"))
            wn = fmn.horizontalAdvance(nom)
            p.drawText(QRectF(x0 + 16, y, lw - 16, self.LH), al, nom)
            p.setFont(self.f)
            p.setPen(theme.c("ok_txt" if oui else "doux"))
            suite = etat + (" · " + dp if dp else "")
            reste = lw - 16 - wn - 14
            p.drawText(QRectF(x0 + 16 + wn + 14, y, reste, self.LH), al,
                       fm.elidedText(suite, Qt.TextElideMode.ElideRight, reste))
            y += self.LH
        y += 10
        p.setPen(QPen(theme.c("bord"), 1))
        p.drawLine(QPointF(x0, y - 5), QPointF(x0 + lw, y - 5))
        titre(f"Services actifs · {len(self.details_recus['actifs'])} · depuis", y)
        y += self.LH
        if not d["actifs"]:
            p.setFont(self.f)
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(x0, y, lw, self.LH), al, "aucun service actif dans l'état reçu")
        for i, (nom, dp) in enumerate(d["actifs"]):
            col, lig = divmod(i, self.lignes_services)
            cx = x0 + col * (self.w_col + 22)
            cy = y + lig * self.LH
            p.setFont(self.f)
            p.setPen(theme.c("texte"))
            p.drawText(QRectF(cx, cy, self.w_nom, self.LH), al,
                       fm.elidedText(nom, Qt.TextElideMode.ElideRight, self.w_nom))
            if not dp:                                   # « … et N autres »
                continue
            p.setFont(self.f_duree)
            p.setPen(theme.c("doux" if dp != "depuis ?" else "discret"))
            p.drawText(QRectF(cx + self.w_nom + 12, cy, self.w_duree, self.LH), ad,
                       dp.replace("depuis ", "") if dp != "depuis ?" else "?")
        y += self.LH * max(1, self.lignes_services)
        if d["inactifs"]:
            y += 6
            p.setFont(self.f)
            p.setPen(theme.c("att_txt"))
            t = "Pas actifs : " + ", ".join(f"{n} ({e})" for n, e in d["inactifs"])
            p.drawText(QRectF(x0, y, lw, self.LH), al, fm.elidedText(t, Qt.TextElideMode.ElideRight, lw))
        p.end()


class BandeauAlertes(QWidget):
    """Bandeau d'une ligne, hauteur fixe : « Tout va bien » (+ résumé) ou une pastille par alerte (graves d'abord,
    rouge ; mineures, orange), cliquables ; « +N » si elles ne tiennent pas. Dessiné à la main (un seul widget)."""
    HAUT = 40

    def __init__(self, parent=None):
        super().__init__(parent)
        self.liste = []
        self.resume = ""
        self.details = None          # contenu de la bulle du résumé (details_resume), règle 6
        self.zones = []              # [(QRectF, Alerte)]
        self.zone_resume = QRectF()  # « Tout va bien · résumé » : survol -> bulle
        self.bulle = None
        self.setFixedHeight(self.HAUT)
        self.setMouseTracking(True)
        theme.coller(self, lambda *_a: self._theme())

    def _theme(self):
        self.update()
        if self.bulle_visible():
            self.montrer_bulle()

    def definir(self, liste, resume="", details=None):
        if (list(liste), resume) != (self.liste, self.resume):
            self.liste, self.resume = list(liste), resume
            self.update()
            if self.liste:
                self.cacher_bulle()
        if details != self.details:
            self.details = details
            if self.bulle_visible():
                self.montrer_bulle()

    # ---- bulle du résumé (règle 6)
    def bulle_visible(self):
        return self.bulle is not None and self.bulle.isVisible()

    def montrer_bulle(self):
        fen = self.window()
        if self.liste or not self.details or fen is None or fen is self:
            self.cacher_bulle()
            return
        if self.bulle is None or self.bulle.parentWidget() is not fen:
            self.bulle = BulleResume(fen)
        coin = self.mapTo(fen, QPoint(int(self.zone_resume.left()) - 8, self.height() + 4))
        self.bulle.definir(self.details, fen.width() - 16, fen.height() - coin.y() - 8)
        self.bulle.placer(coin.x(), coin.y())

    def cacher_bulle(self):
        if self.bulle is not None:
            self.bulle.hide()

    def leaveEvent(self, e):
        self.cacher_bulle()
        super().leaveEvent(e)

    def hideEvent(self, e):
        self.cacher_bulle()
        super().hideEvent(e)

    def textes(self):
        return [a.texte for a in self.liste]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vif = theme.est_vif()
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        ray = 0 if vif else 14
        graves = any(a.gravite == "grave" for a in self.liste)
        ton = "danger" if graves else "attention" if self.liste else "ok"
        p.setPen(QPen(theme.c("carte_bord"), 1))
        p.setBrush(theme.c("carte_fond"))
        p.drawRoundedRect(r, ray, ray)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c(ton))
        p.drawRoundedRect(QRectF(r.left() + 7, r.top() + 9, 4, r.height() - 18), 0 if vif else 2, 0 if vif else 2)
        f = theme.police("texte", theme.m("texte_px"), 600)
        fd = theme.police("texte", theme.m("detail_px"), 500)
        x = r.left() + 22
        self.zones = []
        if not self.liste:
            x_debut = x
            p.setFont(f)
            p.setPen(theme.c("ok_txt"))
            t = "Tout va bien"
            p.drawText(QRectF(x, 0, 400, self.height()), Qt.AlignmentFlag.AlignVCenter, t)
            x += QFontMetricsF(f).horizontalAdvance(t) + 14
            fin = x
            if self.resume:
                p.setFont(fd)
                p.setPen(theme.c("doux"))
                dispo = r.right() - x - 12
                texte = QFontMetricsF(fd).elidedText(self.resume, Qt.TextElideMode.ElideRight, dispo)
                p.drawText(QRectF(x, 0, dispo, self.height()), Qt.AlignmentFlag.AlignVCenter, texte)
                fin = x + QFontMetricsF(fd).horizontalAdvance(texte)
            self.zone_resume = QRectF(x_debut - 8, 0, fin - x_debut + 16, self.height())
            p.end()
            return
        self.zone_resume = QRectF()
        fm = QFontMetricsF(fd)
        droite = r.right() - 10
        place_plus = fm.horizontalAdvance("+99") + 24
        for i, a in enumerate(self.liste):
            texte = borner(a.texte, 160)
            w = fm.horizontalAdvance(texte) + (28 if not vif else 22)
            reste = len(self.liste) - i - 1
            dispo = droite - (place_plus if reste else 0) - x
            if w > dispo and not self.zones and dispo >= 120:   # J16 lot A : la 1re ne tient pas : coupée « … »
                texte = fm.elidedText(texte, Qt.TextElideMode.ElideRight, dispo - (28 if not vif else 22))
                w = dispo
            if x + w > droite - (place_plus if reste else 0):
                p.setFont(fd)
                p.setPen(theme.c("doux"))
                p.drawText(QRectF(x, 0, droite - x, self.height()), Qt.AlignmentFlag.AlignVCenter,
                           f"+{len(self.liste) - i}")
                break
            zone = QRectF(x, (self.height() - 26) / 2, w, 26)
            base, txt = ("danger", "danger_txt") if a.gravite == "grave" else ("attention", "att_txt")
            if vif:
                p.setPen(QPen(theme.c(base), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(zone.adjusted(.5, .5, -.5, -.5))
            else:
                p.setPen(QPen(theme.alpha(theme.c(base), .5), 1))
                p.setBrush(theme.alpha(theme.c(base), .14))
                p.drawRoundedRect(zone, 13, 13)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.c(base))
            p.drawEllipse(QPointF(zone.left() + 12, zone.center().y()), 3.5, 3.5)
            p.setFont(fd)
            p.setPen(theme.c(txt))
            p.drawText(zone.adjusted(20, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, texte)
            self.zones.append((zone, a))
            x += w + 8
        p.end()

    def alerte_a(self, pos):
        for zone, a in self.zones:
            if zone.contains(QPointF(pos)):
                return a
        return None

    def mouseMoveEvent(self, e):
        a = self.alerte_a(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if a else Qt.CursorShape.ArrowCursor)
        bulle = a.texte if a else ""                      # J16 lot A : texte complet (pastille coupée « … »)
        if self.toolTip() != bulle:
            self.setToolTip(bulle)
        dessus = not self.liste and self.zone_resume.contains(QPointF(e.position()))
        if dessus and not self.bulle_visible():
            self.montrer_bulle()
        elif not dessus and self.bulle_visible():
            self.cacher_bulle()

    def mouseReleaseEvent(self, e):
        a = self.alerte_a(e.position())
        if a is not None and e.button() == Qt.MouseButton.LeftButton:
            ouvrir(self, a.onglet, a.filtre)


def nom_groupe(groupe):
    """Étiquette courte d'un processus : « Claude », « site », « service »… (groupe du relevé)."""
    return {"claude": "Claude", "site": "site", "service": "service", "systeme": "système"}.get(groupe, "")


def textes_proc(p):
    """(CPU, RAM) tels qu'affichés dans le top 5 : % entier (la Vue montre qui consomme ; le dixième est dans
    l'onglet Processus), RAM en Mo / Go. Une ligne n'est repeinte que si ces textes ou le processus changent."""
    cpu, ram = p.get("cpu"), p.get("ram_mo")
    return (f"{nombre(cpu, 0)} %" if _num(cpu) else "—",
            (f"{nombre(ram / 1024, 1)} Go" if ram >= 1024 else f"{nombre(ram)} Mo") if _num(ram) else "—")


def _identite(p):
    return None if p is None else (p.get("pid"), p.get("debut"), p.get("nom"), p.get("groupe"), p.get("user"),
                                   p.get("unite"), bool(p.get("termine")))


ECART_COLONNES = 10              # px entre deux colonnes du top 5


class ListeGourmands(QWidget):
    """Les 5 processus les plus gourmands (processus.top, 2 s), une ligne de hauteur fixe chacun : nom + groupe,
    « PID · utilisateur · depuis … », CPU % (machine), RAM, bouton « Arrêter ».

    Ordre : la règle commune (ui.listes.OrdreStable) ; gelée souris dessus ou confirmation en cours.
    Arrêt en 2 clics à DEUX ENDROITS : au 1er clic, le bouton sous le curseur devient « Annuler » et la fiche du
    processus est lue (/v3/processus/<pid>) ; si le relais dit qu'il est arrêtable, « Confirmer » apparaît À GAUCHE
    du bouton ; sinon la raison du refus remplace la confirmation. Un double-clic tombe donc sur « Annuler »."""

    TEXTES_BOUTON = ("Arrêter", "Annuler", "Arrêt…")

    def __init__(self, acces=None, parent=None):
        super().__init__(parent)
        self.acces = acces
        self.ordre = OrdreStable()
        self.connus = {}              # (pid, début) -> dernier dict reçu (lignes de l'ordre seulement)
        self.lignes = []              # [dict processus | None] affichées, dans l'ordre affiché
        self.vues = []                # [(identité, textes) | None] : ce qui est dessiné (repeint si ça change)
        self.gele = False
        self.maintenant = None        # heure du relevé (« depuis »)
        self.cible = None             # {"i", "p", "etape": verif | confirmer | refus, "raison"} (ligne visée)
        self.resultats = {}           # pid -> (texte, ton, fin monotonic)
        self.en_cours = set()         # pids dont l'arrêt est parti
        self._noms = {}               # images des cellules « nom + détail » (clé : ce qui se voit)
        self.boutons = []
        for i in range(NB_GOURMANDS):
            b = cartes.Bouton("Arrêter")
            b.setParent(self)
            b.clicked.connect(lambda _=False, k=i: self._clic_arreter(k))
            b.hide()
            self.boutons.append(b)
        self.b_confirmer = cartes.Bouton("Confirmer", "danger")
        self.b_confirmer.setParent(self)
        self.b_confirmer.clicked.connect(self._confirmer)
        self.b_confirmer.hide()
        self._delai = QTimer(self)
        self._delai.setSingleShot(True)
        self._delai.timeout.connect(self._annuler)
        self._efface = QTimer(self)
        self._efface.setSingleShot(True)
        self._efface.timeout.connect(self._effacer_resultats)
        self.setMouseTracking(True)
        theme.coller(self, self._theme)
        self._theme()

    # ---- mesures
    def _theme(self, *_a):
        self.h = theme.m("ligne_h")
        self.setMinimumHeight(self.h * NB_GOURMANDS + 22)
        # polices et mesures : une fois par thème (le dessin a lieu toutes les 2 s)
        self.fe = theme.police("texte", 12.5, 500)
        self.fn = theme.police("texte", theme.m("texte_px"), 600)
        self.fd = theme.police("texte", 12, 500)
        self.fv = theme.police("mono", 13.5, 600)
        self.ft = theme.police("texte", 11, 600)
        self.fm_n, self.fm_d, self.fm_t = QFontMetricsF(self.fn), QFontMetricsF(self.fd), QFontMetricsF(self.ft)
        # J6 (vif, 960) : la colonne a la largeur de ses VALEURS (« 100 % ») ; son titre « Processeur », plus long,
        # déborde à gauche dans l'en-tête (où « Processus » est court) : les noms gagnent la différence
        self.l_cpu = int(QFontMetricsF(self.fv).horizontalAdvance("100 %")) + 4
        fv = QFontMetricsF(self.fv)          # largeur des VALEURS (« 999 Mo », « 9,9 Go ») : la place va aux noms
        self.l_ram = int(max(fv.horizontalAdvance("999 Mo"), fv.horizontalAdvance("9,9 Go"))) + 4
        vif = theme.est_vif()
        for b in self.boutons + [self.b_confirmer]:
            fm = QFontMetrics(b.font())
            textes = (self.b_confirmer.texte,) if b is self.b_confirmer else self.TEXTES_BOUTON
            b.setFixedWidth(max(84, max(fm.horizontalAdvance(f"[ {t} ]" if vif else t) for t in textes) + 30))
        self._placer()
        self.update()

    def haut_entete(self):
        return 22

    def _placer(self):
        for i, b in enumerate(self.boutons):
            y = self.haut_entete() + i * self.h + (self.h - b.sizeHint().height()) / 2
            b.move(int(self.width() - b.width()), int(y))
        if self.cible is not None:
            b = self.boutons[self.cible["i"]]
            self.b_confirmer.move(int(b.x() - 10 - self.b_confirmer.width()), b.y())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._placer()

    # ---- données
    def _depuis(self, p):
        """« depuis 1 h 02 » ; à la minute près (« moins d'une minute ») : la ligne n'est pas repeinte à chaque relevé."""
        d = p.get("duree_s")
        if not _num(d) and _num(p.get("debut")) and _num(self.maintenant):
            d = self.maintenant - p["debut"]
        if not _num(d):
            return None
        return "moins d'une minute" if d < 60 else duree_txt(d)

    def definir(self, top, maintenant=None):
        """top : processus.top (liste de dicts). Gelée : mêmes processus aux mêmes places, chiffres à jour."""
        if maintenant is not None:
            self.maintenant = maintenant
        top = [p for p in (top or []) if isinstance(p, dict) and p.get("pid") is not None]
        vivants = {(p["pid"], p.get("debut")): p for p in top}
        self.connus.update(vivants)
        self.ordre.reclasser({k: p.get("cpu") or 0 for k, p in vivants.items()}, True,
                             gele=self.gele or self.cible is not None)
        self.connus = {k: v for k, v in self.connus.items() if k in set(self.ordre.cles)}
        nouvelles = [dict(self.connus[k], cpu=None, termine=True) if k in self.ordre.termines else self.connus[k]
                     for k in self.ordre.cles[:NB_GOURMANDS]]
        nouvelles += [None] * (NB_GOURMANDS - len(nouvelles))
        vues = [None if p is None else (_identite(p), textes_proc(p), self._depuis(p)) for p in nouvelles]
        if vues != self.vues:
            avant, self.vues, self.lignes = self.vues, vues, nouvelles
            if [v and v[0] for v in avant] != [v and v[0] for v in vues]:
                self._boutons()                      # boutons : seulement si les processus affichés changent
            he = self.haut_entete()
            col = self._colonnes()
            xc = col["cpu"][0]
            for i in range(NB_GOURMANDS):            # seules les lignes (ou cellules) qui changent sont repeintes
                a, n = (avant[i] if i < len(avant) else None), vues[i]
                if a == n:
                    continue
                if a is not None and n is not None and a[0] == n[0] and a[2] == n[2]:
                    self.update(int(xc) - 2, he + i * self.h, int(col["ram"][0] + self.l_ram - xc) + 4,
                                self.h)              # même processus : seuls les chiffres
                else:                                # pas la colonne des boutons : ils se repeignent seuls
                    self.update(0, he + i * self.h, int(col["ram"][0] + self.l_ram) + 4, self.h)

    def _boutons(self):
        for i, b in enumerate(self.boutons):
            p = self.lignes[i] if i < len(self.lignes) else None
            if p is None or p.get("termine"):
                b.hide()
                continue
            root = p.get("user") == "root"
            visee = self.cible is not None and self.cible["i"] == i
            parti = p["pid"] in self.en_cours
            texte = "Arrêt…" if parti else "Annuler" if visee else "Arrêter"
            genre = "" if visee or parti else "danger"
            if (b.property("genre") or "") != genre or b.texte != texte:
                w = b.width()
                b.setProperty("genre", genre)
                b.definir_texte(texte)               # repolit le style (danger / neutre)
                b.setFixedWidth(w)                   # même largeur, même place
            b.setEnabled(not root and not parti and self.acces is not None)
            b.setToolTip("Processus root : arrêt par le programme root (à installer par Louis, sudo)" if root
                         else "" if self.acces is not None else "Pas de connexion au relais")
            b.show()
        montrer = self.cible is not None and self.cible["etape"] == "confirmer"
        if montrer:
            self._placer()
        if montrer != self.b_confirmer.isVisible():
            self.b_confirmer.setVisible(montrer)

    def enterEvent(self, e):
        self.gele = True
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.gele = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(e)

    # ---- arrêt en 2 clics, à deux endroits
    def _clic_arreter(self, i):
        p = self.lignes[i] if i < len(self.lignes) else None
        if p is None or p.get("termine") or self.acces is None:
            return
        if self.cible is not None and self.cible["i"] == i:
            self._annuler()                          # « Annuler » (le 2e clic d'un double-clic tombe ici)
            return
        self.cible = {"i": i, "p": dict(p), "etape": "verif", "raison": None}
        self._delai.start(CONFIRMATION_S * 1000)
        cible = self.cible
        self.acces.lire(f"/v3/processus/{int(p['pid'])}", lambda code, d, err, c=cible: self._verifie(c, code, d, err))
        self._boutons()
        self._repeindre_ligne(i)

    def _verifie(self, cible, code, d, erreur):
        """Fiche du processus visé : « Confirmer » seulement si le relais le dit arrêtable (et le PID est le même)."""
        if cible is not self.cible:
            return
        code, d = en_dict(code, d, erreur)
        p = cible["p"]
        meme = code == 200 and (not _num(d.get("debut")) or not _num(p.get("debut"))
                                or abs(d["debut"] - p["debut"]) <= 1)
        if code == 200 and meme and d.get("arretable"):
            cible["etape"] = "confirmer"
        else:
            cible["etape"] = "refus"
            cible["raison"] = (d.get("raison_refus") if code == 200 and meme else None) or d.get("erreur") or \
                ("ce PID appartient maintenant à un autre programme" if code == 200 else f"refusé ({code})")
        self._boutons()
        self._repeindre_ligne(cible["i"])

    def _confirmer(self):
        c = self.cible
        if c is None or c["etape"] != "confirmer":
            return
        self._delai.stop()
        cible = c["p"]
        self.cible = None
        self.en_cours.add(cible["pid"])
        self._boutons()
        self._repeindre_ligne(c["i"])
        self.acces.envoyer(f"/v3/processus/{int(cible['pid'])}/arreter",
                           {"nom": cible.get("nom"), "debut": cible.get("debut")},
                           lambda code, d, err, c=cible: self._arret_fini(c, code, d, err))

    def annuler_confirmation(self):
        """Échap (protocole du socle, ui/cadre.py) : annule un « Arrêter » en attente de confirmation. True si quelque
        chose a été annulé."""
        if self.cible is None:
            return False
        self._annuler()
        return True

    def _annuler(self):
        i = self.cible["i"] if self.cible is not None else None
        self._delai.stop()
        self.cible = None
        self._boutons()
        if i is not None:
            self._repeindre_ligne(i)

    def _repeindre_ligne(self, i):
        self.update(0, self.haut_entete() + i * self.h, self.width(), self.h)

    def _arret_fini(self, cible, code, d, erreur):
        self.en_cours.discard(cible["pid"])
        d = d if isinstance(d, dict) else {}
        if code == 200 and d.get("ok"):
            texte, ton = f"{cible.get('nom')} : {d.get('message') or 'arrêté'}", "ok_txt"
        else:
            texte, ton = d.get("erreur") or erreur or f"Arrêt impossible ({code})", "danger_txt"
        self.resultats[cible["pid"]] = (texte, ton, time.monotonic() + RESULTAT_MS / 1000)
        self._efface.start(RESULTAT_MS)
        self._boutons()
        self.update()

    def _effacer_resultats(self):
        m = time.monotonic()
        self.resultats = {k: v for k, v in self.resultats.items() if v[2] > m}
        if self.resultats:
            self._efface.start(500)
        self.update()

    def dernier_resultat(self):
        """Texte du dernier résultat d'arrêt (tests)."""
        return max(self.resultats.values(), key=lambda v: v[2])[0] if self.resultats else ""

    def detail(self, i):
        """(texte, jeton) de la 2e ligne de la ligne i : résultat d'un arrêt, confirmation / refus, ou identité."""
        proc = self.lignes[i]
        nom = str(proc.get("nom") or "?")
        res = self.resultats.get(proc["pid"])
        if res is not None and res[2] > time.monotonic():
            return res[0], res[1]
        c = self.cible
        if c is not None and c["i"] == i:
            if c["etape"] == "verif":
                return f"Vérification de {nom} (PID {proc['pid']})…", "doux"
            if c["etape"] == "confirmer":
                return f"Arrêter {nom} (PID {proc['pid']}) ? « Confirmer » pour l'arrêter.", "danger_txt"
            return f"Arrêt impossible : {c['raison']}", "att_txt"
        if proc.get("termine"):
            return f"PID {proc['pid']} · terminé", "doux"
        det = f"PID {proc['pid']} · {proc.get('user') or '?'}"
        depuis = self._depuis(proc)
        if depuis:
            det += f" · depuis {depuis}"
        if proc.get("unite"):
            det += f" · {proc['unite']}"
        return det, "doux"

    # ---- dessin
    def _colonnes(self):
        bw = self.boutons[0].width()
        droite = self.width() - bw - 14
        wc, wr = self.l_cpu, self.l_ram
        e = ECART_COLONNES
        return {"ram": (droite - wr, wr), "cpu": (droite - wr - e - wc, wc), "nom": (0, droite - wr - e - wc - e)}

    def _bases(self, y):
        """Lignes de base du nom et du détail, placées selon la hauteur des polices : les jambages du nom (« p »,
        « y ») restent au-dessus des capitales du détail (« PID »), quel que soit le thème."""
        fmn, fmd = self.fm_n, self.fm_d
        ecart = 2.0
        haut = fmn.ascent() + fmn.descent() + ecart + fmd.ascent() + fmd.descent()
        base_n = y + (self.h - haut) / 2 + fmn.ascent()
        return base_n, base_n + fmn.descent() + ecart + fmd.ascent()

    def _peindre_nom(self, p, proc, i, y, col):
        """Nom + étiquette + détail d'une ligne, rendus une fois dans un pixmap gardé (clé : ce qui se voit) : un
        reclassement du top 5 ne fait que recopier des images déjà faites."""
        x, w = col["nom"]
        det, ton = self.detail(i)
        k = self.devicePixelRatioF()
        cle = (_identite(proc), det, ton, theme.nom(), int(w), self.h, round(k, 2))
        pm = self._noms.get(cle)
        if pm is None:
            if len(self._noms) > 3 * NB_GOURMANDS:
                self._noms.clear()
            pm = QPixmap(max(1, int(math.ceil(w * k))), max(1, int(math.ceil(self.h * k))))
            pm.setDevicePixelRatio(k)
            pm.fill(Qt.GlobalColor.transparent)
            pc = QPainter(pm)
            pc.setRenderHint(QPainter.RenderHint.Antialiasing)
            pc.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._dessiner_nom(pc, proc, w, det, ton)
            pc.end()
            self._noms[cle] = pm
        p.drawPixmap(QPointF(x, y), pm)

    def nom_affiche(self, proc, w):
        """(nom tel qu'affiché, étiquette, largeur de l'étiquette) dans une colonne de w px : l'étiquette garde sa
        largeur entière (J6, vif à 960), c'est le nom qui se coupe par « … » avant elle."""
        nom = borner(str(proc.get("nom") or "?"), 120)
        etiquette = nom_groupe(proc.get("groupe"))
        wt = self.fm_t.horizontalAdvance(etiquette) + 12 if etiquette else 0
        nom_aff = self.fm_n.elidedText(nom, Qt.TextElideMode.ElideRight, max(20.0, w - (wt + 8 if etiquette else 0)))
        return nom_aff, etiquette, wt

    def _dessiner_nom(self, p, proc, w, det, ton):
        x, y = 0, 0
        base_n, base_d = self._bases(y)
        p.setFont(self.fn)
        p.setPen(theme.c("eteint_txt" if proc.get("termine") else "texte"))
        fmn = self.fm_n
        nom_aff, etiquette, wt = self.nom_affiche(proc, w)
        p.drawText(QPointF(x, base_n), nom_aff)
        if etiquette:
            xt = x + fmn.horizontalAdvance(nom_aff) + 8
            zt = QRectF(xt, base_n - fmn.capHeight() / 2 - 8.5, wt, 17)
            jeton = "accent2" if proc.get("groupe") == "claude" else "accent"
            if theme.est_vif():
                p.setPen(QPen(theme.c(jeton), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(zt.adjusted(.5, .5, -.5, -.5))
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.alpha(theme.c(jeton), .16))
                p.drawRoundedRect(zt, 8.5, 8.5)
            p.setFont(self.ft)
            p.setPen(theme.c(jeton) if theme.est_vif() else theme.c("texte"))
            p.drawText(zt, Qt.AlignmentFlag.AlignCenter, etiquette)
        p.setFont(self.fd)
        p.setPen(theme.c(ton))
        p.drawText(QPointF(x, base_d), self.fm_d.elidedText(borner(det, 200), Qt.TextElideMode.ElideRight, w))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = self._colonnes()
        he = self.haut_entete()
        zone = e.rect()
        if zone.top() < he:
            p.setFont(self.fe)
            p.setPen(theme.c("discret" if theme.est_vif() else "doux"))
            for cle, titre, al in (("nom", "Processus", Qt.AlignmentFlag.AlignLeft),
                                   ("cpu", "Processeur", Qt.AlignmentFlag.AlignRight),
                                   ("ram", "Mémoire", Qt.AlignmentFlag.AlignRight)):
                x, w = col[cle]
                tw = QFontMetricsF(self.fe).horizontalAdvance(titre) + 2
                if al == Qt.AlignmentFlag.AlignRight and tw > w:      # « Processeur » plus large que ses valeurs :
                    x, w = x + w - tw, tw                             # le titre déborde à gauche, entier
                p.drawText(QRectF(x, 0, w, he), al | Qt.AlignmentFlag.AlignVCenter, titre)
        sep = self._separateur()
        confirme = self.cible["i"] if self.cible is not None and self.cible["etape"] == "confirmer" else None
        region = e.region()                           # rectangles touchés (pas leur englobant) : seules les cellules
        x_cpu = int(col["cpu"][0])                    # qui ont changé sont redessinées
        for i in range(NB_GOURMANDS):
            y = he + i * self.h
            if not region.intersects(QRect(0, y, self.width(), self.h)):
                continue
            proc = self.lignes[i] if i < len(self.lignes) else None
            p.drawPixmap(0, y, sep)
            if proc is not None and region.intersects(QRect(0, y, x_cpu - 4, self.h)):
                self._peindre_nom(p, proc, i, y, col)
            if proc is None or i == confirme or not region.intersects(QRect(x_cpu - 2, y, self.width(), self.h)):
                continue                              # « Confirmer » couvre les chiffres de la ligne visée
            p.setFont(self.fv)
            p.setPen(theme.c("texte"))
            cx, cw = col["cpu"]
            cpu_txt, ram_txt = textes_proc(proc)
            p.drawText(QRectF(cx, y, cw, self.h), theme.AL_D, cpu_txt)
            rx, rw = col["ram"]
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(rx, y, rw, self.h), theme.AL_D, ram_txt)
        p.end()

    def _separateur(self):
        """Filet entre deux lignes (pointillé en néo-terminal), tracé une fois par largeur et par thème."""
        k = self.devicePixelRatioF()
        cle = (self.width(), theme.nom(), round(k, 2))
        if getattr(self, "_sep", None) is None or self._sep[0] != cle:
            pm = QPixmap(max(1, int(math.ceil(self.width() * k))), max(1, int(math.ceil(k))))
            pm.setDevicePixelRatio(k)
            pm.fill(Qt.GlobalColor.transparent)
            stylo = QPen(theme.c("bord"), 1)
            if theme.est_vif():
                stylo.setStyle(Qt.PenStyle.CustomDashLine)
                stylo.setDashPattern([3, 3])
            pc = QPainter(pm)
            pc.setPen(stylo)
            pc.drawLine(QPointF(0, .5), QPointF(self.width(), .5))
            pc.end()
            self._sep = (cle, pm)
        return self._sep[1]

    def ligne_a(self, pos):
        i = int((pos.y() - self.haut_entete()) // self.h)
        if 0 <= i < len(self.lignes) and self.lignes[i] is not None and pos.x() < self._colonnes()["ram"][0] + 64:
            return i
        return None

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.ligne_a(e.position()) is not None
                       else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, e):
        i = self.ligne_a(e.position())
        if i is not None and e.button() == Qt.MouseButton.LeftButton:
            proc = self.lignes[i]
            ouvrir(self, "processus", {"pid": proc["pid"], "nom": proc.get("nom"), "debut": proc.get("debut")})


class VueEnsemble(QWidget):
    def __init__(self, etat, acces=None, parent=None, notifieur=None):
        super().__init__(parent)
        self.etat = etat
        self.acces = acces
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        grille = cartes.Grille(self)
        self.grille = grille
        self.bandeau = BandeauAlertes(grille)
        grille.ajouter(self.bandeau, 0, 0, 1, 4)
        self.cartes = {"batterie": CarteVue("Batterie", grille), "conso": CarteVue("Consommation", grille),
                       "cpu": CarteVue("Processeur", grille), "ram": CarteVue("Mémoire", grille)}
        self.jauge = cartes.JaugeBatterie(0)
        self.cartes["batterie"].widget.poser_droite(self.jauge)
        cibles = {"batterie": ("batterie", {"vue": "apercu"}), "conso": ("batterie", {"vue": "watts"}),
                  "cpu": ("processus", {"tri": "cpu"}), "ram": ("processus", {"tri": "ram"})}
        for i, (cle, c) in enumerate(self.cartes.items()):
            grille.ajouter(c.widget, 1, i)
            _Clic(c.widget, lambda o=cibles[cle]: ouvrir(self, *o))
        # courbe 12 h
        self.carte_courbe = cartes.Carte("12 dernières heures")
        self.carte_courbe.definir_legende(legende_courbe([], {}))
        self.courbe = Graphique(interactif=True, hauteur_min="graph_hist_min")
        self.courbe.message = "Historique en cours de lecture…"
        self.courbe.clic_temps.connect(lambda t: ouvrir(self, "processus", {"historique": t}))
        self.carte_courbe.corps.addWidget(self.courbe, 1)
        grille.ajouter(self.carte_courbe, 2, 0, 1, 2)
        # gourmands
        self.carte_top = cartes.Carte("Les plus gourmands", "processeur · 2 s")
        self.gourmands = ListeGourmands(acces)
        self.carte_top.corps.addWidget(self.gourmands, 1)
        grille.ajouter(self.carte_top, 2, 2, 1, 2)
        for k in range(4):
            grille.grille.setColumnStretch(k, 1)
        grille.grille.setRowStretch(2, 1)
        lay.addWidget(grille, 1)

        self.alertes = Alertes(etat, notifieur, self)
        self.alertes.changees.connect(self._montrer_alertes)
        self.histos = {s: Histo(acces, s, DUREE_COURBE_S, 60, self._histo_recu) for s in ("cpu", "batterie", "conso")}
        self._minuteur = QTimer(self)
        self._minuteur.setInterval(PERIODE_HISTO_MS)
        self._minuteur.timeout.connect(self.demander_historique)
        self.nb_rafraichissements = 0
        self.nb_courbes = 0
        for c in self.cartes.values():
            c.montrer("—", "", "", [""] * LIGNES_DETAIL)
        etat.change.connect(self._sur_change)
        etat.connexion_change.connect(self._sur_connexion)

    # ---- connexion
    def _sur_connexion(self):
        """Hors ligne (ou reconnexion en cours) : les dernières valeurs restent, grisées."""
        gris = self.etat.connexion != "en_ligne"
        for c in self.cartes.values():
            c.griser(gris)
        if not gris and self.isVisible():
            self.demander_historique()

    def _sur_change(self, cles):
        if self.isVisible() and cles & CLES_SUIVIES:
            self.rafraichir(cles)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.rafraichir(frozenset({"*"}))
        self._montrer_alertes()
        self.demander_historique()
        self._minuteur.start()

    def hideEvent(self, ev):
        self._minuteur.stop()
        super().hideEvent(ev)

    # ---- chiffres vivants
    def rafraichir(self, cles):
        d = self.etat.donnees
        tout = "*" in cles
        self.nb_rafraichissements += 1
        if tout or "batterie" in cles:
            self.cartes["batterie"].montrer(*textes_batterie(d.get("batterie")))
            pct = (d.get("batterie") or {}).get("pct") if isinstance(d.get("batterie"), dict) else None
            if _num(pct) and pct != self.jauge.pct:
                self.jauge.definir(pct)
        if tout or "conso_w" in cles or "batterie" in cles:
            self.cartes["conso"].montrer(*textes_conso(d.get("conso_w"), d.get("batterie")))
        if tout or "cpu" in cles:
            self.cartes["cpu"].montrer(*textes_cpu(d.get("cpu")))
        if tout or "ram" in cles:
            self.cartes["ram"].montrer(*textes_ram(d.get("ram")))
        if tout or "processus" in cles:
            self.gourmands.definir(self.etat.valeur("processus", "top", defaut=[]), self.maintenant())
        if tout or cles & {"sites", "services"}:
            self._montrer_alertes()

    def _montrer_alertes(self):
        if self.isVisible():
            self.bandeau.definir(self.alertes.liste, resume_ok(self.etat.donnees), details_resume(self.etat.donnees))

    # ---- courbe 12 h
    def maintenant(self):
        t = self.etat.valeur("t")
        return t if _num(t) else time.time()

    def annuler_confirmation(self):
        """Échap sur la Vue d'ensemble : annule la confirmation d'arrêt des gourmands (True si annulée)."""
        return self.gourmands.annuler_confirmation()

    def demander_historique(self):
        if self.acces is None or self.etat.connexion == "hors_ligne":
            return
        m = self.maintenant()
        for h in self.histos.values():
            h.demander(m)

    def _histo_recu(self, _h):
        if any(h.en_cours for h in self.histos.values()):
            return
        self.dessiner_courbe()

    def dessiner_courbe(self):
        m = self.maintenant()
        cpu = self.histos["cpu"].liste()
        bat = self.histos["batterie"].liste()
        etats = etats_batterie(bat, self.histos["conso"].liste())
        erreur = next((h.erreur for h in self.histos.values() if h.erreur), None)
        self.courbe.message = erreur or "Aucune donnée sur 12 h"
        couleurs = {"en charge": "ok", "en décharge": "attention"}
        self.courbe.definir([Serie("Processeur", cpu, "accent", "%", 1, moyenne=True),
                             Serie("Batterie", bat, "ok", "%", 0, aire=False, etats=etats, pente=True,
                                   couleurs_etats=couleurs)],
                            maintenant=m, debut=m - DUREE_COURBE_S, fin=m, ymin=0, ymax=100)
        self.carte_courbe.definir_legende(legende_courbe(etats, couleurs))
        self.nb_courbes += 1
