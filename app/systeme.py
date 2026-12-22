"""Page « Système » (v0.8, J9 lot A, add-ons 1, 2 et 5 choisis par Louis le 04/12/2026) : sécurité ssh, mises à jour
Debian, santé du disque. Lecture seule : l'appli n'installe rien et ne lance aucune commande sur le serveur.

Routes (contrat v0.8) : GET /v2/securite, /v2/majsys, /v2/disque. SuiviSysteme les relit toutes les 10 min dans un fil
(alertes même fenêtre cachée) et toutes les 60 s quand la page est visible ; bouton « Actualiser ».
Alertes (AlertesSysteme, logique pure, testée sans écran) : série de refus ssh, mises à jour de sécurité en attente
depuis 7 j ou plus, disque usé (>= 80 %), erreurs média (> 0), état SMART global en échec. Une alerte par changement ;
elle revient seulement après que la cause a disparu. Rien tant que le relevé root n'est pas installé.
Le relevé root (ssh, SMART) : ~/Projet/linux/installer_monitoring_root.sh, lancé une fois par Louis avec sudo.
"""
import threading

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import client, formats as F, theme
from .pages import Chiffre, Icone, Page, Separateur
from .widgets import (Barre, Bouton, GrilleSouple, LabelElide, Puce, Verre, alpha, definir_role, definir_ton,
                      etiquette, texte)

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
ROUTES = ("securite", "majsys", "disque")
INTERVALLE_MS = 10 * 60 * 1000
INTERVALLE_VISIBLE_MS = 60 * 1000
COMMANDE_ROOT = "sudo bash ~/Projet/linux/installer_monitoring_root.sh"
NIVEAUX = ("ok", "attention", "panne", "inconnu")
LIBELLE_NIVEAU = {"ok": "Tout va bien", "attention": "À regarder", "panne": "Problème", "inconnu": "Inconnu"}
USURE_ALERTE = 80
SOURCES = ("tailscale", "openssh")          # relevé v2 (J9 suite) : Tailscale SSH (tailscaled) ou SSH classique (sshd)
LIBELLE_SOURCE = {"tailscale": "Tailscale SSH", "openssh": "SSH classique"}


# ---------------------------------------------------------------------------------------------- lecture (client)
def _resume(b):
    r = client._d(b.get("resume"))
    return {"niveau": r.get("niveau") if r.get("niveau") in NIVEAUX else "inconnu", "texte": client._s(r.get("texte")) or ""}


def _entier(x):
    n = client._n(x)
    return int(n) if n is not None else 0


