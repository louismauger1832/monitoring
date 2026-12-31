"""Mise à jour depuis GitHub de Monitoring 3.0 (J7, 31/12/2026) : COPIE de app/maj_github.py de la 2.0 (la 3.0
n'importe jamais app/), même format, mêmes contrôles : la 2.0 et la 3.0 lisent la même release.

Texte d'origine (1.6, demande de Louis du 22/12/2026 : « dans les paramètres on pourra mettre à jour depuis
le repo grâce à un xml ») :

GitHub construit l'appli à chaque étiquette vX.Y et publie Monitoring-X.Y.zip avec update.xml :
    <monitoring><version>1.6</version><date>…</date><fichier url taille sha256/><nouveautes><point>…</point>…
Ici : lire et contrôler ce XML, télécharger le zip (taille et empreinte SHA-256 vérifiées), le décompresser dans
%LOCALAPPDATA%\\Monitoring\\maj\\github\\X.Y. L'installation reste faite par MiseAJour.exe (celui du zip).
Sans Qt, bibliothèque standard seulement, Python 3.9. Rien n'est envoyé à GitHub (aucun nom, aucun jeton).
"""
import hashlib
import http.client
import os
import re
import shutil
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib

DEPOT = "https://github.com/louismauger1832/monitoring"
URL_XML = DEPOT + "/releases/latest/download/update.xml"
PAGE = DEPOT + "/releases"
XML_MAX = 256 * 1024
TAILLE_MAX = 400 * 1024 * 1024
CONTENU_MAX = 1200 * 1024 * 1024
RESEAU = (OSError, http.client.HTTPException)     # une réponse invalide (portail d'un lycée, proxy) n'est pas un OSError
ENTETES = {"User-Agent": "Monitoring", "Cache-Control": "no-cache"}
VERSION_OK = re.compile(r"\d{1,3}\.\d{1,3}")


class ErreurGithub(Exception):
    """Message lisible par Louis."""


def _ouvrir(url, delai):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=ENTETES), timeout=delai)
    except urllib.error.HTTPError as e:
        raise ErreurGithub("Aucune version publiée pour l'instant" if e.code == 404 else
                           f"GitHub répond par une erreur ({e.code})") from e
    except (*RESEAU, ValueError) as e:
        raise ErreurGithub("GitHub injoignable (pas d'Internet ?)") from e
    if url.startswith("https://") and not r.geturl().startswith("https://"):
        r.close()
        raise ErreurGithub("Adresse de téléchargement refusée")
    return r


def analyser(brut, depot=DEPOT):
    """update.xml (octets) → dict contrôlé ; ErreurGithub si quoi que ce soit est anormal."""
    if len(brut) > XML_MAX or b"<!DOCTYPE" in brut.upper() or b"<!ENTITY" in brut.upper():
        raise ErreurGithub("update.xml refusé")
    try:
        r = ET.fromstring(brut)
    except ET.ParseError as e:
        raise ErreurGithub("update.xml illisible") from e
    version = (r.findtext("version") or "").strip()
    f = r.find("fichier")
    if r.tag != "monitoring" or not VERSION_OK.fullmatch(version) or f is None:
        raise ErreurGithub("update.xml incomplet")
    url, sha = f.get("url", ""), f.get("sha256", "").lower()
    try:
        taille = int(f.get("taille", ""))
    except ValueError:
        taille = 0
    if url != f"{depot}/releases/download/v{version}/Monitoring-{version}.zip":
        raise ErreurGithub("Adresse de téléchargement refusée")
    if not re.fullmatch(r"[0-9a-f]{64}", sha) or not 0 < taille <= TAILLE_MAX:
        raise ErreurGithub("update.xml incomplet")
    return {"version": version, "date": (r.findtext("date") or "").strip()[:10], "url": url, "taille": taille,
            "sha256": sha,
            "nouveautes": [" ".join((p.text or "").split())[:400] for p in r.iterfind("nouveautes/point")
                           if (p.text or "").strip()][:20]}


def lire(url=URL_XML, delai=12, depot=DEPOT):
    with _ouvrir(url, delai) as r:
        try:
            brut = r.read(XML_MAX + 1)
        except RESEAU as e:
            raise ErreurGithub("GitHub injoignable (pas d'Internet ?)") from e
    return analyser(brut, depot)


def telecharger(info, dossier, progres=None, delai=30):
    """Télécharge, vérifie et décompresse ; rend le dossier prêt (Monitoring\\ et MiseAJour.exe dedans)."""
    base = os.path.join(dossier, info["version"])
    if complet(base, info["version"]):
        return base
    try:
        os.makedirs(dossier, exist_ok=True)
        libre = shutil.disk_usage(dossier).free
    except OSError as e:
        raise ErreurGithub("Dossier de téléchargement impossible à créer") from e
    if libre < info["taille"] * 5:
        raise ErreurGithub("Pas assez de place sur le disque")
    zip_ = base + ".zip"
    h, lu = hashlib.sha256(), 0
    try:
        with _ouvrir(info["url"], delai) as r, open(zip_, "wb") as f:
            while True:
                bloc = r.read(256 * 1024)
                if not bloc:
                    break
                lu += len(bloc)
                if lu > info["taille"]:
                    break
                h.update(bloc)
                f.write(bloc)
                if progres:
                    progres(lu / info["taille"])
        if lu != info["taille"] or h.hexdigest() != info["sha256"]:
            raise ErreurGithub("Fichier téléchargé incomplet ou modifié : rien n'est installé, réessaie")
        decompresser(zip_, base)
    except RESEAU as e:
        raise ErreurGithub("Téléchargement interrompu") from e
    finally:
        try:
            os.remove(zip_)
        except OSError:
            pass
    if not complet(base, info["version"]):
        raise ErreurGithub("Le zip publié n'est pas complet")
    return base


def decompresser(zip_, base):
    """Dans un dossier d'à côté, renommé seulement à la fin : jamais de dossier à moitié rempli sous son vrai nom."""
    tmp = base + ".part"
    for d in (tmp, base):
        if os.path.isdir(d):
            shutil.rmtree(d)
    try:
        with zipfile.ZipFile(zip_) as z:
            total = 0
            for i in z.infolist():
                nom = i.filename.replace("\\", "/")
                total += i.file_size
                if nom.startswith("/") or ":" in nom or ".." in nom.split("/") or (i.external_attr >> 28) == 0xA or \
                        total > CONTENU_MAX or not (nom == "MiseAJour.exe" or nom.startswith("Monitoring/")):
                    raise ErreurGithub("Contenu du zip refusé")
            z.extractall(tmp)
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError) as e:
        raise ErreurGithub("Le zip publié est abîmé") from e
    os.replace(tmp, base)


def complet(base, version):
    try:
        with open(os.path.join(base, "Monitoring", "version.txt"), encoding="utf-8") as f:
            if f.read().strip() != version:
                return False
    except (OSError, ValueError):
        return False
    return all(os.path.isfile(os.path.join(base, *x)) for x in (("Monitoring", "Monitoring.exe"), ("MiseAJour.exe",)))


def menage(dossier, garder):
    """Retire les téléchargements des versions pour lesquelles garder(version) est faux (déjà installées)."""
    try:
        noms = os.listdir(dossier)
    except OSError:
        return
    for n in noms:
        m = re.fullmatch(r"(\d{1,3}\.\d{1,3})(\.zip|\.part)?", n)
        if not m or (garder(m.group(1)) and not m.group(2)):
            continue
        p = os.path.join(dossier, n)
        try:
            shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
        except OSError:
            pass
