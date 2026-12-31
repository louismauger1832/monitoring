"""Monitoring 3.0 : nouvelle base de code (jalon J2, 24/12/2026). Lancement : python -m app3 depuis working/.

VERSION : numéro seul, au format « x.y » quand il est publié (exigé par publier.yml et maj_github.VERSION_OK) ;
Claude le monte en dernier. ETIQUETTE : mot affiché après le numéro (titre de la fenêtre, Réglages), jamais dans le
numéro ; « bêta » pour la 3.0, vide pour la finale (3.1).
"""
VERSION = "3.0"
ETIQUETTE = "bêta"


def numero(version=None):
    """« 3.0-dev » -> « 3.0 » (le numéro sans suffixe de travail)."""
    import re
    m = re.match(r"\s*(\d+(?:\.\d+)*)", VERSION if version is None else (version or ""))
    return m.group(1) if m else (VERSION if version is None else (version or ""))


def nom_version():
    """Ce que Louis lit : « 3.0 bêta »."""
    return (numero() + " " + ETIQUETTE).strip()