def normaliser(quoi, brut):
    """Réponse d'une des 3 routes -> dictionnaire sûr (champs manquants ou de mauvais type remplacés)."""
    b = client._d(brut)
    s, n, d, l = client._s, client._n, client._d, client._l
    base = {"heure": s(b.get("heure")), "resume": _resume(b), "erreur": s(b.get("erreur"))}
    if quoi == "securite":
        serie = d(b.get("serie"))
        total = d(b.get("total"))
        recent = d(b.get("recent"))
        ssh = d(b.get("ssh"))
        base.update(
            installe=client._b(b.get("installe")), a_jour=client._b(b.get("a_jour")), genere=s(b.get("genere")),
            age_min=n(b.get("age_min")), jours=_entier(b.get("jours")) or 7,
            serie={"en_cours": client._b(serie.get("en_cours")), "refus_1h": n(serie.get("refus_1h")),
                   "adresses_refus_1h": n(serie.get("adresses_refus_1h")), "seuil": n(serie.get("seuil"))},
            total={"reussies": n(total.get("reussies")), "refusees": n(total.get("refusees"))},
            recent={"refus_1h": n(recent.get("refus_1h")), "refus_24h": n(recent.get("refus_24h")),
                    "reussies_24h": n(recent.get("reussies_24h"))},
            par_heure=[{"heure": s(p.get("heure")), "reussies": _entier(p.get("reussies")),
                        "refusees": _entier(p.get("refusees"))} for p in _dicts((b.get("par_heure")))][-24:],
            par_jour=[{"jour": s(p.get("jour")), "reussies": _entier(p.get("reussies")),
                       "refusees": _entier(p.get("refusees"))} for p in _dicts((b.get("par_jour")))][-7:],
            adresses=[{"ip": s(a.get("ip")) or "?", "genre": s(a.get("genre")) or "inconnu",
                       "reussies": _entier(a.get("reussies")), "refusees": _entier(a.get("refusees")),
                       "derniere": s(a.get("derniere")), "appareil": _appareil(a.get("appareil"))}
                      for a in _dicts((b.get("adresses")))][:20],
            dernieres_reussies=[{"quand": s(x.get("quand")), "utilisateur": s(x.get("utilisateur")) or "?",
                                 "ip": s(x.get("ip")) or "?", "genre": s(x.get("genre")) or "inconnu",
                                 "methode": s(x.get("methode")) or "?",
                                 "source": x.get("source") if x.get("source") in SOURCES else None,
                                 "appareil": _appareil(x.get("appareil")), "duree_s": n(x.get("duree_s"))}
                                for x in _dicts((b.get("dernieres_reussies")))][:10],
            par_source=({src: {k: _entier(d(d(b.get("par_source")).get(src)).get(k))
                               for k in ("reussies", "refusees", "reussies_24h", "refus_24h")} for src in SOURCES}
                        if isinstance(b.get("par_source"), dict) else None),
            ssh={"actif": ssh.get("actif") if isinstance(ssh.get("actif"), bool) else None,
                 "ecoute": [str(e) for e in l(ssh.get("ecoute")) if isinstance(e, str)][:6]})
    elif quoi == "majsys":
        r = d(b.get("redemarrage"))
        base.update(
            verifie=s(b.get("verifie")), listes=s(b.get("listes")), listes_age_h=n(b.get("listes_age_h")),
            nb=_entier(b.get("nb")), nb_securite=_entier(b.get("nb_securite")),
            securite_plus_vieille_j=n(b.get("securite_plus_vieille_j")),
            seuil_securite_j=n(b.get("seuil_securite_j")) or 7, derniere_maj=s(b.get("derniere_maj")),
            redemarrage={"requis": client._b(r.get("requis")),
                         "paquets": [str(p) for p in l(r.get("paquets")) if isinstance(p, str)][:30]},
            paquets=[{"nom": s(p.get("nom")) or "?", "version": s(p.get("version")) or "", "depuis": s(p.get("depuis")),
                      "securite": client._b(p.get("securite")), "vu_le": s(p.get("vu_le"))}
                     for p in _dicts((b.get("paquets")))][:300])
    else:
        disques = []
        for x in _dicts((b.get("disques"))):
            disques.append({
                "nom": s(x.get("nom")) or "?", "type": s(x.get("type")) or "", "modele": s(x.get("modele")) or "?",
                "capacite_o": n(x.get("capacite_o")),
                "etat_global": x.get("etat_global") if x.get("etat_global") in ("ok", "echec") else "inconnu",
                "usure_pct": n(x.get("usure_pct")), "temperature_c": n(x.get("temperature_c")),
                "erreurs_media": n(x.get("erreurs_media")), "heures": n(x.get("heures")),
                "arrets_brutaux": n(x.get("arrets_brutaux")), "reserve_pct": n(x.get("reserve_pct")),
                "ecrit_to": n(x.get("ecrit_to")),
                "niveau": x.get("niveau") if x.get("niveau") in NIVEAUX else "inconnu",
                "raisons": [str(t) for t in l(x.get("raisons")) if isinstance(t, str)][:6]})
        base.update(installe=client._b(b.get("installe")), a_jour=client._b(b.get("a_jour")), genere=s(b.get("genere")),
                    age_min=n(b.get("age_min")), disques=disques[:8])
    return base


def _appareil(x):
    """Nom court d'un appareil Tailscale (relevé v2) ; tout ce qui ressemble à un compte (« @ ») est écarté."""
    if not isinstance(x, str) or "@" in x:
        return None
    x = x.strip()[:40]
    return x or None


def _dicts(x):
    return [y for y in client._l(x) if isinstance(y, dict)]


def lire(relais, jeton, quoi, delai=client.DELAI_S):
    brut, _ = client._requete(relais, jeton, f"/v2/{quoi}", delai, quoi=f"/v2/{quoi}")
    return normaliser(quoi, brut)


