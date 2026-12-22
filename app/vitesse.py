"""Test de vitesse PC → serveur (v0.7, lot 1, choix de Louis « test de vitesse ») : carte de la page Tailscale.

Bouton « Lancer le test » : 5 allers-retours (GET /v2/vitesse?ko=0 : min / moyenne / max en ms), puis un
téléchargement d'essai (256 Ko, puis 4 Mo si le premier a pris moins d'1 s) : débit en Mbit/s. Tout se passe dans un
fil ; le résultat et un petit historique local (30 derniers tests) sont gardés dans %APPDATA%\\Monitoring\\vitesse.json
(rien n'est envoyé ailleurs). Mini-graphe : débits des 12 derniers tests."""
import json
import os
import threading

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import client, config, formats as F, theme
from .widgets import Bouton, Verre, alpha, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
MAX_HISTORIQUE = 30


def chemin_historique():
    return config.dossier() / "vitesse.json"


def lire_historique(chemin=None):
    try:
        with open(chemin or chemin_historique(), encoding="utf-8") as f:
            d = json.load(f)
        return [x for x in d if isinstance(x, dict) and "heure" in x][-MAX_HISTORIQUE:] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def ajouter_historique(resultat, chemin=None):
    chemin = chemin or chemin_historique()
    liste = (lire_historique(chemin) + [resultat])[-MAX_HISTORIQUE:]
    try:
        os.makedirs(os.path.dirname(str(chemin)), exist_ok=True)
        tmp = str(chemin) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(liste, f, ensure_ascii=False)
        os.replace(tmp, chemin)
    except OSError:
        pass
    return liste


