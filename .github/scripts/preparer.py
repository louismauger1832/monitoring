"""Fichiers d'une release : zip de l'appli, empreinte SHA-256 et update.xml.

    preparer.py PAQUET SORTIE VERSION DOSSIER_VERSIONS PROPRIETAIRE/DEPOT

Nouveautés d'update.xml : lignes « - … » de la section « ## Nouveautés » de DOSSIER_VERSIONS/<version>.md.
3.0 (31/12/2026) : avant le zip, le paquet est contrôlé avec les règles de l'appli qui va le télécharger (2.0 et 3.0,
maj_github.decompresser et complet) : seulement MiseAJour.exe et Monitoring/…, Monitoring/version.txt = VERSION,
Monitoring.exe et MiseAJour.exe présents ; pour la 3.0 et suivantes, aussi le secours « Revenir a la 2.0.cmd » et sa
copie de MiseAJour.exe. Un paquet que la 2.0 refuserait n'est jamais publié. Format d'update.xml inchangé.
"""
import datetime
import hashlib
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

SECOURS = "Revenir a la 2.0.cmd"
TAILLE_MAX = 400 * 1024 * 1024           # mêmes limites que app/maj_github.py et app3/maj_github.py : un zip plus
CONTENU_MAX = 1200 * 1024 * 1024         # gros (ou plus gros décompressé) serait refusé par l'appli qui le télécharge


def nouveautes(chemin):
    liste, dedans = [], False
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            if ligne.startswith("## "):
                dedans = ligne[3:].strip() == "Nouveautés"
            elif dedans and ligne.startswith("- "):
                liste.append(ligne[2:].strip())
    return liste


def verifier_paquet(paquet, version):
    """Liste des défauts (vide = publiable) ; mêmes règles que maj_github.decompresser / complet de la 2.0."""
    defauts = []
    total = 0
    if not re.fullmatch(r"\d{1,3}\.\d{1,3}", version):
        defauts.append(f"version « {version} » : il faut x.y (la 2.0 refuserait update.xml)")
    for racine, dossiers, fichiers in os.walk(paquet):
        for nom in dossiers:
            if os.path.islink(os.path.join(racine, nom)):
                defauts.append("lien symbolique refusé : " + os.path.relpath(os.path.join(racine, nom), paquet))
        for nom in fichiers:
            chemin = os.path.join(racine, nom)
            rel = os.path.relpath(chemin, paquet).replace("\\", "/")
            if os.path.islink(chemin):
                defauts.append(f"lien symbolique refusé : {rel}")
                continue
            total += os.path.getsize(chemin)
            if not (rel == "MiseAJour.exe" or rel.startswith("Monitoring/")) or ".." in rel.split("/") or ":" in rel:
                defauts.append(f"entrée refusée par l'appli : {rel}")
    try:
        with open(os.path.join(paquet, "Monitoring", "version.txt"), encoding="utf-8") as f:
            lue = f.read().strip()
    except OSError:
        lue = None
    if total > CONTENU_MAX:
        defauts.append(f"contenu de {total // 1048576} Mo : plus que {CONTENU_MAX // 1048576} Mo, refusé par l'appli")
    if lue != version:
        defauts.append(f"Monitoring/version.txt = {lue!r} au lieu de {version!r}")
    attendus = [("Monitoring", "Monitoring.exe"), ("MiseAJour.exe",)]
    if re.fullmatch(r"\d+\.\d+", version) and tuple(int(x) for x in version.split(".")) >= (3, 0):
        attendus += [("Monitoring", "MiseAJour.exe"), ("Monitoring", SECOURS)]
    for a in attendus:
        if not os.path.isfile(os.path.join(paquet, *a)):
            defauts.append("absent : " + "/".join(a))
    return defauts


def compresser(dossier, cible):
    with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for racine, _, fichiers in sorted(os.walk(dossier)):
            for nom in sorted(fichiers):
                chemin = os.path.join(racine, nom)
                z.write(chemin, os.path.relpath(chemin, dossier))


def empreinte(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def principal(paquet, sortie, version, versions, depot):
    points = nouveautes(os.path.join(versions, version + ".md"))
    if not points:
        sys.exit(f"Aucune nouveauté écrite dans versions/{version}.md")
    defauts = verifier_paquet(paquet, version)
    if defauts:
        sys.exit("Paquet refusé :\n  " + "\n  ".join(defauts))
    nom = f"Monitoring-{version}.zip"
    archive = os.path.join(sortie, nom)
    compresser(paquet, archive)
    if os.path.getsize(archive) > TAILLE_MAX:
        taille = os.path.getsize(archive)
        os.remove(archive)                   # rien de publiable ne reste (ni zip, ni .sha256, ni update.xml)
        sys.exit(f"Paquet refusé : zip de {taille // 1048576} Mo, plus que {TAILLE_MAX // 1048576} Mo (refusé par "
                 "l'appli)")
    sha = empreinte(archive)
    with open(archive + ".sha256", "w", encoding="ascii", newline="\n") as f:
        f.write(f"{sha}  {nom}\n")
    x = ET.Element("monitoring")
    ET.SubElement(x, "version").text = version
    ET.SubElement(x, "date").text = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    ET.SubElement(x, "fichier", url=f"https://github.com/{depot}/releases/download/v{version}/{nom}",
                  taille=str(os.path.getsize(archive)), sha256=sha)
    n = ET.SubElement(x, "nouveautes")
    for p in points:
        ET.SubElement(n, "point").text = p
    ET.indent(x)
    ET.ElementTree(x).write(os.path.join(sortie, "update.xml"), encoding="utf-8", xml_declaration=True)
    print(nom, os.path.getsize(archive), sha)


if __name__ == "__main__":
    principal(*sys.argv[1:])
