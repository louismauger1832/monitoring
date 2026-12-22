"""Résumé du matin (J8, lot 3 ; option des Paramètres, décochée par défaut).

Une bulle près de l'horloge, une fois par jour, au premier état reçu à partir de 5 h (ou à l'ouverture de l'appli si
elle démarre plus tard) : relances de la nuit, disponibilité des sites, batterie. Sources : l'état /v2/etat déjà reçu
et, si le relais la connaît, la route /v2/incidents?jours=1 (lue dans un fil, jamais dans celui de l'interface).
`composer` est pure : testée sans écran.
"""
import threading
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, Signal

from . import client, config, formats as F
from .pages import sites_en_ligne

HEURE_MATIN = 5          # avant 5 h, on attend (un état reçu à 0 h 05 n'est pas « le matin »)
DEBUT_NUIT = 20          # la nuit commence la veille à 20 h
TITRE = "Résumé du matin"
SENS_BATTERIE = {"charge": "en charge", "decharge": "sur batterie", "pleine": "pleine",
                 "branchee": "branchée", "secteur": "sur secteur"}


def debut_nuit(maintenant):
    """Veille 20 h (ou aujourd'hui 20 h si on est déjà le soir)."""
    jour = maintenant.date() if maintenant.hour >= DEBUT_NUIT else maintenant.date() - timedelta(days=1)
    return datetime(jour.year, jour.month, jour.day, DEBUT_NUIT)


def _hhmm(iso):
    return iso[11:16] if iso and len(iso) >= 16 else "?"


def composer(etat, incidents=None, maintenant=None):
    """(titre, texte) de la bulle. `incidents` = réponse normalisée de client.lire_incidents (ou None)."""
    maintenant = maintenant or datetime.now()
    lignes = []
    # 1. relances de la nuit (incidents notés par les gardiens depuis la veille 20 h)
    if incidents is not None:
        seuil = debut_nuit(maintenant).strftime("%Y-%m-%dT%H:%M")
        nuit = []
        for s in incidents.get("sites") or []:
            for i in s.get("incidents") or []:
                if (i.get("debut") or "") >= seuil:
                    nuit.append((i.get("debut") or "", s.get("nom") or s.get("id") or "?", i))
        nuit.sort()
        if not nuit:
            lignes.append("Nuit calme : aucune relance, aucun arrêt.")
        else:
            details = []
            for debut, nom, i in nuit[:3]:
                d = i.get("duree_min")
                details.append(f"{nom} à {_hhmm(debut)}" + (f" ({F.nombre(d)} min)" if d is not None else ""))
            n = len(nuit)
            lignes.append(f"Nuit : {n} arrêt{'s' if n > 1 else ''} relancé{'s' if n > 1 else ''} · "
                          + ", ".join(details) + (" …" if n > 3 else ""))
    else:
        relances = [a for a in etat.get("dernieres_actions") or [] if (a.get("fin") or "") >=
                    debut_nuit(maintenant).strftime("%Y-%m-%dT%H:%M")]
        if relances:
            lignes.append(f"Nuit : {len(relances)} action{'s' if len(relances) > 1 else ''} sur le serveur.")
        else:
            lignes.append("Nuit : rien à signaler (historique des incidents indisponible).")
    # 2. disponibilité
    dispos = [(s.get("disponibilite"), s.get("nom") or s.get("id")) for s in (incidents or {}).get("sites") or []
              if s.get("disponibilite") is not None]
    en_ligne, total = sites_en_ligne(etat)
    if dispos:
        pire = min(dispos)
        if pire[0] >= 99.995:
            lignes.append(f"Disponibilité 24 h : 100 % · {en_ligne}/{total} sites en ligne.")
        else:
            lignes.append(f"Disponibilité 24 h : {F.nombre(pire[0], 2)} % au plus bas ({pire[1]}) · "
                          f"{en_ligne}/{total} sites en ligne.")
    else:
        lignes.append(f"Sites en ligne : {en_ligne}/{total}.")
    # 3. batterie
    b = ((etat.get("systeme") or {}).get("batterie")) or {}
    if b.get("niveau") is not None:
        sens = SENS_BATTERIE.get(b.get("etat") or "", "")
        lignes.append(f"Batterie : {F.nombre(b['niveau'])} %" + (f", {sens}." if sens else "."))
    return TITRE, "\n".join(lignes)


class ResumeMatin(QObject):
    """Décide quand montrer le résumé (une fois par jour, date gardée dans config.json « resume_dernier »)."""
    pret = Signal(str, str)

    def __init__(self, fenetre, horloge=None):
        super().__init__(fenetre)
        self.f = fenetre
        self.conf = fenetre.conf
        self.horloge = horloge or datetime.now
        self.dernier = None                 # (titre, texte) du dernier résumé (essais)
        self.pret.connect(self._montrer)

    def verifier(self, etat):
        if not self.conf.get("resume_matin"):
            return False
        maintenant = self.horloge()
        jour = maintenant.date().isoformat()
        if maintenant.hour < HEURE_MATIN or self.conf.get("resume_dernier") == jour:
            return False
        self.conf["resume_dernier"] = jour
        try:
            config.ecrire(self.conf)
        except OSError:
            pass
        relais, jeton = self.conf.get("relais", ""), self.conf.get("jeton", "")

        def travail():
            try:
                inc = client.lire_incidents(relais, jeton, 1)
            except Exception:  # noqa: BLE001  relais d'avant J7, réseau : résumé sans les incidents
                inc = None
            try:
                titre, texte = composer(etat, inc, maintenant)
            except Exception as e:  # noqa: BLE001  jamais de plantage pour un résumé
                titre, texte = TITRE, f"Résumé impossible ({type(e).__name__})."
            self.pret.emit(titre, texte)
        threading.Thread(target=travail, daemon=True).start()
        return True

    def _montrer(self, titre, texte):
        self.dernier = (titre, texte)
        zn = getattr(self.f, "zone_notif", None)
        if zn is not None and zn.tray is not None:
            from PySide6.QtWidgets import QSystemTrayIcon
            zn.tray.showMessage(titre, texte, QSystemTrayIcon.MessageIcon.Information, 12000)