# ---------------------------------------------------------------------------------------------- alertes (pur)
class AlertesSysteme:
    """(quoi, données normalisées) -> [(titre, texte, niveau)]. Réglages : « alerte_ssh », « alerte_majsys »,
    « alerte_disque_sante » (vrais par défaut) ; le suivi continue quand une case est décochée."""

    def __init__(self, reglages=None):
        self.reglages = reglages if reglages is not None else {}
        self.serie = False
        self.secu_vieille = False
        self.disques = {}            # nom -> set des causes déjà annoncées

    def comparer(self, quoi, d):
        if quoi == "securite":
            sortie, cle = self._securite(d), "alerte_ssh"
        elif quoi == "majsys":
            sortie, cle = self._majsys(d), "alerte_majsys"
        elif quoi == "disque":
            sortie, cle = self._disque(d), "alerte_disque_sante"
        else:
            return []
        return sortie if self.reglages.get(cle, True) else []

    def _securite(self, d):
        serie = d.get("serie") or {}
        en_cours = bool(d.get("installe")) and bool(serie.get("en_cours"))
        sortie = []
        if en_cours and not self.serie:
            n, a = serie.get("refus_1h"), serie.get("adresses_refus_1h")
            sortie.append(("Série de refus SSH", f"{F.nombre(n)} connexions ssh refusées en 1 h"
                           + (f" depuis {F.nombre(a)} adresse(s)" if a else "")
                           + " : quelqu'un essaie d'entrer sur le serveur.", "panne"))
        self.serie = en_cours
        return sortie

    def _majsys(self, d):
        j, seuil = d.get("securite_plus_vieille_j"), d.get("seuil_securite_j") or 7
        vieille = bool(d.get("nb_securite")) and j is not None and j >= seuil
        sortie = []
        if vieille and not self.secu_vieille:
            sortie.append(("Mises à jour de sécurité en attente", f"{d.get('nb_securite')} mise(s) à jour de sécurité "
                           f"attendent depuis {int(j)} j : « sudo apt upgrade » sur le serveur.", "attention"))
        self.secu_vieille = vieille
        return sortie

    def _disque(self, d):
        if not d.get("installe"):
            return []
        sortie = []
        vus = set()
        for x in d.get("disques") or []:
            nom = x.get("nom") or "?"
            vus.add(nom)
            causes = set()
            if x.get("etat_global") == "echec":
                causes.add("echec")
            if x.get("usure_pct") is not None and x["usure_pct"] >= USURE_ALERTE:
                causes.add("usure")
            if x.get("erreurs_media") is not None and x["erreurs_media"] > 0:
                causes.add("media")
            anciennes = self.disques.get(nom, set())
            for c in sorted(causes - anciennes):
                if c == "echec":
                    sortie.append((f"Disque {nom} : état SMART en échec", "Le disque annonce lui-même sa panne : "
                                   "sauvegarde tout de suite et prévois son remplacement.", "panne"))
                elif c == "usure":
                    sortie.append((f"Disque {nom} usé à {F.nombre(x['usure_pct'])} %", "Le disque approche de sa fin "
                                   "de vie annoncée : prévois son remplacement.", "attention"))
                else:
                    sortie.append((f"Disque {nom} : {F.nombre(x['erreurs_media'])} erreur(s) média",
                                   "Des données n'ont pas pu être lues ou écrites : vérifie les sauvegardes.", "panne"))
            self.disques[nom] = causes
        for nom in list(self.disques):
            if nom not in vus:
                self.disques.pop(nom)
        return sortie


# ---------------------------------------------------------------------------------------------- suivi
class SuiviSysteme(QObject):
    """Relit les 3 routes (une après l'autre, dans un fil) toutes les 10 min, et 8 s après le démarrage."""
    recu = Signal(str, dict)
    echec = Signal(str, str)
    fini = Signal()

    def __init__(self, connexion, parent=None, intervalle_ms=INTERVALLE_MS, premier_ms=8000):
        super().__init__(parent)
        self.cnx = connexion
        self.en_cours = False
        self.donnees = {}
        self._t = QTimer(self)
        self._t.timeout.connect(self.lire)
        self._t.start(intervalle_ms)
        if premier_ms is not None:
            QTimer.singleShot(premier_ms, self.lire)

    def lire(self):
        if self.en_cours or self.cnx is None or not getattr(self.cnx, "relais", None):
            return False
        self.en_cours = True
        relais, jeton = self.cnx.relais, self.cnx.jeton

        def travail():
            try:
                for quoi in ROUTES:
                    try:
                        d = lire(relais, jeton, quoi)
                        self.donnees[quoi] = d
                        self.recu.emit(quoi, d)
                    except client.ErreurRelais as e:
                        self.echec.emit(quoi, e.message)
                    except Exception as e:  # noqa: BLE001
                        self.echec.emit(quoi, f"Erreur inattendue : {type(e).__name__}")
            finally:
                self.en_cours = False
                self.fini.emit()
        threading.Thread(target=travail, daemon=True).start()
        return True


