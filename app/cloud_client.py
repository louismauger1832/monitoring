"""Client WebDAV du Nextcloud de Louis (J3) : lister, télécharger, envoyer, créer un dossier. Bibliothèque standard.

Adresse : <cloud>/remote.php/dav/files/<utilisateur>/<chemin>, authentification Basic avec un MOT DE PASSE
D'APPLICATION Nextcloud (Paramètres → Sécurité), gardé par le Gestionnaire d'identification de Windows (keyring,
service « Monitoring-cloud ») ; jamais dans config.json. Sans keyring : gardé en mémoire le temps de la session.
"""
import base64
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Optional   # 03/12/2026 : pas de « int | None » (Python 3.9 sur le PC de Louis)
from email.utils import parsedate_to_datetime

SERVICE_KEYRING = "Monitoring-cloud"
DELAI = 20
BLOC = 256 * 1024
_memoire = {}

try:
    import keyring  # Windows : Gestionnaire d'identification
except Exception:   # noqa: BLE001
    keyring = None


class ErreurCloud(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


@dataclass
class Element:
    nom: str
    chemin: str          # chemin relatif à la racine de l'utilisateur, sans « / » au début ; dossier : finit par /
    dossier: bool
    taille: Optional[int]
    modifie: object      # datetime ou None
    type_mime: str = ""


# ---------------------------------------------------------------------------- mot de passe d'application
def lire_mot_de_passe(utilisateur):
    if keyring is not None:
        try:
            v = keyring.get_password(SERVICE_KEYRING, utilisateur)
            if v:
                return v
        except Exception:   # noqa: BLE001
            pass
    return _memoire.get(utilisateur)


def garder_mot_de_passe(utilisateur, mdp):
    """True si gardé durablement (keyring), False si seulement pour cette session."""
    _memoire[utilisateur] = mdp
    if keyring is not None:
        try:
            keyring.set_password(SERVICE_KEYRING, utilisateur, mdp)
            return True
        except Exception:   # noqa: BLE001
            pass
    return False


def oublier_mot_de_passe(utilisateur):
    _memoire.pop(utilisateur, None)
    if keyring is not None:
        try:
            keyring.delete_password(SERVICE_KEYRING, utilisateur)
        except Exception:   # noqa: BLE001
            pass


# ---------------------------------------------------------------------------- client
class Cloud:
    def __init__(self, adresse, utilisateur, mot_de_passe, contexte_ssl=None):
        adresse = (adresse or "").strip().rstrip("/")
        if adresse and "://" not in adresse:
            adresse = "https://" + adresse
        self.adresse = adresse
        self.utilisateur = utilisateur
        self.racine = f"{adresse}/remote.php/dav/files/{urllib.parse.quote(utilisateur)}/"
        self._auth = "Basic " + base64.b64encode(f"{utilisateur}:{mot_de_passe}".encode()).decode()
        self._ssl = contexte_ssl

    # -- outils
    def url(self, chemin):
        return self.racine + urllib.parse.quote(chemin.lstrip("/"))

    def _requete(self, methode, chemin, corps=None, entetes=None, delai=DELAI):
        r = urllib.request.Request(self.url(chemin), data=corps, method=methode)
        r.add_header("Authorization", self._auth)
        r.add_header("User-Agent", "Monitoring")
        for k, v in (entetes or {}).items():
            r.add_header(k, v)
        try:
            return urllib.request.urlopen(r, timeout=delai, context=self._ssl)
        except urllib.error.HTTPError as e:
            raise ErreurCloud(_message_http(e.code), e.code) from None
        except (urllib.error.URLError, OSError, ssl.SSLError) as e:
            raise ErreurCloud("Cloud injoignable (Tailscale allumé ? adresse juste ?) : "
                              f"{getattr(e, 'reason', e)}") from None

    # -- opérations
    def tester(self):
        self.lister("")

    def lister(self, chemin):
        """Contenu d'un dossier (dossiers d'abord, puis noms)."""
        corps = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/>'
                 b'<d:getcontentlength/><d:getlastmodified/><d:getcontenttype/></d:prop></d:propfind>')
        with self._requete("PROPFIND", chemin, corps, {"Depth": "1", "Content-Type": "application/xml"}) as rep:
            xml = rep.read()
        elements = analyser_propfind(xml, self.racine, chemin)
        return sorted(elements, key=lambda e: (not e.dossier, e.nom.lower()))

    def telecharger(self, chemin, destination, progression=None, annule=None):
        """Écrit le fichier dans destination (.part puis renommage) ; progression(fait, total)."""
        tmp = destination + ".part"
        with self._requete("GET", chemin, delai=60) as rep, open(tmp, "wb") as f:
            total = int(rep.headers.get("Content-Length") or 0) or None
            fait = 0
            while True:
                if annule and annule():
                    break
                bloc = rep.read(BLOC)
                if not bloc:
                    break
                f.write(bloc)
                fait += len(bloc)
                if progression:
                    progression(fait, total)
        if annule and annule():
            os.remove(tmp)
            raise ErreurCloud("Téléchargement annulé")
        os.replace(tmp, destination)
        return destination

    def envoyer(self, source, chemin, progression=None, annule=None):
        """Envoie un fichier local (PUT, lu par blocs)."""
        total = os.path.getsize(source)

        class Lecteur:
            def __init__(self):
                self.f = open(source, "rb")
                self.fait = 0

            def read(self, n=-1):
                if annule and annule():
                    raise ErreurCloud("Envoi annulé")
                b = self.f.read(BLOC if n is None or n < 0 else min(n, BLOC))
                self.fait += len(b)
                if progression:
                    progression(self.fait, total)
                return b

            def __len__(self):
                return total

        lecteur = Lecteur()
        try:
            r = urllib.request.Request(self.url(chemin), data=lecteur, method="PUT")
            r.add_header("Authorization", self._auth)
            r.add_header("User-Agent", "Monitoring")
            r.add_header("Content-Length", str(total))
            r.add_header("Content-Type", "application/octet-stream")
            try:
                urllib.request.urlopen(r, timeout=120, context=self._ssl).close()
            except urllib.error.HTTPError as e:
                raise ErreurCloud(_message_http(e.code), e.code) from None
            except (urllib.error.URLError, OSError, ssl.SSLError) as e:
                raise ErreurCloud(f"Cloud injoignable : {getattr(e, 'reason', e)}") from None
        finally:
            lecteur.f.close()

    def creer_dossier(self, chemin):
        self._requete("MKCOL", chemin.rstrip("/") + "/").close()


