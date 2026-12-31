"""Onglet Réglages de Monitoring 3.0 (J5 lot B, 24/12/2026) : thème, connexion au relais, alertes, coffre, à propos.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (plan 3.0 § B.10, besoins 14, 21, 23) : choisir pâle / vif ; régler l'adresse et le jeton du relais ; voir et
  régler la forme des alertes (grave = notification Windows, mineur = couleur) ; retrouver le coffre ; savoir
  quelle version tourne et où sont les réglages. Retirés de la 2.0 (besoin 23) : Cloud, mode compact / icône près
  de l'horloge, certificats ; le reste des paramètres 2.0 (fond animé, lueur, formes 3D, résumé du matin…) n'a pas
  d'équivalent en 3.0.
  Ce qui ne doit jamais arriver : le jeton affiché ou pré-rempli ; un réglage qui ne s'applique pas tout de suite ;
  une page qui coûte du processeur au repos.
  Règles toujours vraies :
    1. Le jeton n'est jamais affiché : champ masqué, vidé après « Enregistrer », résumé « jeton enregistré ».
    2. Chaque réglage s'applique au clic et s'écrit dans config.json (reglages.ecrire : seules ses clés changent,
       ce que la 2.0 a écrit reste).
    3. Un seul coffre (Système › Coffre) et un seul calcul des alertes (vue_ensemble.Alertes) : Réglages y renvoie,
       ne les recopie pas.
    4. Au repos, aucun minuteur : l'état de la connexion n'est relu que quand il change (signal), les alertes que
       quand elles changent.
J16 lot A (30/12/2026) : carte « Charge de la batterie » (CarteSeuils) : seuils bas / haut envoyés seulement sur
« Appliquer », par LE suivi de la charge de l'onglet Batterie (page_batterie.SuiviCharge : un geste = un id) ; refus du
relais (400 hors bornes) montré tel quel.
J7 (31/12/2026) : cartes « Mise à jour » et « Retour à la 2.0 » (page_maj.py, état dans mise_a_jour.MiseAJour de la
fenêtre) ; filtrer({"vue": "maj"}) les amène en vue ; quitter la page désarme le retour.
Interface (la même que l'ancienne pages.PageReglages, branchée par la fenêtre) : signaux theme_choisi(str),
connexion_choisie(adresse, jeton) ; montrer_conf(conf).
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontMetrics, QIntValidator, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QFormLayout, QHBoxLayout, QLineEdit, QScrollArea,
                               QVBoxLayout, QWidget)

from . import alertes, nom_version, reglages
from .page_batterie import TexteBorne, bornes_seuils, seuils_de
from .page_blocnotes import poser_actif
from .ui import cartes, theme

ETATS_CONNEXION = {"en_ligne": ("Connecté au relais", "ok_txt"), "hors_ligne": ("Hors ligne", "danger_txt"),
                   "connexion": ("Connexion…", "att_txt"), "attente": ("Connexion…", "att_txt")}


def texte_connexion(etat):
    """(texte, rôle) : « Connecté au relais · dernières données à 23:10:02 » ; jamais le jeton."""
    if etat is None:
        return "État de la connexion inconnu.", "doux"
    t, role = ETATS_CONNEXION.get(etat.connexion, ("Connexion…", "att_txt"))
    if etat.derniere_donnee:
        t += " · dernières données à " + time.strftime("%H:%M:%S", time.localtime(etat.derniere_donnee))
    if etat.connexion == "hors_ligne" and etat.info.get("message"):
        t += " · " + str(etat.info["message"])
    return t, role



class CaseACocher(cartes.GardePolice, QAbstractButton):
    """Vraie case à cocher du thème (J6, D1) : le libellé ne change jamais, seule la case dit l'état (cochée =
    activée). Un double-clic la remet dans son état de départ, et cela SE VOIT (la case), au lieu d'un bouton dont le
    texte change sous la souris. Espace ou clic pour basculer ; anneau de focus au clavier."""

    def __init__(self, texte, parent=None):
        super().__init__(parent)
        self.setText(texte)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        self.setFont(cartes.police_bouton())     # gardée par cartes.GardePolice (C5 v4)
        fm = QFontMetrics(self.font())
        self.setFixedSize(fm.horizontalAdvance(self.text()) + 18 + 10 + 4, max(theme.m("bouton_h"), 24))
        self.update()

    def sizeHint(self):
        return self.size()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vif = theme.est_vif()
        c = 18
        r = QRectF(1.5, (self.height() - c) / 2 + .5, c - 1, c - 1)
        bord = theme.c("accent") if (self.hasFocus() or self.underMouse()) else theme.c("doux")
        if self.isChecked():
            p.setPen(QPen(theme.c("primaire"), 1.2))
            p.setBrush(theme.c("primaire"))
        else:
            p.setPen(QPen(bord, 1.2))
            p.setBrush(theme.c("surface"))
        p.drawRoundedRect(r, 0 if vif else 4, 0 if vif else 4)
        if self.isChecked():
            st = QPen(theme.c("sur_accent"), 2)
            st.setCapStyle(Qt.PenCapStyle.RoundCap)
            st.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(st)
            x, y = r.left(), r.top()
            p.drawPolyline([QPointF(x + 4, y + 9), QPointF(x + 7.5, y + 12.5), QPointF(x + 13.5, y + 5)])
        p.setPen(theme.c("texte") if self.isEnabled() else theme.c("discret"))
        p.setFont(self.font())
        p.drawText(QRectF(c + 10, 0, self.width() - c - 10, self.height()), theme.AL_G, self.text())
        p.end()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

class LigneGravite(QWidget):
    """Pastille · « Grave » · explication."""

    def __init__(self, nom, ton, explication, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(cartes.Pastille(ton), 0, Qt.AlignmentFlag.AlignVCenter)
        n = cartes.Texte(nom, "texte", 13.5, 600)
        n.setFixedWidth(64)
        lay.addWidget(n)
        e = cartes.Texte(explication, "doux", 12.5, 500)
        e.setWordWrap(True)
        lay.addWidget(e, 1)


def lire_seuils(bas_txt, haut_txt):
    """({"bas", "haut"} entiers, None) ou (None, raison) ; les BORNES sont vérifiées par le relais (une seule
    source : charge.valider_seuils), dont le refus est montré tel quel."""
    try:
        return {"bas": int(bas_txt.strip()), "haut": int(haut_txt.strip())}, None
    except ValueError:
        return None, "Entrer deux nombres entiers (en %)."


class CarteSeuils(cartes.Carte):
    """J16 lot A : seuils de la charge automatique (bas, haut), envoyés seulement au clic sur « Appliquer ».

    Règles : (1) les champs ne sont remplis par le relais que tant que Louis ne les a pas touchés (rien ne change
    sous ses doigts) ; (2) « Appliquer » = un geste = un id (page_batterie.SuiviCharge, même client que la carte
    Charge) ; (3) un refus du relais (400 hors bornes) est montré tel quel ; (4) bouton à place et largeur fixes,
    grisé avec la raison en infobulle quand il ne sert à rien ; (5) lu à l'affichage de Réglages seulement."""

    def __init__(self, parent=None):
        super().__init__("Charge de la batterie", "seuils", parent)
        self.suivi = None
        self.touche = False                  # Louis a modifié un champ depuis la dernière lecture
        t = TexteBorne(2, "doux", 12.5)
        t.setText("Coupure au seuil haut, relance au seuil bas ; sous le seuil bas, la prise reste allumée quoi "
                  "qu'on demande.")
        self.corps.addWidget(t)
        ligne = QHBoxLayout()
        ligne.setSpacing(8)
        self.bas, self.haut = QLineEdit(), QLineEdit()
        for nom, champ in (("Bas", self.bas), ("Haut", self.haut)):
            champ.setValidator(QIntValidator(0, 100, champ))
            champ.setMaxLength(3)
            champ.setAlignment(Qt.AlignmentFlag.AlignRight)
            champ.textEdited.connect(self._edite)
            champ.returnPressed.connect(self.appliquer)
            ligne.addWidget(cartes.Texte(nom, "doux", 13, 600))
            ligne.addWidget(champ)
            ligne.addWidget(cartes.Texte("%", "doux", 13, 600))
            ligne.addSpacing(6)
        self.b_appliquer = cartes.Bouton("Appliquer", "primaire")
        self.b_appliquer.clicked.connect(self.appliquer)
        ligne.addWidget(self.b_appliquer)
        ligne.addStretch(1)
        self.corps.addLayout(ligne)
        self.bornes = TexteBorne(1, "doux", 12.5)
        self.corps.addWidget(self.bornes)
        self.message = TexteBorne(2, "doux", 12.5)
        self.corps.addWidget(self.message)
        theme.coller(self, self._largeurs)
        self._largeurs()
        self.maj()

    def _largeurs(self, *_a):
        fm = QFontMetrics(self.bas.font())
        for champ in (self.bas, self.haut):
            champ.setFixedWidth(fm.horizontalAdvance("100") + 28)
        fb = QFontMetrics(self.b_appliquer.font())
        self.b_appliquer.setFixedWidth(max(84, fb.horizontalAdvance("[ Appliquer ]" if theme.est_vif() else
                                                                     "Appliquer") + 30))

    def brancher(self, suivi):
        if suivi is None or suivi is self.suivi:
            return
        self.suivi = suivi
        suivi.change.connect(self.maj)
        suivi.abonner(self, None)            # lu à l'affichage seulement (pas de minuteur dans Réglages)
        self.maj()

    def _edite(self, *_a):
        self.touche = True
        self.maj()

    def appliquer(self):
        s = self.suivi
        seuils, raison = lire_seuils(self.bas.text(), self.haut.text())
        if s is None or raison or self._raison() is not None:
            return
        s.envoyer("seuils", {"seuils": seuils})

    def _raison(self):
        s = self.suivi
        if s is None:
            return "Onglet Batterie absent : seuils indisponibles."
        if not s.en_ligne():
            return "Hors ligne : seuils non modifiables."
        if s.indisponible():
            return s.indisponible()
        if s.donnees is None:
            return "Seuils pas encore lus sur le relais."
        if s.occupe():
            return "Envoi en cours : attendre la réponse du relais."
        seuils, raison = lire_seuils(self.bas.text(), self.haut.text())
        if raison:
            return raison
        if seuils == seuils_de(s.donnees):
            return "Ces seuils sont déjà appliqués."
        return None

    def maj(self):
        s = self.suivi
        d = s.donnees if s is not None else None
        if d is not None:
            if self.touche and lire_seuils(self.bas.text(), self.haut.text())[0] == seuils_de(d):
                self.touche = False          # relu sur le relais : les champs suivent de nouveau la valeur lue
            if not self.touche:
                cour = seuils_de(d)
                for champ, cle in ((self.bas, "bas"), (self.haut, "haut")):
                    if champ.text() != str(cour[cle]):
                        champ.setText(str(cour[cle]))
            bmin, bmax, ecart = bornes_seuils(d)
            self.bornes.setText(f"Bornes du relais : bas {bmin}–{bmax} %, haut ≥ bas + {ecart}.")
        else:
            self.bornes.setText("Bornes du relais : pas encore lues.")
        raison = self._raison()
        bulle = raison or "Envoyer ces seuils au relais (le service de charge les applique au tour suivant)."
        if self.b_appliquer.isEnabled() != (raison is None):
            poser_actif(self.b_appliquer, raison is None, "primaire")      # inactif : neutre, lisible (J6, D11)
        if self.b_appliquer.toolTip() != bulle:
            self.b_appliquer.setToolTip(bulle)
        r = s.resultat if s is not None else None
        if r is not None and r.get("genre") == "seuils":
            self.message.setText(r["texte"])
            self.message.definir_role(r["role"])
        elif d is not None:
            c = seuils_de(d)
            self.message.setText(f"Seuils appliqués : relance à {c['bas']} %, coupure à {c['haut']} %.")
            self.message.definir_role("doux")
        else:
            self.message.setText((s.indisponible() or (s.erreur and f"Lecture impossible : {s.erreur}"))
                                 if s is not None else "")
            self.message.definir_role("doux")


