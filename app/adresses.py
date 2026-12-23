"""Adresses du serveur (1.6) : tout part de l'adresse du relais réglée sur CE PC (config.json), rien n'est figé dans
le code. Une version publiée sur GitHub (où les adresses du code sont des exemples) marche donc comme une version
construite depuis le partage."""
from urllib.parse import urlsplit

from . import config


def hote(conf=None):
    """Adresse du serveur, sans « http:// » ni port."""
    conf = config.lire() if conf is None else conf
    for url in (conf.get("relais"), config.DEFAUTS["relais"]):
        try:
            h = urlsplit((url or "").strip()).hostname
        except ValueError:
            h = None
        if h:
            return h
    return "localhost"


def racine_partage(conf=None):
    r"""\\serveur\Projet\monitoring"""
    return "\\\\" + hote(conf) + r"\Projet\monitoring"


def relais_json(conf=None):
    return "\\\\" + hote(conf) + r"\Projet\tension_servs\distant\relais.json"


def jeton_devis(conf=None):
    """Fichier du jeton du site de devis, sur le partage (lu seulement au clic : acces_devis.py)."""
    return "\\\\" + hote(conf) + r"\Projet\devis_serv\donnees\token.txt"


def tableau(conf=None):
    return f"http://{hote(conf)}:8489/"
