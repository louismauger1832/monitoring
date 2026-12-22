"""Page Journaux : fin du journal d'un service (contrat v2 § 5.3, GET /v2/journal/<service>?n=&source=).

Choix du service (liste blanche du contrat), nombre de lignes, source (fichier du service ou systemd), recherche
(filtre + surlignage), auto-défilement (relit toutes les 5 s et reste en bas), police à chasse fixe, couleurs :
erreurs en rouge, avertissements en orange, «masqué» en violet, codes HTTP. Le masquage des secrets est fait par
le relais : l'appli n'affiche que ce qu'il envoie.
"""
import re
import threading

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QSizePolicy, QVBoxLayout, QWidget

from . import client, formats as F, theme
from .pages import Icone, Page, ligne
from .widgets import (BoutonRond, Flot, Interrupteur, Segments, Verre, alpha, definir_ton, etiquette, melange, texte)

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
NOMBRES = (100, 200, 500, 1000)
RAFRAICHIR_MS = 5000

R_ERREUR = re.compile(r"\b(ERROR|ERREUR|Erreur|erreur|Traceback|CRITICAL|failed|échec|Échec)\b")
R_AVERT = re.compile(r"\b(WARNING|WARN|Attention|attention|lent)\b")
R_MASQUE = re.compile("«masqué»")
R_HEURE = re.compile(r"^(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d|[A-Za-zéû.]{3,5} \d\d \d\d:\d\d:\d\d)")
R_CODE = re.compile(r"\s([1-5]\d\d)(?=\s|$)")


