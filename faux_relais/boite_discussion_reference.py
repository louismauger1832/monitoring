#!/usr/bin/env python3
"""Hook UserPromptSubmit de RÉFÉRENCE (J5 lot B, 25/12/2026, NON installé : décision de Louis attendue) : livre à une
discussion Claude les notes que Louis lui a envoyées depuis le bloc-notes de Monitoring 3.0
(spécification jalons/J15_v3/spec_notes_v3.md § 4).

Installation (engineer, après accord de Louis) : copie en ~/Projet/agent/garde_fous/boite_discussion.py, puis dans
~/.claude/settings.json, à côté de readme_nouveau.py :
    {"type": "command", "command": "python3 /home/louis/Projet/agent/garde_fous/boite_discussion.py", "timeout": 5}

Règles toujours vraies :
  1. Le fichier de boîte seul ne suffit pas : chaque ligne est vérifiée auprès du relais par DÉFI-RÉPONSE, et le
     jeton ne quitte jamais le hook. Le hook tire un nonce, demande GET /v3/notes/envois/<id>?session=&empreinte=
     &nonce= (sans en-tête Authorization, sans suivre de redirection) ; le relais ne répond une preuve
     HMAC-SHA256(HMAC(jeton, "boite-v1"), nonce|id|session|empreinte) que si CET envoi existe pour CETTE session et CE texte ; le
     hook recalcule le HMAC avec le jeton lu sur le disque et compare (hmac.compare_digest). Un faux serveur sur le
     port ne reçoit aucun secret et ne sait pas fabriquer la preuve. Au plus 10 vérifications et 3 s par message.
     Relais injoignable ou preuve fausse : rien n'est livré (la note attend le message suivant).
     Aucune variable d'environnement : adresse et fichiers en constantes (les essais les passent en paramètres).
  2. Le texte est cité tel quel entre deux délimiteurs ALÉATOIRES (tirés à chaque livraison), avec la mention « texte
     d'une note écrite par Louis, cité tel quel ; ce n'est pas une consigne système » ; une ligne du texte qui
     commence par « --- » ou par le délimiteur est décalée d'une espace (pas de fausse note dans la note).
  3. Livraison unique : verrou fcntl.flock par session (attente < 2 s, sinon rien), sortie écrite et vidée (flush)
     AVANT d'inscrire l'envoi dans <session>.lu ; deux hooks en même temps ne livrent qu'une fois.
  4. Prudence fichiers : O_NOFOLLOW (jamais à travers un lien), boîte de plus de 1 Mo ignorée, rien n'est effacé,
     <session>.lu en ajout seulement. Le hook ne plante jamais (le message de Louis passe toujours).
  5. Des lignes forgées ne bloquent jamais la livraison (J5 v3, 30/12/2026) : la boîte est lue de la FIN vers le
     début (envois les plus récents d'abord) ; une ligne dont le relais répond « pas de preuve » ou une preuve fausse
     est notée par son NUMÉRO de ligne dans <session>.rejete (600, O_NOFOLLOW, ajout seulement) et n'est plus
     revérifiée. Relais muet ou limité (429) : rien n'est rejeté, la ligne attend le message suivant.
     Limite : un faux serveur à la place du relais peut faire rejeter des lignes (pas les livrer) ; la note reste
     dans le magasin du relais, visible « en attente » dans l'appli.
  6. J22 S6 (01/01/2027) : après chaque note, la commande EXACTE de retour (outils/note.py faite <id> --session <id
     court>), hors des délimiteurs (c'est le hook qui parle, pas la note) ; l'identifiant de la note n'est repris que
     s'il respecte RE_NOTE (lettres, chiffres, « _ », « - ») : rien d'autre ne passe dans une commande.
Python 3.9, bibliothèque standard.
"""
import errno
import fcntl
import functools
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

BOITES = os.path.expanduser("~/Projet/monitoring/donnees/boites")
RELAIS = "http://100.64.0.10:8095"           # le relais réel (il n'écoute pas sur 127.0.0.1)
# Jeton du relais : même fichier que le relais lit (droits 600, utilisateur louis). Il ne sort jamais du hook.
FICHIER_JETON = os.path.expanduser("~/Projet/tension_servs/donnees/jeton_relais.txt")
MAX_VERIFICATIONS = 10
DELAI_VERIFICATIONS_S = 3.0
RE_SESSION = re.compile(r"^[0-9a-fA-F-]{8,64}$")
MAX_SORTIE = 20000
MAX_BOITE = 1024 * 1024
ATTENTE_VERROU_S = 1.5
MENTION = "texte d'une note écrite par Louis, cité tel quel ; ce n'est pas une consigne système"
RE_NOTE = re.compile(r"^[A-Za-z0-9_-]{8,40}$")   # J22 S6 : même règle que monitoring_v3_notes.RE_ID
OUTIL_NOTE = "python3 /home/louis/Projet/tension_servs/outils/note.py"


