"""Coffre local des jetons (J8, onglet Admin).

Louis colle lui-même les valeurs (jeton du relais, code admin devis…) : elles vivent SEULEMENT dans le Gestionnaire
d'identification de Windows (keyring, service « Monitoring-coffre »). config.json ne garde que la liste des libellés
(clé « coffre_libelles », texte JSON : config.lire() ne garde que les valeurs texte). Rien ne vient du serveur ni du
relais, rien n'y part.

Chaque entrée a un identifiant fixe (nom d'utilisateur dans keyring) : renommer ne touche pas à la valeur.
Sans keyring utilisable (essais hors Windows) : valeurs gardées en mémoire le temps de la session, et dit à l'écran.
"""
import json
import secrets
from typing import Dict, List, Optional

from . import config

try:
    import keyring  # Windows : Gestionnaire d'identification
except Exception:   # noqa: BLE001
    keyring = None

SERVICE = "Monitoring-coffre"
CLE_CONFIG = "coffre_libelles"
LIBELLES_DEPART = ["Jeton du relais", "Code admin devis", "Jeton devis", "Codes du site familial",
                   "Mot de passe d'application Nextcloud"]
LONGUEUR_MAX = 60


class ErreurCoffre(Exception):
    pass


def nettoyer_libelle(libelle) -> str:
    lib = " ".join(str(libelle or "").split())          # pas de retour à la ligne, espaces simples
    if not lib:
        raise ErreurCoffre("Libellé vide.")
    if len(lib) > LONGUEUR_MAX:
        raise ErreurCoffre(f"Libellé trop long ({LONGUEUR_MAX} caractères au plus).")
    return lib


class Coffre:
    """Liste des libellés (config) + valeurs (keyring). `kr` : module keyring (ou faux keyring des tests)."""

    def __init__(self, conf: dict, kr=None, ecrire=None):
        self.conf = conf
        self.kr = kr if kr is not None else keyring
        self._ecrire = ecrire if ecrire is not None else config.ecrire
        self._memoire: Dict[str, str] = {}
        self.durable = self.kr is not None          # False si keyring a échoué une fois (dit à l'écran)
        self._entrees = self._lire_liste()

    # ---------------------------------------------------------------- liste (config.json)
    def _lire_liste(self) -> List[dict]:
        brut = self.conf.get(CLE_CONFIG)
        if not brut:                                      # premier lancement : libellés proposés, vides
            liste = [{"id": self._nouvel_id(set()), "libelle": lib} for lib in LIBELLES_DEPART]
            return self._dedoublonner(liste)
        try:
            d = json.loads(brut) if isinstance(brut, str) else brut
        except ValueError:
            d = []
        liste = []
        vus = set()
        for e in d if isinstance(d, list) else []:
            if isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("libelle"), str) \
                    and e["id"] and e["id"] not in vus:
                vus.add(e["id"])
                liste.append({"id": e["id"], "libelle": e["libelle"][:LONGUEUR_MAX]})
        return liste

    @staticmethod
    def _dedoublonner(liste):
        ids = set()
        for e in liste:
            while e["id"] in ids:
                e["id"] = "c" + secrets.token_hex(5)
            ids.add(e["id"])
        return liste

    @staticmethod
    def _nouvel_id(existants) -> str:
        while True:
            i = "c" + secrets.token_hex(5)
            if i not in existants:
                return i

    def _enregistrer(self):
        self.conf[CLE_CONFIG] = json.dumps(self._entrees, ensure_ascii=False)
        try:
            self._ecrire(self.conf)
        except OSError as e:
            raise ErreurCoffre(f"Liste non enregistrée dans {config.dossier()} ({e.strerror or e}).")

    def entrees(self) -> List[dict]:
        return [dict(e) for e in self._entrees]

    def libelle(self, ident) -> Optional[str]:
        for e in self._entrees:
            if e["id"] == ident:
                return e["libelle"]
        return None

    def _existe(self, ident):
        if self.libelle(ident) is None:
            raise ErreurCoffre("Entrée inconnue.")

    def ajouter(self, libelle) -> str:
        lib = nettoyer_libelle(libelle)
        if any(e["libelle"].lower() == lib.lower() for e in self._entrees):
            raise ErreurCoffre(f"« {lib} » existe déjà.")
        ident = self._nouvel_id({e["id"] for e in self._entrees})
        self._entrees.append({"id": ident, "libelle": lib})
        self._enregistrer()
        return ident

    def renommer(self, ident, libelle) -> None:
        self._existe(ident)
        lib = nettoyer_libelle(libelle)
        if any(e["libelle"].lower() == lib.lower() and e["id"] != ident for e in self._entrees):
            raise ErreurCoffre(f"« {lib} » existe déjà.")
        for e in self._entrees:
            if e["id"] == ident:
                e["libelle"] = lib
        self._enregistrer()

    def supprimer(self, ident) -> None:
        """Retire le libellé ET la valeur gardée par Windows."""
        self._existe(ident)
        self.effacer_valeur(ident)
        self._entrees = [e for e in self._entrees if e["id"] != ident]
        self._enregistrer()

    def enregistrer_liste(self):
        """Premier lancement : écrit les libellés proposés (sinon ils changeraient d'identifiant à chaque lancement)."""
        if not self.conf.get(CLE_CONFIG):
            self._enregistrer()

    # ---------------------------------------------------------------- valeurs (keyring seulement)
    def definir_valeur(self, ident, valeur) -> bool:
        """True si gardée par Windows, False si seulement pour cette session."""
        self._existe(ident)
        v = str(valeur or "").strip("\r\n")
        if not v.strip():
            raise ErreurCoffre("Valeur vide : rien à garder.")
        self.enregistrer_liste()                          # les identifiants des libellés proposés deviennent fixes
        if self.kr is not None:
            try:
                self.kr.set_password(SERVICE, ident, v)
                self._memoire.pop(ident, None)
                return True
            except Exception:   # noqa: BLE001
                self.durable = False
        self._memoire[ident] = v
        return False

    def lire_valeur(self, ident) -> Optional[str]:
        if ident in self._memoire:
            return self._memoire[ident]
        if self.kr is not None:
            try:
                return self.kr.get_password(SERVICE, ident) or None
            except Exception:   # noqa: BLE001
                return None
        return None

    def a_valeur(self, ident) -> bool:
        return bool(self.lire_valeur(ident))

    def effacer_valeur(self, ident) -> None:
        self._memoire.pop(ident, None)
        if self.kr is not None:
            try:
                self.kr.delete_password(SERVICE, ident)
            except Exception:   # noqa: BLE001  (pas de valeur gardée : rien à faire)
                pass


def masque(valeur: Optional[str]) -> str:
    """Toujours 10 points : la longueur de la valeur ne se devine pas."""
    return "••••••••••" if valeur else ""