class Coloration(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.recherche = ""

    def _f(self, couleur, gras=False, fond=None):
        f = QTextCharFormat()
        f.setForeground(couleur)
        if gras:
            f.setFontWeight(QFont.Weight.Bold)
        if fond is not None:
            f.setBackground(fond)
        return f

    def highlightBlock(self, ligne_):
        t = theme.courant()
        m = R_HEURE.match(ligne_)
        if m:
            self.setFormat(0, m.end(), self._f(t["tres_discret"]))
        if R_ERREUR.search(ligne_):
            debut = m.end() if m else 0
            self.setFormat(debut, len(ligne_) - debut, self._f(t["rouge"]))
        elif R_AVERT.search(ligne_):
            debut = m.end() if m else 0
            self.setFormat(debut, len(ligne_) - debut, self._f(t["orange"]))
        for c in R_CODE.finditer(ligne_):
            code = int(c.group(1))
            coul = t["vert"] if code < 300 else t["bleu"] if code < 400 else t["orange"] if code < 500 else t["rouge"]
            self.setFormat(c.start(1), 3, self._f(coul, True))
        for c in R_MASQUE.finditer(ligne_):
            self.setFormat(c.start(), c.end() - c.start(), self._f(t["violet_etat"], True,
                                                                     alpha(t["violet_etat"], .14)))
        if self.recherche:
            bas = ligne_.lower()
            i = bas.find(self.recherche)
            while i >= 0:
                self.setFormat(i, len(self.recherche), self._f(t["texte"], True, alpha(t["orange"], .38)))
                i = bas.find(self.recherche, i + len(self.recherche))


class ChoixService(QWidget):
    """Puces cliquables des services de la liste blanche (en flot, passent à la ligne)."""
    choisi = Signal(str)

    def __init__(self, noms, parent=None):
        super().__init__(parent)
        self.flot = Flot(self, 6)
        self.boutons = {}
        for n in noms:
            b = PuceChoix(n)
            b.clicked.connect(lambda _=False, n=n: self.choisir(n))
            self.flot.addWidget(b)
            self.boutons[n] = b
        self.courant = None

    def choisir(self, nom, emettre=True):
        if nom not in self.boutons:
            return
        self.courant = nom
        for n, b in self.boutons.items():
            b.setChecked(n == nom)
        if emettre:
            self.choisi.emit(nom)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self.flot.heightForWidth(w)


from PySide6.QtWidgets import QAbstractButton  # noqa: E402


class PuceChoix(QAbstractButton):
    def __init__(self, nom, parent=None):
        super().__init__(parent)
        self.setText(nom)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(theme.police_mono(12.5))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 26, 30)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        if self.isChecked():
            from PySide6.QtGui import QLinearGradient, QBrush
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#4f6dff"))
            g.setColorAt(1, t["violet"])
            p.setBrush(QBrush(g))
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.setBrush(t["survol"] if self.underMouse() else t["puce"])
            p.setPen(QPen(t["puce_bord"], 1))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(QColor("#ffffff") if self.isChecked() else t["texte"])
        p.setFont(self.font())
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class PageJournaux(Page):
    titre = "Journaux"
    sous_titre = "Fin des journaux des services (secrets masqués par le relais)"
    _recu = Signal(object, str, str, int)

    def __init__(self, connexion, parent=None):
        super().__init__(parent)
        self.cnx = connexion
        self.service = client.JOURNAUX[3]          # orbit : le plus parlant, jamais de nom de client
        self.n = 200
        self.source = None
        self.donnees = None
        self._jeton = 0
        self._en_cours = False
        # barre de choix
        self.c_choix = Verre(padding=(22, 16, 22, 14), survol=False)
        v = QVBoxLayout(self.c_choix)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.addWidget(etiquette("Service"))
        self.choix = ChoixService(client.JOURNAUX)
        self.choix.choisir(self.service, emettre=False)
        self.choix.choisi.connect(self._service_choisi)
        v.addWidget(self.choix)
        h = QHBoxLayout()
        h.setSpacing(12)
        self.seg_n = Segments([str(x) for x in NOMBRES], NOMBRES.index(self.n), 54, 34)
        self.seg_n.setToolTip("Nombre de lignes lues (depuis la fin)")
        self.seg_n.choisi.connect(self._n_choisi)
        self.seg_source = Segments(["Fichier", "systemd"], 0, 78, 34)
        self.seg_source.setToolTip("Fichier du service, ou journal systemd (journalctl --user)")
        self.seg_source.choisi.connect(self._source_choisie)
        self.recherche = QLineEdit()
        self.recherche.setPlaceholderText("Rechercher (filtre les lignes)")
        self.recherche.setFont(theme.police(13.5))
        self.recherche.setClearButtonEnabled(True)
        self.recherche.setMinimumWidth(150)
        self.recherche.textChanged.connect(self._filtrer)
        self.auto = Interrupteur("Défilement auto", True)
        self.auto.toggled.connect(self._auto_change)
        self.b_lire = BoutonRond("rafraichir", 34, "Relire maintenant")
        self.b_lire.clicked.connect(self.charger)
        h.addWidget(self.seg_n)
        h.addWidget(self.seg_source)
        h.addStretch(1)
        v.addLayout(h)
        # testeur 04/12 n° 12 : recherche, défilement auto et relecture sur la 2e ligne (la 1re faisait 630 px :
        # +30 px de trop à 960×640, taille minimale de la fenêtre)
        h2 = QHBoxLayout()
        h2.setSpacing(12)
        h2.addWidget(self.recherche, 1)
        h2.addWidget(self.auto)
        h2.addWidget(self.b_lire)
        v.addLayout(h2)
        self.colonne.addWidget(self.c_choix)
        # texte
        self.c_texte = Verre(padding=(18, 14, 10, 12), survol=False)
        self.c_texte.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        vt = QVBoxLayout(self.c_texte)
        vt.setContentsMargins(0, 0, 0, 0)
        vt.setSpacing(8)
        self.entete = texte("", 13.5, DB)
        self.detail = texte("", 12.5, role="discret", chiffres=True)
        vt.addLayout(ligne(Icone("journal", 18, nue=True), self.entete, None, self.detail, espace=8))
        self.zone = QPlainTextEdit()
        self.zone.setReadOnly(True)
        self.zone.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.zone.setFont(theme.police_mono(12.5))
        self.zone.setMinimumHeight(260)
        self.zone.viewport().setAutoFillBackground(False)
        self.zone.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.coloration = Coloration(self.zone.document())
        vt.addWidget(self.zone, 1)
        self.message = texte("", 13.5, role="discret", retour=True)
        self.message.hide()
        vt.addWidget(self.message)
        self.colonne.addWidget(self.c_texte, 1)
        self._recu.connect(self._afficher)
        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self._tic)
        self.minuteur.start(RAFRAICHIR_MS)

    def cartes(self):
        return [self.c_choix, self.c_texte]

    def showEvent(self, e):
        super().showEvent(e)
        self.charger()

    def _tic(self):
        if self.isVisible() and self.auto.isChecked():
            self.charger(force=False)

    def _service_choisi(self, nom):
        self.service = nom
        self.zone.clear()
        self._lignes_aff = None
        self.donnees = None
        self.charger()

    def _n_choisi(self, i):
        self.n = NOMBRES[i]
        self.charger()

    def _source_choisie(self, i):
        self.source = "systemd" if i == 1 else None
        self.zone.clear()
        self._lignes_aff = None
        self.charger()

    def _auto_change(self, v):
        if v:
            self.charger()

    def charger(self, force=True):
        """force=False (relecture automatique) : rien si une lecture est déjà en route. Un changement de service,
        de nombre ou de source relit toujours : la réponse plus ancienne est ignorée (numéro de demande)."""
        if (self._en_cours and not force) or not self.cnx.relais:
            return
        self._en_cours = True
        self._jeton += 1
        j, service, n, source = self._jeton, self.service, self.n, self.source
        relais, jeton = self.cnx.relais, self.cnx.jeton

        def travail():
            try:
                d = client.lire_journal(relais, jeton, service, n, source)
                self._recu.emit(d, "", "", j)
            except client.ErreurRelais as e:
                self._recu.emit(None, e.genre, e.message, j)
            except Exception as e:  # noqa: BLE001
                self._recu.emit(None, "format", f"Erreur inattendue : {type(e).__name__}", j)

        threading.Thread(target=travail, daemon=True).start()

    def _afficher(self, d, genre, message, j):
        self._en_cours = False
        if j != self._jeton:
            return
        if d is None:
            self.message.setText(("Journal indisponible : " if genre != "hors_ligne" else "") + message)
            definir_ton(self.message, "panne" if genre in ("refus", "introuvable", "http") else "attention")
            self.message.show()
            if self.donnees is None:
                self.zone.clear()
                self._lignes_aff = None
                self.entete.setText(self.service)
                self.detail.setText("")
            return
        self.message.hide()
        if d["service"] != self.service:
            return
        self.donnees = d
        source = d["fichier"] if d["source"] == "fichier" and d["fichier"] else (
            "journal systemd" if d["source"] == "systemd" else (d["source"] or ""))
        self.entete.setText(f"{d['service']}" + (f"  ·  {source}" if source else ""))
        self._filtrer()

    def _avancer(self, ancien, nouveau):
        """Mise à jour par les bords. Vrai si fait (ou rien à faire), faux s'il faut tout réécrire."""
        if ancien == nouveau:
            return True
        if not ancien or not nouveau:
            return False
        from PySide6.QtGui import QTextCursor
        n = len(ancien)
        for k in range(n):                                  # k lignes parties au début
            if ancien[k] == nouveau[0] and ancien[k:] == nouveau[:n - k]:
                break
        else:
            return False
        ajout = nouveau[n - k:]
        doc = self.zone.document()
        if k and ajout:
            # testeur 04/12 n° 13 (n° 14 du rapport) : retirer des lignes au DÉBUT faisait recolorer tout le journal
            # (8001 highlightBlock pour 8 relectures) ; on ajoute à la fin sous un plafond de blocs : Qt retire
            # lui-même les plus anciennes.
            doc.setMaximumBlockCount(len(nouveau))
            c = QTextCursor(doc)
            c.movePosition(QTextCursor.MoveOperation.End)
            c.insertText("\n" + "\n".join(ajout))
            doc.setMaximumBlockCount(0)
            return doc.blockCount() == len(nouveau) or self._reecrire(nouveau)
        c = QTextCursor(doc)
        c.beginEditBlock()
        if k:
            c.movePosition(QTextCursor.MoveOperation.Start)
            c.movePosition(QTextCursor.MoveOperation.NextBlock, QTextCursor.MoveMode.KeepAnchor, k)
            c.removeSelectedText()
        if ajout:
            c.movePosition(QTextCursor.MoveOperation.End)
            c.insertText(("\n" if n - k else "") + "\n".join(ajout))
        c.endEditBlock()
        return True

    def _reecrire(self, lignes):
        self.zone.setPlainText("\n".join(lignes))
        return True

    def _filtrer(self):
        d = self.donnees
        if d is None:
            return
        q = self.recherche.text().strip().lower()
        self.coloration.recherche = q
        lignes = [x for x in d["lignes"] if q in x.lower()] if q else d["lignes"]
        barre = self.zone.verticalScrollBar()
        en_bas = barre.value() >= barre.maximum() - 4
        position = barre.value()
        # 03/12/2026 (testeur : 61-63 ms toutes les 5 s en 1000 lignes) : on ne réécrit plus tout le texte ; si le
        # journal a seulement avancé (lignes du début parties, nouvelles à la fin), on retire / ajoute ces lignes-là.
        ancien = getattr(self, "_lignes_aff", None)
        recherche_changee = q != getattr(self, "_q_aff", None)
        self._q_aff = q
        if ancien is None or recherche_changee or not self._avancer(ancien, lignes):
            if ancien != lignes or recherche_changee:
                self.zone.setPlainText("\n".join(lignes))
        self._lignes_aff = list(lignes)
        if self.auto.isChecked() or en_bas:
            barre.setValue(barre.maximum())
        else:
            barre.setValue(position)
        morceaux = [f"{len(lignes)} ligne" + ("s" if len(lignes) > 1 else "")
                    + (f" sur {len(d['lignes'])}" if q else "")]
        if d["masquees"]:
            morceaux.append(f"{d['masquees']} masquée" + ("s" if d["masquees"] > 1 else ""))
        if d.get("lignes_coupees"):   # B3 : lignes longues coupées à 500 caractères (champ A8)
            n = d["lignes_coupees"]
            morceaux.append(f"{n} ligne{'s' if n > 1 else ''} coupée{'s' if n > 1 else ''} à 500 caractères")
        if d["tronque"]:                # seulement la limite de lecture de 1 Mo (A8)
            morceaux.append("lecture coupée à 1 Mo")
        morceaux.append("lu à " + F.heure(d["heure"]))
        self.detail.setText("  ·  ".join(morceaux))
        self.message.setVisible(False)
        if q and not lignes:
            self.message.setText(f"Aucune ligne ne contient « {self.recherche.text().strip()} ».")
            definir_ton(self.message, None)
            self.message.show()

    def rafraichir_theme(self):
        super().rafraichir_theme()
        self.coloration.rehighlight()