class MiniDebits(QWidget):
    """Barres des débits des derniers tests (la dernière en bleu vif)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.valeurs = []
        self.setFixedHeight(54)
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, historique):
        self.valeurs = [h.get("debit_mbit_s") for h in historique[-12:]]
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vals = [v for v in self.valeurs if isinstance(v, (int, float))]
        n = 12
        larg = self.width() / n
        haut = self.height() - 4
        plafond = max(vals) if vals else 1
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            r = QRectF(i * larg + larg * .18, 2, larg * .64, haut)
            p.setBrush(t["piste"])
            p.drawRoundedRect(r, 4, 4)
        decal = n - len(self.valeurs)
        for i, v in enumerate(self.valeurs):
            if not isinstance(v, (int, float)):
                continue
            h = max(4.0, haut * v / plafond)
            r = QRectF((decal + i) * larg + larg * .18, 2 + haut - h, larg * .64, h)
            dernier = i == len(self.valeurs) - 1
            p.setBrush(t["bleu_vif"] if dernier else alpha(t["bleu"], .55))
            p.drawRoundedRect(r, 4, 4)
        p.end()


class CarteVitesse(Verre):
    _fin = Signal(object, str)

    def __init__(self, connexion_fn=None, parent=None, chemin=None):
        super().__init__(parent, padding=(24, 18, 24, 16), survol=False)
        self.connexion_fn = connexion_fn or (lambda: None)
        self.chemin = chemin
        self.en_cours = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        tete = QHBoxLayout()
        tete.addWidget(texte("De ce PC jusqu'au serveur", 13, role="discret"))
        tete.addStretch(1)
        self.bouton = Bouton("Lancer le test", "principal", "eclair", petit=True)
        self.bouton.clicked.connect(self.lancer)
        tete.addWidget(self.bouton)
        v.addLayout(tete)
        corps = QHBoxLayout()
        corps.setSpacing(28)
        self.c_ping = _Bloc("Aller-retour (moyenne)")
        self.c_debit = _Bloc("Débit descendant")
        corps.addWidget(self.c_ping)
        corps.addWidget(self.c_debit)
        droite = QVBoxLayout()
        droite.setSpacing(2)
        droite.addWidget(texte("Derniers tests (débit)", 12, DB, role="discret"))
        self.mini = MiniDebits()
        droite.addWidget(self.mini)
        corps.addLayout(droite, 1)
        v.addLayout(corps)
        self.etat = texte("", 12.5, role="discret", retour=True)
        v.addWidget(self.etat)
        self._fin.connect(self._afficher)
        self.historique = lire_historique(self.chemin)
        from .depliant import rendre_repliable
        rendre_repliable(self, "Test de vitesse", "eclair")
        self._montrer(self.historique[-1] if self.historique else None)

    def lancer(self):
        cnx = self.connexion_fn()
        if self.en_cours or cnx is None or not cnx.relais:
            if cnx is None or not cnx.relais:
                self.etat.setText("Pas de relais configuré.")
            return
        self.en_cours = True
        self.bouton.setEnabled(False)
        self.bouton.setText("Mesure…")
        self.etat.setText("Mesure en cours : 5 allers-retours puis un téléchargement d'essai (quelques secondes).")
        definir_ton(self.etat, None)
        relais, jeton, chemin = cnx.relais, cnx.jeton, self.chemin

        def travail():
            try:
                r = client.mesurer_vitesse(relais, jeton)
                ajouter_historique(r, chemin)
                self._fin.emit(r, "")
            except client.ErreurRelais as e:
                self._fin.emit(None, e.message)
            except Exception as e:  # noqa: BLE001
                self._fin.emit(None, f"Erreur inattendue : {type(e).__name__}")
        threading.Thread(target=travail, daemon=True).start()

    def _afficher(self, r, erreur):
        self.en_cours = False
        self.bouton.setEnabled(True)
        self.bouton.setText("Relancer le test")
        if r is None:
            self.etat.setText("Test impossible : " + erreur)
            definir_ton(self.etat, "panne")
            return
        self.historique = (self.historique + [r])[-MAX_HISTORIQUE:]
        self._montrer(r)

    def _montrer(self, r):
        self.mini.set(self.historique)
        if r is None:
            self.volet.entete.set_resume("pas encore de test  ·  à lancer ici", None, "— Mbit/s")
            self.c_ping.set("—", "pas encore de test")
            self.c_debit.set("—", "")
            self.etat.setText("Mesure le temps de réponse du relais et le débit par Tailscale depuis ce PC.")
            return
        p = r.get("ping_ms") or {}
        moy = p.get("moy")
        self.c_ping.set(f"{F.nombre(moy, 0)} ms" if moy is not None else "—",
                        f"min {F.nombre(p.get('min'), 0)} · max {F.nombre(p.get('max'), 0)} ms",
                        None if moy is None or moy < 150 else ("attention" if moy < 500 else "panne"))
        d = r.get("debit_mbit_s")
        self.volet.entete.set_resume(f"réponse {F.nombre(moy, 0)} ms" if moy is not None else "réponse —", None,
                                     f"{F.nombre(d, 1)} Mbit/s" if d is not None else "—")
        self.c_debit.set(f"{F.nombre(d, 1)} Mbit/s" if d is not None else "—",
                         f"{F.taille((r.get('ko') or 0) * 1024)} en {F.nombre(r.get('duree_s'), 2)} s")
        self.etat.setText(f"Dernier test : {F.date_courte(r.get('heure'))} · {len(self.historique)} test"
                          f"{'s' if len(self.historique) > 1 else ''} gardé{'s' if len(self.historique) > 1 else ''} "
                          "sur ce PC")
        definir_ton(self.etat, None)


class _Bloc(QWidget):
    def __init__(self, titre, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(texte(titre, 12.5, DB, role="discret"))
        self.valeur = texte("—", 26, B, chiffres=True)
        self.sous = texte("", 12, role="tres_discret")
        v.addWidget(self.valeur)
        v.addWidget(self.sous)

    def set(self, valeur, sous="", ton=None):
        self.valeur.setText(valeur)
        self.sous.setText(sous)
        definir_ton(self.valeur, ton)