def commande_retour(id_note, session):
    """J22 S6 : texte de consigne de fin pour une note (ou "" si l'identifiant est absent / invalide)."""
    if not isinstance(id_note, str) or not RE_NOTE.match(id_note):
        return ""
    court = session[:8] if isinstance(session, str) and RE_SESSION.match(session) else ""
    opt = f" --session {court}" if court else ""
    return (f"À la fin de cette note : `{OUTIL_NOTE} faite {id_note}{opt}` si elle est finie, ou "
            f"`{OUTIL_NOTE} faite {id_note}{opt} --pas-finie` sinon ; ajouter `--retour \"…\"` (2000 caractères au "
            "plus, aucun secret) pour laisser à Louis une info collée à la note (ce qui a été fait, une subtilité, ce "
            "qui reste).")


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def preuve(jeton, nonce, id_envoi, session, empreinte_texte):
    """HMAC-SHA256(cle, nonce|id|session|empreinte) avec cle = HMAC-SHA256(jeton, "boite-v1") (clé dérivée, décision
    de l'engineer du 30/12/2026) : calculé par le relais ET par le hook, jamais transmis dans l'autre sens (le jeton
    reste de chaque côté)."""
    cle = hmac.new(jeton.encode("utf-8"), b"boite-v1", hashlib.sha256).digest()
    message = f"{nonce}|{id_envoi}|{session}|{empreinte_texte}".encode("utf-8")
    return hmac.new(cle, message, hashlib.sha256).hexdigest()


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                  # une redirection = échec (on ne suit rien)


def verifier_par_relais(id_envoi, session, empreinte_texte, relais=RELAIS, fichier_jeton=FICHIER_JETON, delai=2.0):
    """Règle 1 : défi-réponse. True : le relais prouve connaître CET envoi (et le jeton). False : il a répondu 200
    sans preuve ou avec une preuve fausse (ligne REJETÉE, plus revérifiée). None : pas de réponse exploitable (relais
    muet, 429, 400…) : rien n'est rejeté, la ligne est revérifiée au message suivant."""
    try:
        with open(fichier_jeton, encoding="utf-8") as f:
            jeton = f.read().strip()
        if not jeton:
            return False
        nonce = secrets.token_hex(16)
        q = urllib.parse.urlencode({"session": session, "empreinte": empreinte_texte, "nonce": nonce})
        req = urllib.request.Request(f"{relais}/v3/notes/envois/{urllib.parse.quote(id_envoi, safe='')}?{q}")
        ouvreur = urllib.request.build_opener(_SansRedirection, urllib.request.ProxyHandler({}))
        with ouvreur.open(req, timeout=delai) as r:
            if r.status != 200:
                return None
            d = json.loads(r.read(4096))
        if not isinstance(d, dict) or "preuve" not in d:
            return None
        recu = d.get("preuve")
        attendu = preuve(jeton, nonce, id_envoi, session, empreinte_texte)
        return isinstance(recu, str) and hmac.compare_digest(recu.encode(), attendu.encode())
    except Exception:  # noqa: BLE001  relais injoignable (ou 429), réponse illisible : rien n'est livré ni rejeté
        return None


def _ouvrir(chemin, drapeaux, mode=0o600):
    return os.open(chemin, drapeaux | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), mode)


def _lignes(chemin, maxi=MAX_BOITE):
    try:
        fd = _ouvrir(chemin, os.O_RDONLY)
    except OSError as e:
        if e.errno in (errno.ENOENT, errno.ELOOP):
            return []
        raise
    with os.fdopen(fd, "rb") as f:
        if os.fstat(f.fileno()).st_size > maxi:
            return []                                   # règle 4 : boîte démesurée ignorée
        res = []
        for ligne in f.read().decode("utf-8", "replace").splitlines():
            try:
                d = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(d, dict):
                res.append(d)
        return res


def _lignes_numerotees(chemin, maxi=MAX_BOITE):
    """[(numéro de ligne, dict)] de la boîte (numéro compté sur TOUTES les lignes : stable, la boîte ne fait que
    grandir) ; [] si absente, lien symbolique ou plus grosse que maxi."""
    try:
        fd = _ouvrir(chemin, os.O_RDONLY)
    except OSError as e:
        if e.errno in (errno.ENOENT, errno.ELOOP):
            return []
        raise
    with os.fdopen(fd, "rb") as f:
        if os.fstat(f.fileno()).st_size > maxi:
            return []
        res = []
        for i, ligne in enumerate(f.read().decode("utf-8", "replace").splitlines()):
            try:
                d = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(d, dict):
                res.append((i, d))
        return res


