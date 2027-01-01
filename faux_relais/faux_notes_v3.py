"""Faux relais d'essai du bloc-notes v3 (J5 lot B, 24/12/2026) : routes de `jalons/J15_v3/spec_notes_v3.md`.

    python faux_relais/faux_notes_v3.py --port 8517 --dossier <dossier d'essai> [--txt <COPIE de notes_monitoring.txt>]
                                        [--jeton-fichier <fichier>] [--duree 1800]

Routes (Authorization: Bearer <jeton de TEST>, sinon 401) :
  GET  /v3/notes[?depuis=<rev>]          {"rev", "complet", "notes", "projets", "envoi"}
  POST /v3/notes {"ops": [...]}          {"rev", "resultats"} (400 / 413 sur la demande entière)
  POST /v3/notes/<id>/envoyer {"session"}  {"ok", "envoi", "note", "rev"} ; 400 / 404 / 409 / 503
  GET  /v3/claude                        réponse FACTICE au format de monitoring_v3_claude (3 discussions)
  GET  /v3/notes/envois/<id>?session=&empreinte=&nonce=   {"preuve": HMAC ou null}, SANS jeton dans la demande
                                         (défi-réponse du hook avant de livrer : le jeton ne voyage jamais)
ROUTES D'ESSAI SANS JETON, RÉSERVÉES À CE FAUX RELAIS, À NE JAMAIS RECOPIER DANS LE RELAIS RÉEL :
POST /_notes/mode/<normal|panne|lent> (panne : 503 sur /v3/notes ; lent : 3 s), POST /_notes/lire/<session> (fait
ce que fera le hook : vérifie, lit la boîte et écrit <session>.lu), POST /_notes/retour/<id> {"texte", "session",
"fait"} (J22 : ce que fait l'outil note.py de l'agent : note faite ou pas finie, retour collé à la note).
Le magasin est notes_v3.Magasin (implémentation de référence de la spécification). AUCUNE donnée réelle n'est
écrite : le dossier d'essai et la COPIE du fichier 2.0 sont passés en arguments ; le vrai fichier est refusé.
Chaque processus s'arrête seul au bout de --duree secondes (attente bornée).
"""
import argparse
import gzip
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import notes_v3 as N  # noqa: E402
import boite_discussion_reference as H  # noqa: E402

VRAI_TXT = Path.home() / "Projet" / "READMEBEFOREEACHEXEC" / "Monitoring" / "notes_monitoring.txt"
CORPS_MAX = 256 * 1024
PROJETS = ["monitoring", "Orbit", "site_familial", "devis_serv", "cloud", "cartable", "tension_servs",
           "agentic_workflow"]
SESSIONS = {"5f0c1e2a-1111-4c3b-9a01-000000000001": ("monitoring", "Monitoring 3.0 (engineer)", "au_travail", True),
            "5f0c1e2a-2222-4c3b-9a01-000000000002": ("Orbit", "Orbit · thème Aurore", "au_repos", True),
            "5f0c1e2a-3333-4c3b-9a01-000000000003": ("site_familial", "Famille · messages privés", "fermee", False)}


def reponse_claude():
    """Forme de GET /v3/claude réduite à ce que le bloc-notes lit (projets -> discussions), EXACTEMENT comme le vrai
    relais (monitoring_v3_claude, J5 30/12/2026) : « id » = 8 premiers caractères de l'UUID (contrat J3), « session » =
    UUID complet. Les 3 sessions ont le même début : leur id court est ambigu (409 à l'envoi, comme le relais)."""
    maintenant = datetime.now().replace(microsecond=0)
    projets = {}
    for i, (sid, (p, titre, etat, vivante)) in enumerate(SESSIONS.items()):
        projets.setdefault(p, []).append({
            "id": sid[:8], "session": sid, "titre": titre, "source_titre": "nom donné", "vivante": vivante, "etat": etat,
            "active": vivante, "derniere_activite": (maintenant - timedelta(minutes=3 + 40 * i)).isoformat(),
            "agents": [], "processus": [], "tokens": None})
    return {"disponible": True, "message": "", "heure": maintenant.isoformat(), "totaux": {},
            "projets": [{"nom": p, "discussions": d, "vivantes": sum(1 for x in d if x["vivante"])}
                        for p, d in projets.items()], "autres_processus": [], "lecture": {"partiel": False}}


class Etat(object):
    mode = "normal"