def _message_http(code):
    return {401: "Mot de passe d'application refusé (ou utilisateur faux)",
            403: "Accès refusé par le cloud",
            404: "Introuvable sur le cloud",
            405: "Existe déjà",
            409: "Le dossier parent n'existe pas",
            423: "Fichier verrouillé sur le cloud",
            507: "Plus de place sur le cloud"}.get(code, f"Erreur du cloud (HTTP {code})")


def analyser_propfind(xml, racine, chemin_demande):
    ns = {"d": "DAV:"}
    try:
        arbre = ET.fromstring(xml)
    except ET.ParseError:
        raise ErreurCloud("Réponse du cloud illisible") from None
    base = urllib.parse.urlparse(racine).path
    demande = chemin_demande.strip("/")
    sortie = []
    for rep in arbre.findall("d:response", ns):
        href = urllib.parse.unquote(rep.findtext("d:href", "", ns))
        rel = href[len(base):] if href.startswith(base) else href.lstrip("/")
        if rel.strip("/") == demande:
            continue                                   # le dossier lui-même
        prop = rep.find("d:propstat/d:prop", ns)
        if prop is None:
            continue
        dossier = prop.find("d:resourcetype/d:collection", ns) is not None
        taille = prop.findtext("d:getcontentlength", None, ns)
        date = prop.findtext("d:getlastmodified", None, ns)
        try:
            modifie = parsedate_to_datetime(date).astimezone() if date else None
        except (TypeError, ValueError):
            modifie = None
        nom = rel.rstrip("/").split("/")[-1]
        sortie.append(Element(nom=nom, chemin=rel.strip("/") + ("/" if dossier else ""), dossier=dossier,
                              taille=int(taille) if taille and taille.isdigit() else None, modifie=modifie,
                              type_mime=prop.findtext("d:getcontenttype", "", ns) or ""))
    return sortie