class PageReglages(QWidget):
    theme_choisi = Signal(str)
    connexion_choisie = Signal(str, str)      # adresse, jeton ("" = garder celui enregistré)

    def __init__(self, conf, etat=None, parent=None, suivi_charge=None, maj=None, registre="windows"):
        super().__init__(parent)
        self.conf = conf
        from . import demarrage
        self.registre = demarrage.registre_par_defaut() if registre == "windows" else registre   # J7
        self.etat = etat
        self._alertes = None                  # vue_ensemble.Alertes de la fenêtre (trouvé à l'affichage)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille()
        # J6 (960 × 600) : les cartes demandent plus que la hauteur disponible ; sans défilement, Qt les écrasait et
        # les textes se chevauchaient (Alertes, Coffre). La page défile verticalement, les cartes gardent leur hauteur.
        self.defile = QScrollArea()
        self.defile.setWidgetResizable(True)
        self.defile.setFrameShape(QScrollArea.Shape.NoFrame)
        self.defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.defile.setWidget(g)
        lay.addWidget(self.defile)

        # ---- apparence
        apparence = cartes.Carte("Apparence", "thème")
        ligne = QHBoxLayout()
        # D7 (J6) : LE sous-menu commun (Tab passe par chaque choix, exclusivité tenue par le code)
        self.sous_theme = cartes.SousOnglets((("pale", "Pâle"), ("vif", "Vif (néo-terminal)")),
                                             courant=conf.get("theme") if conf.get("theme") in ("pale", "vif") else "pale")
        self.sous_theme.change.connect(self.theme_choisi.emit)
        self.boutons_theme = self.sous_theme.boutons
        ligne.addWidget(self.sous_theme)
        ligne.addStretch(1)
        apparence.corps.addLayout(ligne)
        t = cartes.Texte("Pâle : verre clair, chiffres en Plus Jakarta Sans. Vif : néo-terminal sombre, JetBrains "
                         "Mono. Le changement s'applique tout de suite.", "doux", 12.5, 500)
        t.setWordWrap(True)
        apparence.corps.addWidget(t)
        # J7 : démarrage avec Windows, la même clé Run que la 2.0 (app3/demarrage.py) ; case à place fixe, texte borné
        self.b_demarrage = CaseACocher("Démarrer avec Windows (fenêtre réduite)")
        self.b_demarrage.clicked.connect(self._basculer_demarrage)
        apparence.corps.addWidget(self.b_demarrage)
        self.t_demarrage = TexteBorne(2, "doux", 12.5)
        apparence.corps.addWidget(self.t_demarrage)

        # ---- connexion
        connexion = cartes.Carte("Connexion au relais")
        self.etat_cnx = cartes.Texte("", "doux", 13, 600)
        self.etat_cnx.setWordWrap(True)
        connexion.corps.addWidget(self.etat_cnx)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        self.adresse = QLineEdit(conf.get("relais", ""))
        self.jeton = QLineEdit()
        self.jeton.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(cartes.Texte("Adresse", "doux"), self.adresse)
        form.addRow(cartes.Texte("Jeton", "doux"), self.jeton)
        connexion.corps.addLayout(form)
        self.resume = cartes.Texte(reglages.resume_connexion(conf), "doux", 12.5, 500)
        connexion.corps.addWidget(self.resume)
        b = cartes.Bouton("Enregistrer et se reconnecter", "primaire")
        b.clicked.connect(self._valider)
        connexion.corps.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)

        # ---- alertes
        c_alertes = cartes.Carte("Alertes", "selon la gravité")
        for _cle, nom, ton, explication in alertes.GRAVITES:
            c_alertes.corps.addWidget(LigneGravite(nom, ton, explication))
        l1 = QHBoxLayout()
        l1.setSpacing(10)
        self.b_notif = CaseACocher("Notifier les alertes graves")
        self.b_notif.clicked.connect(self._basculer_notif)
        l1.addWidget(self.b_notif)
        self.b_essai = cartes.Bouton("Essayer")
        self.b_essai.setToolTip("Montrer une notification d'essai maintenant")
        self.b_essai.clicked.connect(self.essayer)
        l1.addWidget(self.b_essai)
        l1.addStretch(1)
        c_alertes.corps.addLayout(l1)
        self.t_notif = cartes.Texte("", "doux", 12.5, 500)
        self.t_notif.setWordWrap(True)
        c_alertes.corps.addWidget(self.t_notif)
        l2 = QHBoxLayout()
        self.t_en_cours = cartes.Texte("", "doux", 13, 600)
        l2.addWidget(self.t_en_cours, 1)
        self.b_voir = cartes.Bouton("Voir sur la Vue")
        self.b_voir.clicked.connect(lambda: self._aller("vue"))
        l2.addWidget(self.b_voir)
        c_alertes.corps.addLayout(l2)

        # ---- coffre et à propos
        apropos = cartes.Carte("Coffre et à propos")
        t = cartes.Texte("Mots de passe et jetons : un seul coffre, dans Système › Coffre (gardé par Windows, "
                         "jamais en clair).", "doux", 12.5, 500)
        t.setWordWrap(True)
        apropos.corps.addWidget(t)
        b_coffre = cartes.Bouton("Ouvrir le coffre")
        b_coffre.clicked.connect(lambda: self._aller("systeme", {"vue": "coffre"}))
        apropos.corps.addWidget(b_coffre, 0, Qt.AlignmentFlag.AlignLeft)
        apropos.corps.addSpacing(6)
        self.t_version = cartes.Texte(f"Monitoring {nom_version()} · réglages et bloc-notes de ce PC : "
                                      f"{reglages.dossier()}", "doux", 12.5, 500)
        self.t_version.setWordWrap(True)
        self.t_version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        apropos.corps.addWidget(self.t_version)
        b_dossier = cartes.Bouton("Ouvrir le dossier")
        b_dossier.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(reglages.dossier()))))
        apropos.corps.addWidget(b_dossier, 0, Qt.AlignmentFlag.AlignLeft)

        self.seuils = CarteSeuils()            # J16 lot A
        for c in (apparence, connexion, c_alertes, apropos, self.seuils):
            c.corps.addStretch(1)              # contenu en haut de la carte
        # J16 lot A v2 : « Charge » sous Apparence (qui avait de la place), Connexion sur 2 lignes à droite : la page
        # garde la hauteur d'avant J16A (960×700 sans chevauchement, verdict v1)
        # J7 (31/12/2026) : Mise à jour et Retour à la 2.0, côte à côte sous les autres (page_maj.py)
        from .mise_a_jour import MiseAJour
        from .page_maj import CarteMaj, CarteRetour
        self.maj = maj if maj is not None else MiseAJour(self, active=False, demarrer=False)
        self.carte_maj, self.carte_retour = CarteMaj(self.maj), CarteRetour(self.maj)
        for c in (self.carte_maj, self.carte_retour):
            c.corps.addStretch(1)
        self.grille = g
        self.connexion, self.c_alertes, self.apropos, self.apparence = connexion, c_alertes, apropos, apparence
        self.disposition = None
        self._disposer("deux")
        theme.coller(self, lambda *_a: QTimer.singleShot(0, self.verifier_disposition))
        if suivi_charge is not None:
            self.seuils.brancher(suivi_charge)

        if etat is not None:
            etat.connexion_change.connect(self._montrer_connexion)
        self.montrer_conf(conf)
        self._montrer_demarrage()
        self._montrer_connexion()
        self._montrer_notif()

    # ---- disposition (C5 v5). Règle : la page n'est jamais plus large que sa zone visible, et aucun bouton n'est
    # écrasé sous son texte. Deux colonnes quand les deux colonnes tiennent (somme des largeurs minimales des cartes,
    # qui viennent elles-mêmes de leurs boutons), sinon UNE colonne (vif à 960 px : « [ Revenir à la 2.0… ] » et
    # « [ Confirmer le retour ] » côte à côte demandent 468 px pour une colonne de 465). Décidé sur la largeur de la
    # zone moins la barre de défilement, qu'elle soit là ou non : la décision ne dépend pas d'elle (pas d'aller-retour).
    def _colonnes(self):
        return ((self.apparence, self.seuils, self.c_alertes, self.carte_maj),
                (self.connexion, self.apropos, self.carte_retour))

    def _disposer(self, d):
        if d == self.disposition:
            return
        self.disposition = d
        gl = self.grille.grille
        gauche, droite = self._colonnes()
        for w in gauche + droite:
            gl.removeWidget(w)
        for i in range(8):
            gl.setRowStretch(i, 0)
        for i in range(2):
            gl.setColumnStretch(i, 0)
        if d == "deux":
            a = self.grille.ajouter
            a(self.apparence, 0, 0)
            a(self.seuils, 1, 0)
            a(self.connexion, 0, 1, 2, 1)
            a(self.c_alertes, 2, 0)
            a(self.apropos, 2, 1)
            a(self.carte_maj, 3, 0)
            a(self.carte_retour, 3, 1)
            gl.setColumnStretch(0, 1)
            gl.setColumnStretch(1, 1)
            gl.setRowStretch(4, 1)             # cartes à la hauteur de leur contenu, le vide en bas seulement
        else:
            for i, w in enumerate((self.apparence, self.seuils, self.connexion, self.c_alertes, self.apropos,
                                   self.carte_maj, self.carte_retour)):
                self.grille.ajouter(w, i, 0)
            gl.setColumnStretch(0, 1)
            gl.setRowStretch(7, 1)

    def largeur_deux_colonnes(self):
        m = self.grille.grille.contentsMargins()
        gauche, droite = self._colonnes()
        lg = max(c.minimumSizeHint().width() for c in gauche)
        ld = max(c.minimumSizeHint().width() for c in droite)
        return 2 * max(lg, ld) + theme.m("grille_gap") + m.left() + m.right()   # colonnes de même largeur

    def largeur_utile(self):
        return self.defile.width() - self.defile.verticalScrollBar().sizeHint().width()

    def verifier_disposition(self, *_a):
        self._disposer("deux" if self.largeur_utile() >= self.largeur_deux_colonnes() else "une")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.verifier_disposition()

    # ---- liens vers le reste de l'appli (la fenêtre est le cadre : aller / pages)
    def _fenetre(self):
        w = self.window()
        return w if hasattr(w, "pages") and hasattr(w, "aller") else None

    def _aller(self, cle, filtre=None):
        f = self._fenetre()
        if f is None:
            return
        p = f.pages.get(cle)
        if filtre and hasattr(p, "filtrer"):
            p.filtrer(filtre)
        f.aller(cle)

    def _basculer_demarrage(self, oui):
        from . import demarrage
        etat = demarrage.regler(self.registre, oui)
        echec = etat is None or etat != oui
        self._montrer_demarrage(demarrage.actif(self.registre) if etat is None else etat, echec=echec)

    def _montrer_demarrage(self, etat="lire", echec=False):
        """Case = état RELU dans le registre (jamais supposé) ; raison en texte borné si indisponible ou refusé."""
        from . import demarrage
        if etat == "lire":
            etat = demarrage.actif(self.registre)
        self.b_demarrage.setEnabled(self.registre is not None)
        self.b_demarrage.setChecked(bool(etat))
        if self.registre is None:
            t = "Possible seulement dans l'appli installée (Monitoring.exe sous Windows)."
        elif echec:
            t = "Réglage refusé par Windows : rien n'a changé."
        elif etat:
            t = "S'ouvre réduit à chaque ouverture de session (même réglage que la 2.0)."
        else:
            t = "Monitoring ne démarre pas avec Windows."
        self.t_demarrage.setText(t)
        self.t_demarrage.definir_role("danger_txt" if echec else "doux")

    def filtrer(self, filtre):
        """Réglages › Mise à jour : {"vue": "maj"} amène les cartes de mise à jour en vue."""
        if (filtre or {}).get("vue") == "maj":
            self.defile.ensureWidgetVisible(self.carte_retour, 0, 24)      # 24 px : l'ombre du bas aussi
            self.defile.ensureWidgetVisible(self.carte_maj, 0, 24)

    def hideEvent(self, e):
        self.carte_retour.desarmer()            # règle 4 de page_maj : quitter la page désarme le retour
        super().hideEvent(e)

    def _source_alertes(self):
        f = self._fenetre()
        a = getattr(f.pages.get("vue"), "alertes", None) if f is not None else None
        if a is not None and a is not self._alertes:
            self._alertes = a
            a.changees.connect(self._montrer_alertes)
        return self._alertes

    def showEvent(self, e):
        f = self._fenetre()                    # J16 lot A : les seuils passent par LE suivi de la charge (Batterie)
        if f is not None and self.seuils.suivi is None:
            self.seuils.brancher(getattr(f.pages.get("batterie"), "suivi_charge", None))
        super().showEvent(e)
        self.verifier_disposition()
        self._source_alertes()
        self._montrer_alertes()
        self._montrer_connexion()
        self._montrer_demarrage()                 # J7 : la 2.0 a pu changer la clé (relue à chaque affichage)

    # ---- connexion (règle 1)
    def _valider(self):
        jeton = self.jeton.text().strip()
        self.jeton.clear()            # le jeton tapé ne reste pas dans le champ
        self.connexion_choisie.emit(self.adresse.text().strip(), jeton)

    def montrer_conf(self, conf):
        self.resume.setText(reglages.resume_connexion(conf))
        self.jeton.setPlaceholderText("jeton enregistré : laisser vide pour le garder" if conf.get("jeton")
                                      else "coller le jeton du relais")
        voulu = conf.get("theme") if conf.get("theme") in self.boutons_theme else "pale"
        for nom, b in self.boutons_theme.items():   # sans émettre « change » : le thème est déjà celui-là
            b.setChecked(nom == voulu)
        self.sous_theme.courant = voulu

    def _montrer_connexion(self):
        t, role = texte_connexion(self.etat)
        if self.etat_cnx.text() != t:
            self.etat_cnx.setText(t)
        if self.etat_cnx.role != role:
            self.etat_cnx.definir_role(role)

    # ---- alertes (règle 3)
    def _notifieur(self):
        a = self._source_alertes()
        return getattr(a, "notifieur", None)

    def _basculer_notif(self, oui):
        alertes.regler_notif(oui)
        self._montrer_notif()

    def _montrer_notif(self):
        oui = alertes.notif_active()
        self.b_notif.setChecked(oui)
        self.b_essai.setEnabled(oui)
        n = self._notifieur()
        dispo = n.disponible() if n is not None else False
        if not oui:
            t = "Coupée : une alerte grave reste affichée en rouge sur la Vue d'ensemble, sans notification."
        elif dispo:
            t = "Une notification par alerte grave (pas de répétition pendant 10 min). Clic : ouvre la Vue."
        else:
            t = "Ce système n'affiche pas de notification (zone de notification absente) : bandeau rouge seulement."
        if self.t_notif.text() != t:
            self.t_notif.setText(t)

    def essayer(self):
        n = self._notifieur()
        ok = bool(n is not None and hasattr(n, "essayer") and n.essayer())
        self.t_notif.setText("Notification d'essai envoyée." if ok else
                             "Impossible d'afficher une notification sur ce système.")

    def _montrer_alertes(self):
        a = self._alertes
        t, role = alertes.resume(a.liste if a is not None else [])
        if self.t_en_cours.text() != t:
            self.t_en_cours.setText(t)
        if self.t_en_cours.role != role:
            self.t_en_cours.definir_role(role)
        self.b_voir.setEnabled(role != "ok_txt")          # rien ne disparaît sous la souris
        self._montrer_notif()