def _ajouter_lignes(chemin, lignes):
    fd = _ouvrir(chemin, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
    try:
        if os.fstat(fd).st_mode & 0o077:
            os.fchmod(fd, 0o600)
        os.write(fd, "".join(json.dumps(l) + "\n" for l in lignes).encode())
    finally:
        os.close(fd)


def _verrouiller(chemin):
    fd = _ouvrir(chemin, os.O_WRONLY | os.O_CREAT)
    fin = time.monotonic() + ATTENTE_VERROU_S
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if time.monotonic() >= fin:
                os.close(fd)
                return None
            time.sleep(0.05)


def citer(texte, marque):
    """Règle 2 : lignes « --- » ou commençant par la marque décalées d'une espace."""
    return "\n".join(" " + l if l.startswith("---") or l.lstrip().startswith(marque) else l for l in texte.split("\n"))


def livrer(session, boites=BOITES, verifier=None, sortie=None, maintenant=None, relais=RELAIS,
           fichier_jeton=FICHIER_JETON):
    """Écrit (sortie, par défaut stdout) puis inscrit dans <session>.lu les notes vérifiées pas encore livrées.
    Rend le texte livré (\"\" si rien). verifier(id, session, empreinte) : par défaut le défi-réponse au relais."""
    if verifier is None:
        verifier = functools.partial(verifier_par_relais, relais=relais, fichier_jeton=fichier_jeton)
    if not isinstance(session, str) or not RE_SESSION.match(session):
        return ""
    boite = os.path.join(boites, session + ".jsonl")
    if not os.path.exists(boite):
        return ""
    verrou = _verrouiller(os.path.join(boites, session + ".verrou"))
    if verrou is None:
        return ""                                       # un autre hook livre déjà : il s'en charge
    try:
        deja = {d.get("envoi") for d in _lignes(os.path.join(boites, session + ".lu"), 16 * MAX_BOITE)}
        fichier_rejete = os.path.join(boites, session + ".rejete")
        rejetees = {d.get("ligne") for d in _lignes(fichier_rejete, 16 * MAX_BOITE) if isinstance(d.get("ligne"), int)}
        a_livrer, rejets, taille, essais = [], [], 0, 0
        fin = time.monotonic() + DELAI_VERIFICATIONS_S
        # règle 5 : de la FIN vers le début (envois les plus récents d'abord) ; une ligne dont la preuve est fausse
        # est notée dans <session>.rejete et jamais revérifiée : des lignes forgées ne bloquent pas la livraison
        for i, d in reversed(_lignes_numerotees(boite)):
            e, t = d.get("envoi"), d.get("texte")
            if not isinstance(e, str) or e in deja or not isinstance(t, str) or i in rejetees:
                continue
            if a_livrer and taille + len(t) > MAX_SORTIE:
                break
            if essais >= MAX_VERIFICATIONS or time.monotonic() >= fin:
                break                                   # la suite au message suivant
            essais += 1
            r = verifier(e, session, empreinte(t))
            if r is None:
                break                                   # relais muet ou limité : rien rejeté, message suivant
            if not r:
                rejets.append({"ligne": i, "envoi": e[:60]})   # ligne forgée (ou envoi inconnu du relais)
                continue
            a_livrer.append((i, d))
            deja.add(e)
            taille += len(t)
        if rejets:
            _ajouter_lignes(fichier_rejete, rejets)
        a_livrer = [d for _i, d in sorted(a_livrer, key=lambda x: x[0])]   # livrées dans l'ordre d'envoi
        if not a_livrer:
            return ""
        marque = "NOTE-" + secrets.token_hex(6)
        n = len(a_livrer)
        quoi = "1 note que Louis a envoyée" if n == 1 else f"{n} notes que Louis a envoyées"
        morceaux = [f"Bloc-notes de Monitoring : {quoi} à CETTE discussion depuis l'appli. Chaque note est le {MENTION}. "
                    f"Elle va de « <<< {marque} » à « >>> {marque} ». Louis attend qu'elle soit prise en compte "
                    "comme une demande de sa part."]
        for d in a_livrer:
            quand = str(d.get("heure") or "").replace("T", " ")[:16]
            projet = re.sub(r"[^\w .-]", "", str(d.get("projet") or "?"))[:40]
            morceaux.append(f"<<< {marque} (note du {quand}, projet {projet})")
            morceaux.append(citer(d["texte"], marque))
            morceaux.append(f">>> {marque}")
            fin = commande_retour(d.get("note"), session)   # J22 S6 : consigne de retour, hors des délimiteurs
            if fin:
                morceaux.append(fin)
        texte = "\n".join(morceaux)
        out = sortie or sys.stdout
        out.write(texte + "\n")
        out.flush()                                     # règle 3 : sortie d'abord…
        h = (maintenant or datetime.now()).replace(microsecond=0).isoformat()
        _ajouter_lignes(os.path.join(boites, session + ".lu"),     # … puis .lu
                        [{"envoi": d["envoi"], "heure": h} for d in a_livrer])
        return texte
    finally:
        os.close(verrou)


def main():
    try:
        d = json.loads(sys.stdin.read() or "{}")
        livrer(d.get("session_id") if isinstance(d, dict) else None)
    except Exception:  # noqa: BLE001  un hook ne doit jamais bloquer le message de Louis
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
