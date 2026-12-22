"""Fichiers d'une release : zip de l'appli, empreinte SHA-256 et update.xml.

    preparer.py PAQUET SORTIE VERSION DOSSIER_VERSIONS PROPRIETAIRE/DEPOT

Nouveautés d'update.xml : lignes « - … » de la section « ## Nouveautés » de DOSSIER_VERSIONS/<version>.md.
"""
import datetime
import hashlib
import os
import sys
import xml.etree.ElementTree as ET
import zipfile


def nouveautes(chemin):
    liste, dedans = [], False
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            if ligne.startswith("## "):
                dedans = ligne[3:].strip() == "Nouveautés"
            elif dedans and ligne.startswith("- "):
                liste.append(ligne[2:].strip())
    return liste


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
    nom = f"Monitoring-{version}.zip"
    archive = os.path.join(sortie, nom)
    compresser(paquet, archive)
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
