"""Raccourci clavier global Ctrl+Alt+M (J8, lot 3 ; option des Paramètres, décochée par défaut).

Windows seulement : RegisterHotKey (sans fenêtre : le message WM_HOTKEY arrive dans la file du fil de l'interface)
+ filtre d'événements natifs de Qt. Ailleurs, la case des Paramètres est grisée (« Windows seulement »).
L'action montre la fenêtre si elle est cachée / en arrière-plan, et la range si elle est déjà devant.
"""
import os
import time

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
WM_HOTKEY = 0x0312
VK_M = 0x4D
ID_RACCOURCI = 0x4D4D            # identifiant propre à l'appli (0x0000-0xBFFF)
LIBELLE = "Ctrl+Alt+M"
# Qt 6 : les messages de la file du fil (hwnd nul) passent par « windows_dispatcher_MSG », ceux des fenêtres par
# « windows_generic_MSG » : on écoute les deux, avec un anti-rebond (un même appui ne bascule qu'une fois).
TYPES = (b"windows_generic_MSG", b"windows_dispatcher_MSG")


def disponible():
    return os.name == "nt"


class Raccourci(QAbstractNativeEventFilter):
    def __init__(self, action):
        super().__init__()
        self.action = action
        self.actif = False
        self._dernier = 0.0
        self.erreur = ""

    def activer(self):
        """Vrai si le raccourci est pris (faux hors Windows, ou si une autre appli a déjà Ctrl+Alt+M)."""
        if self.actif or not disponible():
            return self.actif
        try:
            import ctypes
            ok = ctypes.windll.user32.RegisterHotKey(None, ID_RACCOURCI, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_M)
        except Exception as e:  # noqa: BLE001
            self.erreur = f"{type(e).__name__}"
            return False
        if not ok:
            self.erreur = f"{LIBELLE} est déjà pris par une autre appli."
            return False
        QCoreApplication.instance().installNativeEventFilter(self)
        self.actif = True
        self.erreur = ""
        return True

    def desactiver(self):
        if not self.actif:
            return
        try:
            import ctypes
            ctypes.windll.user32.UnregisterHotKey(None, ID_RACCOURCI)
        except Exception:  # noqa: BLE001
            pass
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self)
        self.actif = False

    def declencher(self):
        """Un appui (anti-rebond 300 ms) : l'action est lancée hors du filtre natif."""
        maintenant = time.monotonic()
        if maintenant - self._dernier < 0.3:
            return False
        self._dernier = maintenant
        QTimer.singleShot(0, self.action)
        return True

    def nativeEventFilter(self, type_evt, message):
        try:
            t = bytes(type_evt.data()) if hasattr(type_evt, "data") else bytes(type_evt)
            if t in TYPES and message:
                import ctypes.wintypes
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == ID_RACCOURCI:
                    self.declencher()
                    return True, 0
        except Exception:  # noqa: BLE001  jamais d'exception dans la boucle d'événements
            pass
        return False, 0


def basculer_fenetre(f):
    """Montre la fenêtre (cachée, réduite ou derrière) ; la range si elle est déjà devant."""
    if f.isVisible() and not f.isMinimized() and f.isActiveWindow():
        zn = getattr(f, "zone_notif", None)
        if zn is not None and zn.tray is not None:
            f.hide()                                     # rangée près de l'horloge
        else:
            f.showMinimized()                            # pas d'icône : on réduit (sinon l'appli serait introuvable)
        return "cachee"
    prep = getattr(f, "preparer_apparition", None)
    if prep is not None:
        prep()                                           # 1re apparition après un lancement --cache : sans gris
    f.showNormal()
    f.raise_()
    f.activateWindow()
    return "montree"