# ---------------------------------------------------------------------------------------------- briques
def _age(minutes):
    if minutes is None:
        return "—"
    if minutes < 1:
        return "à l'instant"
    return "il y a " + F.duree(minutes * 60, court=True)


def _ton(niveau):
    return {"ok": "ok", "attention": "attention", "panne": "panne"}.get(niveau, "inconnu")


class Barres24(QWidget):
    """24 dernières heures : barres empilées (réussies en vert, refusées en rose / rouge)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.heures = []
        self.setFixedHeight(64)
        self.setMinimumWidth(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, heures):
        self.heures = list(heures or [])[-24:]
        total = sum(h["reussies"] + h["refusees"] for h in self.heures)
        self.setToolTip(f"{total} connexion(s) sur 24 h · vert : réussies, rouge : refusées")
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = 24
        larg = self.width() / n
        bas = self.height() - 14
        plafond = max([h["reussies"] + h["refusees"] for h in self.heures] + [4])
        p.setPen(Qt.PenStyle.NoPen)
        decal = n - len(self.heures)
        for i in range(n):
            x = i * larg + larg * .2
            p.setBrush(t["piste"])
            p.drawRoundedRect(QRectF(x, bas - 3, larg * .6, 3), 1.5, 1.5)
        for i, h in enumerate(self.heures):
            x = (decal + i) * larg + larg * .2
            y = bas
            for valeur, couleur in ((h["reussies"], t["vert"]), (h["refusees"], t["rouge"])):
                if valeur <= 0:
                    continue
                haut = max(3.0, (bas - 2) * valeur / plafond)
                p.setBrush(alpha(couleur, .85))
                p.drawRoundedRect(QRectF(x, y - haut, larg * .6, haut), 2.5, 2.5)
                y -= haut
        p.setPen(t["tres_discret"])
        p.setFont(theme.police(10.5))
        if self.heures:
            for i, h in enumerate(self.heures):
                if i % 6 == 0 or i == len(self.heures) - 1:
                    lab = (h["heure"] or "")[11:13] + " h"
                    p.drawText(QRectF((decal + i) * larg - 10, bas + 1, larg + 20, 13), Qt.AlignmentFlag.AlignHCenter,
                               lab)
        p.end()


class LigneInfo(QWidget):
    """« libellé ......... valeur » (avec un sous-texte discret à droite)."""

    def __init__(self, libelle, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 5, 0, 5)
        h.setSpacing(10)
        self.lib = LabelElide(libelle)
        self.lib.setFont(texte("", 13.5, DB).font())
        self.sous = LabelElide("")
        self.sous.setFont(texte("", 12.5).font())
        definir_role(self.sous, "discret")
        self.val = Puce("", None)
        h.addWidget(self.lib, 2)
        h.addWidget(self.sous, 3)
        h.addWidget(self.val, 0, Qt.AlignmentFlag.AlignVCenter)

    def set(self, libelle, sous="", valeur="", ton=None):
        self.lib.setText(libelle)
        self.sous.setText(sous)
        self.val.set(valeur, ton)
        self.val.setVisible(bool(valeur))


class _Liste(QVBoxLayout):
    """Liste de LigneInfo réutilisées (pas de clignotement)."""

    def __init__(self):
        super().__init__()
        self.setSpacing(0)
        self.lignes = []

    def poser(self, elements):
        while len(self.lignes) < len(elements):
            w = LigneInfo("")
            self.addWidget(w)
            self.lignes.append(w)
        for i, w in enumerate(self.lignes):
            if i < len(elements):
                w.set(*elements[i])
                w.show()
            else:
                w.hide()


class _Carte(Verre):
    def __init__(self, titre, icone, parent=None):
        super().__init__(parent, padding=(24, 18, 24, 16), survol=False)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        # 1.6 : l'état (puce) et le résumé sont sur la tuile ; le texte complet est dans le panneau
        self.puce = Puce("…", None)
        self.resume = texte("En attente de la première lecture…", 13.5, role="discret", retour=True)
        self.v.addWidget(self.resume)
        self.contenu_carte = QWidget()
        self.vc = QVBoxLayout(self.contenu_carte)
        self.vc.setContentsMargins(0, 4, 0, 0)
        self.vc.setSpacing(8)
        self.v.addWidget(self.contenu_carte)
        self.absent = texte("", 13, role="discret", retour=True)
        self.absent.hide()
        self.v.addWidget(self.absent)
        from .depliant import rendre_repliable
        rendre_repliable(self, titre, icone, bas=(self.puce,))
        self.icone = self.volet.entete.icone

    def entete(self, d, installe=True):
        r = d["resume"]
        self.puce.set(LIBELLE_NIVEAU.get(r["niveau"], "Inconnu") if installe else "Non installé", _ton(r["niveau"]))
        self.icone.set(ton=_ton(r["niveau"]) if r["niveau"] != "ok" else None)
        self.resume.setText(r["texte"] or "—")
        definir_ton(self.resume, None)
        self.volet.signaler(installe and r["niveau"] in ("attention", "panne"))
        self.contenu_carte.setVisible(installe)
        self.absent.setVisible(not installe)
        if not installe:
            self.absent.setText("Le relevé root (journal de ssh, santé SMART du disque) n'est pas encore installé sur "
                                f"le serveur. Une fois, dans un terminal du serveur : {COMMANDE_ROOT}")

    def erreur(self, message):
        self.puce.set("Injoignable", "inconnu")
        self.resume.setText("Lecture impossible : " + message)
        definir_ton(self.resume, "panne")


# ---------------------------------------------------------------------------------------------- cartes
class CarteSecurite(_Carte):
    def __init__(self, parent=None):
        super().__init__("Connexions ssh", "cadenas", parent)
        chiffres = QHBoxLayout()
        chiffres.setSpacing(28)
        self.c_ok = Chiffre("Réussies", 28)
        self.c_refus = Chiffre("Refusées", 28)
        self.c_1h = Chiffre("Refus · dernière heure", 28)
        for c in (self.c_ok, self.c_refus, self.c_1h):
            chiffres.addWidget(c, 0, Qt.AlignmentFlag.AlignTop)
        chiffres.addStretch(1)
        self.vc.addLayout(chiffres)
        self.vc.addWidget(texte("Connexions des 24 dernières heures", 12, DB, role="discret"))
        self.barres = Barres24()
        self.vc.addWidget(self.barres)
        self.vc.addWidget(Separateur())
        self.vc.addWidget(texte("Dernières connexions réussies", 12, DB, role="discret"))
        self.l_reussies = _Liste()
        self.vc.addLayout(self.l_reussies)
        self.vc.addWidget(texte("Adresses les plus actives (masquées sauf Tailscale)", 12, DB, role="discret"))
        self.l_adresses = _Liste()
        self.vc.addLayout(self.l_adresses)
        self.pied = texte("", 12, role="tres_discret", retour=True)
        self.vc.addWidget(self.pied)

    def set(self, d):
        self.entete(d, d["installe"])
        if not d["installe"]:
            return
        t, r = d["total"], d["recent"]
        self.volet.entete.set_resume(f"refus sur 24 h  ·  {F.nombre(r['reussies_24h'])} connexions", None,
                                     F.nombre(r["refus_24h"]))
        self.c_ok.set(F.nombre(t["reussies"]), f"{F.nombre(r['reussies_24h'])} sur 24 h")
        self.c_refus.set(F.nombre(t["refusees"]), f"{F.nombre(r['refus_24h'])} sur 24 h",
                         "attention" if (t["refusees"] or 0) > 0 else None)
        serie = d["serie"]
        self.c_1h.set(F.nombre(r["refus_1h"]), f"série à partir de {F.nombre(serie['seuil'])}",
                      "panne" if serie["en_cours"] else None)
        self.barres.set(d["par_heure"])
        genre = {"tailscale": "Tailscale", "local": "réseau local", "internet": "Internet"}
        self.l_reussies.poser([_ligne_reussie(x) for x in d["dernieres_reussies"][:4]]
                              or [("Aucune connexion réussie", "", "", None)])
        self.l_adresses.poser([(a["ip"], f"{a['appareil'] + ' · ' if a.get('appareil') else ''}"
                                         f"{genre.get(a['genre'], a['genre'])} · dernière {F.date_courte(a['derniere'])}",
                                f"{a['reussies']} ok · {a['refusees']} refus",
                                "panne" if a["refusees"] and not a["reussies"] else ("ok" if not a["refusees"] else
                                                                                     "attention"))
                               for a in d["adresses"][:4]] or [("Aucune adresse", "", "", None)])
        ssh = d["ssh"]
        ecoute = ", ".join(ssh["ecoute"]) or "—"
        toutes = any(e in ("0.0.0.0", "[::]", "*") for e in ssh["ecoute"])
        ps = d.get("par_source")
        sources = (f"Tailscale SSH : {F.nombre(ps['tailscale']['reussies'])} ok · {F.nombre(ps['tailscale']['refusees'])} "
                   f"refus · SSH classique : {F.nombre(ps['openssh']['reussies'])} ok · "
                   f"{F.nombre(ps['openssh']['refusees'])} refus\n") if ps else ""
        self.pied.setText(f"{sources}ssh {'actif' if ssh['actif'] else 'arrêté' if ssh['actif'] is False else '?'} · "
                          f"écoute : {ecoute}{' (toutes les adresses du serveur)' if toutes else ''} · relevé root "
                          f"{_age(d['age_min'])}")
        definir_ton(self.pied, None if d["a_jour"] else "attention")


def _ligne_reussie(x):
    """Ligne « Dernières connexions réussies » : utilisateur ; quand · appareil (ip) · durée ; source (+ méthode)."""
    lieu = f"{x['appareil']} ({x['ip']})" if x.get("appareil") else x["ip"]
    duree = x.get("duree_s")
    if duree is not None:
        lieu += f" · {round(duree / 60)} min" if duree >= 60 else f" · {int(duree)} s"
    src = x.get("source")
    if src == "tailscale":
        valeur = LIBELLE_SOURCE[src]
    elif src == "openssh":
        valeur = f"{LIBELLE_SOURCE[src]} · {x['methode']}"
    else:
        valeur = x["methode"]                                   # relevé v1 : pas de source
    return (x["utilisateur"], f"{F.date_courte(x['quand'])} · {lieu}", valeur,
            "ok" if x["genre"] == "tailscale" else "attention")


class CarteMajsys(_Carte):
    def __init__(self, parent=None):
        super().__init__("Mises à jour Debian", "rafraichir", parent)
        chiffres = QHBoxLayout()
        chiffres.setSpacing(28)
        self.c_nb = Chiffre("Disponibles", 28)
        self.c_secu = Chiffre("De sécurité", 28)
        self.c_age = Chiffre("Sécurité en attente", 28)
        for c in (self.c_nb, self.c_secu, self.c_age):
            chiffres.addWidget(c, 0, Qt.AlignmentFlag.AlignTop)
        chiffres.addStretch(1)
        self.vc.addLayout(chiffres)
        self.redemarrage = Puce("", None)
        self.vc.addWidget(self.redemarrage)
        self.vc.addWidget(texte("Paquets à mettre à jour (sécurité d'abord)", 12, DB, role="discret"))
        self.l_paquets = _Liste()
        self.vc.addLayout(self.l_paquets)
        self.pied = texte("", 12, role="tres_discret", retour=True)
        self.vc.addWidget(self.pied)

    def set(self, d):
        self.entete(d, True)
        secu = d["nb_securite"]
        self.volet.entete.set_resume(f"à installer  ·  dont {F.nombre(secu)} de sécurité" if secu else "à installer",
                                     None, F.nombre(d["nb"]))
        self.c_nb.set(F.nombre(d["nb"]))
        self.c_secu.set(F.nombre(d["nb_securite"]), "", "attention" if d["nb_securite"] else None)
        j = d["securite_plus_vieille_j"]
        self.c_age.set(f"{F.nombre(j)} j" if j is not None and d["nb_securite"] else "—",
                       f"alerte à {F.nombre(d['seuil_securite_j'])} j",
                       "attention" if j is not None and d["nb_securite"] and j >= d["seuil_securite_j"] else None)
        rd = d["redemarrage"]
        self.redemarrage.set("Redémarrage demandé" + (f" ({', '.join(rd['paquets'][:2])})" if rd["paquets"] else "")
                             if rd["requis"] else "Aucun redémarrage demandé", "attention" if rd["requis"] else "ok")
        self.l_paquets.poser([(p["nom"], f"{p['depuis'] or '?'} → {p['version']}", "sécurité" if p["securite"] else "",
                               "attention" if p["securite"] else None) for p in d["paquets"][:6]]
                             or [("Aucune mise à jour en attente", "", "", None)])
        reste = d["nb"] - min(6, len(d["paquets"]))
        morceaux = []
        if reste > 0:
            morceaux.append(f"+ {reste} autre(s)")
        morceaux.append(f"dernière mise à jour faite : {F.date_courte(d['derniere_maj'])}")
        age = d["listes_age_h"]
        if age is not None:
            morceaux.append(f"liste apt {_age(age * 60)}")
        texte_pied = " · ".join(morceaux)
        if age is not None and age > 72:
            texte_pied += " : liste ancienne, « sudo apt update » d'abord pour voir les dernières mises à jour"
        self.pied.setText(texte_pied + " · installer : sudo apt upgrade (sur le serveur)")
        definir_ton(self.pied, "attention" if age is not None and age > 72 else None)


class CarteDisque(_Carte):
    def __init__(self, parent=None):
        super().__init__("Santé du disque", "disque", parent)
        self.modele = texte("", 14, DB)
        self.vc.addWidget(self.modele)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(texte("Usure", 12.5, DB, role="discret"))
        self.barre = Barre(8, seuils=(.6, .8))
        h.addWidget(self.barre, 1)
        self.usure = texte("—", 14, B, chiffres=True)
        h.addWidget(self.usure)
        self.vc.addLayout(h)
        chiffres = QHBoxLayout()
        chiffres.setSpacing(28)
        self.c_temp = Chiffre("Température", 24)
        self.c_err = Chiffre("Erreurs média", 24)
        self.c_heures = Chiffre("Heures de marche", 24)
        for c in (self.c_temp, self.c_err, self.c_heures):
            chiffres.addWidget(c, 0, Qt.AlignmentFlag.AlignTop)
        chiffres.addStretch(1)
        self.vc.addLayout(chiffres)
        self.l_info = _Liste()
        self.vc.addLayout(self.l_info)
        self.pied = texte("", 12, role="tres_discret", retour=True)
        self.vc.addWidget(self.pied)

    def set(self, d):
        self.entete(d, d["installe"] and bool(d["disques"]))
        if not d["installe"]:
            return
        if not d["disques"]:
            self.contenu_carte.hide()
            self.absent.setText(d["erreur"] or "Aucun disque lu par smartctl.")
            self.absent.show()
            return
        x = d["disques"][0]
        cap = F.taille(x["capacite_o"]) if x["capacite_o"] else ""
        self.modele.setText(f"{x['modele']} · {x['nom']}" + (f" · {cap}" if cap else ""))
        u = x["usure_pct"]
        self.barre.set(u / 100 if u is not None else None)
        self.usure.setText(f"{F.nombre(u)} %" if u is not None else "—")
        definir_ton(self.usure, "panne" if u is not None and u >= USURE_ALERTE else None)
        tc = x["temperature_c"]
        self.volet.entete.set_resume("d'usure" + (f"  ·  {F.nombre(tc)} °C" if tc is not None else ""), None,
                                     f"{F.nombre(u)} %" if u is not None else "—")
        self.c_temp.set(f"{F.nombre(tc)} °C" if tc is not None else "—", "",
                        "attention" if tc is not None and tc >= 70 else None)
        e = x["erreurs_media"]
        self.c_err.set(F.nombre(e), "", "panne" if e else None)
        hr = x["heures"]
        self.c_heures.set(F.nombre(hr), f"≈ {F.nombre(hr / 24 / 365, 1)} an(s)" if hr else "")
        global_ = {"ok": ("OK", "ok"), "echec": ("ÉCHEC", "panne")}.get(x["etat_global"], ("inconnu", "inconnu"))
        self.l_info.poser([
            ("État SMART global", "verdict du disque lui-même", global_[0], global_[1]),
            ("Écrit depuis sa mise en service", f"{F.nombre(x['ecrit_to'], 1)} To" if x["ecrit_to"] is not None else "—",
             "", None),
            ("Arrêts brutaux", "coupures sans arrêt propre (batterie vide…)", F.nombre(x["arrets_brutaux"]), None),
            ("Réserve de secours", "blocs de rechange restants", f"{F.nombre(x['reserve_pct'])} %"
             if x["reserve_pct"] is not None else "—", None)])
        raisons = " · ".join(x["raisons"])
        autres = f" · {len(d['disques']) - 1} autre(s) disque(s)" if len(d["disques"]) > 1 else ""
        self.pied.setText((raisons + " · " if raisons else "") + f"relevé root {_age(d['age_min'])}{autres}")
        definir_ton(self.pied, None if d["a_jour"] else "attention")


# ---------------------------------------------------------------------------------------------- page
class PageSysteme(Page):
    titre = "Sécurité"
    sous_titre = "Sécurité ssh, mises à jour Debian et santé du disque du serveur"
    _fin = Signal()

    def __init__(self, connexion=None, parent=None, suivi=None):
        super().__init__(parent)
        self.cnx = connexion
        tete = QWidget()                             # 1.6 : simple ligne, plus de carte
        h = QHBoxLayout(tete)
        h.setContentsMargins(14, 0, 12, 4)
        h.setSpacing(12)
        self.info = LabelElide("Lecture seule : rien n'est installé ni lancé depuis Monitoring.")
        self.info.setFont(texte("", 13).font())
        definir_role(self.info, "discret")
        h.addWidget(self.info, 1)
        self.b_actualiser = Bouton("Actualiser", "normal", "rafraichir", petit=True)
        self.b_actualiser.clicked.connect(self.actualiser)
        h.addWidget(self.b_actualiser, 0, Qt.AlignmentFlag.AlignVCenter)
        self.colonne.addWidget(tete)
        self.c_securite = CarteSecurite()
        self.c_majsys = CarteMajsys()
        self.c_disque = CarteDisque()
        from .depliant import Mosaique
        self.grille = Mosaique()
        self.grille.ajouter(self.c_securite, self.c_majsys, self.c_disque)
        self.colonne.addWidget(self.grille)
        self.colonne.addStretch(1)
        self.cartes_quoi = {"securite": self.c_securite, "majsys": self.c_majsys, "disque": self.c_disque}
        self.suivi = suivi if suivi is not None else SuiviSysteme(connexion, self)
        self.suivi.recu.connect(self.poser)
        self.suivi.echec.connect(self.poser_echec)
        self.suivi.fini.connect(self._lecture_finie)
        self._t_visible = QTimer(self)
        self._t_visible.timeout.connect(self.suivi.lire)
        for quoi, d in list(self.suivi.donnees.items()):
            self.poser(quoi, d)

    def cartes(self):
        return self.grille.tuiles()

    def actualiser(self):
        if self.suivi.lire():
            self.b_actualiser.setEnabled(False)
            self.b_actualiser.setText("Lecture…")

    def _lecture_finie(self):
        self.b_actualiser.setEnabled(True)
        self.b_actualiser.setText("Actualiser")

    def poser(self, quoi, d):
        carte = self.cartes_quoi.get(quoi)
        if carte is not None:
            carte.set(d)
        sec = self.suivi.donnees.get("securite") or self.suivi.donnees.get("disque")
        if sec is not None:
            if sec.get("installe"):
                self.info.setText(f"Relevé root installé · dernier passage {_age(sec.get('age_min'))} · lecture seule")
            else:
                self.info.setText(f"Relevé root non installé : {COMMANDE_ROOT} (une fois, sur le serveur)")

    def poser_echec(self, quoi, message):
        carte = self.cartes_quoi.get(quoi)
        if carte is not None:
            carte.erreur(message)

    def showEvent(self, e):
        super().showEvent(e)
        self._t_visible.start(INTERVALLE_VISIBLE_MS)
        if not self.suivi.donnees:
            self.suivi.lire()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t_visible.stop()

    def maj(self, etat):
        super().maj(etat)