def fabriquer(magasin, jeton, boites):
    class Gestion(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _repondre(self, code, d):
            brut = json.dumps(d, ensure_ascii=False).encode("utf-8")
            entetes = {"Content-Type": "application/json; charset=utf-8"}
            if "gzip" in (self.headers.get("Accept-Encoding") or "") and len(brut) > 512:
                brut = gzip.compress(brut, 6)
                entetes["Content-Encoding"] = "gzip"
            self.send_response(code)
            for k, v in entetes.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(brut)))
            self.end_headers()
            self.wfile.write(brut)

        def _autorise(self):
            if self.headers.get("Authorization", "") != f"Bearer {jeton}":
                self._repondre(401, {"erreur": "Jeton absent ou faux"})
                return False
            return True

        def _corps(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > CORPS_MAX:
                self._repondre(413, {"erreur": f"Demande trop longue ({CORPS_MAX // 1024} Ko au plus)"})
                self.close_connection = True
                return None
            try:
                return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except (UnicodeDecodeError, ValueError):
                self._repondre(400, {"erreur": "Demande illisible (JSON UTF-8 attendu)"})
                return None

        def _appareil(self):
            return self.headers.get("X-Monitoring-Appareil") or self.client_address[0]

        def _mode(self):
            if Etat.mode == "panne":
                self._repondre(503, {"erreur": "Bloc-notes indisponible (essai)"})
                return False
            if Etat.mode == "lent":
                time.sleep(3)
            return True

        def do_GET(self):
            chemin, _, requete = self.path.partition("?")
            if chemin.startswith("/v3/notes/envois/"):       # défi-réponse : pas de jeton demandé ni renvoyé
                q = dict(urllib.parse.parse_qsl(requete))
                p = magasin.preuve_envoi(urllib.parse.unquote(chemin.rsplit("/", 1)[1]), q.get("session"),
                                         q.get("empreinte"), q.get("nonce"), jeton)
                return self._repondre(200, {"preuve": p})
            if not self._autorise():
                return
            if chemin == "/v3/claude":
                return self._repondre(200, reponse_claude())
            if chemin == "/v3/notes":
                if not self._mode():
                    return
                m = re.search(r"(?:^|&)depuis=(-?\d+)", requete)
                return self._repondre(200, magasin.lire(int(m.group(1)) if m else None))
            return self._repondre(404, {"erreur": "Route inconnue"})

        def do_POST(self):
            chemin = self.path.partition("?")[0]
            if chemin.startswith("/_notes/mode/"):
                Etat.mode = chemin.rsplit("/", 1)[1]
                return self._repondre(200, {"ok": True, "mode": Etat.mode})
            if chemin.startswith("/_notes/lire/"):
                session = chemin.rsplit("/", 1)[1]
                texte = H.livrer(session, boites, verifier=lambda e, s_, h: magasin.envoi_valide(e, s_, h))
                return self._repondre(200, {"ok": True, "contexte": texte})
            if chemin.startswith("/_notes/retour/"):     # J22 : ce que fait l'outil note.py de l'agent
                corps = self._corps()
                if not isinstance(corps, dict):
                    return None if corps is None else self._repondre(400, {"erreur": "Objet JSON attendu"})
                try:
                    n = magasin.retour_agent(chemin.rsplit("/", 1)[1], corps.get("texte"), corps.get("session", ""),
                                             corps.get("fait", True) is not False)
                except N.ErreurNote as e:
                    return self._repondre(e.code, {"erreur": e.message})
                return self._repondre(200, {"ok": True, "note": n})
            if not self._autorise():
                return
            if chemin == "/v3/notes" or re.match(r"^/v3/notes/[^/]+/envoyer$", chemin):
                if not self._mode():
                    return
                corps = self._corps()
                if corps is None:
                    return
                if not isinstance(corps, dict):
                    return self._repondre(400, {"erreur": "Objet JSON attendu"})
                try:
                    if chemin == "/v3/notes":
                        return self._repondre(200, magasin.appliquer(corps.get("ops"), self._appareil()))
                    nid = chemin.split("/")[3]
                    connues = {sid: v[1] for sid, v in SESSIONS.items()}
                    session = corps.get("session")
                    courts = {}
                    for sid in SESSIONS:
                        courts.setdefault(sid[:8], []).append(sid)
                    if isinstance(session, str) and session not in connues and session in courts:   # comme relais.py
                        if len(courts[session]) > 1:
                            return self._repondre(409, {"erreur": "Deux discussions ont ce même début d'identifiant"})
                        session = courts[session][0]
                    return self._repondre(200, magasin.envoyer(nid, session, corps.get("titre", ""),
                                                               self._appareil(), connues, corps.get("envoi")))
                except N.ErreurNote as e:
                    return self._repondre(e.code, {"erreur": e.message})
            return self._repondre(404, {"erreur": "Route inconnue"})

    return Gestion


def demarrer(port, dossier, txt=None, jeton="jeton-de-test", hote="127.0.0.1"):
    dossier = Path(dossier)
    if txt is not None and Path(txt).resolve() == VRAI_TXT.resolve():
        raise SystemExit("refus : jamais le vrai notes_monitoring.txt (passer une COPIE)")
    dossier.mkdir(parents=True, exist_ok=True)
    boites = dossier / "boites"
    magasin = N.Magasin(dossier / "notes.json", txt=txt, boites=boites, projets=PROJETS)
    serveur = ThreadingHTTPServer((hote, port), fabriquer(magasin, jeton, str(boites)))
    serveur.daemon_threads = True
    serveur.magasin = magasin
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8517)
    p.add_argument("--dossier", required=True)
    p.add_argument("--txt")
    p.add_argument("--jeton-fichier")
    p.add_argument("--duree", type=float, default=1800)
    a = p.parse_args()
    if not 8515 <= a.port <= 8519:
        raise SystemExit("ports d'essai du lot B : 8515 à 8519")
    jeton = Path(a.jeton_fichier).read_text(encoding="utf-8").strip() if a.jeton_fichier else "jeton-de-test"
    s = demarrer(a.port, a.dossier, a.txt, jeton)
    print(json.dumps({"url": f"http://127.0.0.1:{a.port}", "notes": len(s.magasin.notes)}), flush=True)
    try:
        time.sleep(a.duree)
    finally:
        s.shutdown()


if __name__ == "__main__":
    main()
