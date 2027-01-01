"""Faux serveur ssh d'ESSAI du terminal 3.0 (J5 lot T) : paramiko.ServerInterface sur 127.0.0.1, ports 8510-8514.

JAMAIS le vrai serveur ni le vrai compte : compte d'essai COMPTE, clé cliente d'essai générée en mémoire (écrite dans
un dossier jetable par le test), mot de passe d'essai MDP_ESSAI (pas un vrai), clé d'hôte générée à chaque lancement.
Repris de tests_appli/faux_ssh.py (2.0), avec en plus :
  - compte des keepalive (« keepalive@openssh.com ») et heure du dernier paquet reçu ;
  - coupure_s : comme une box / un NAT, coupe une connexion qui ne reçoit RIEN pendant coupure_s secondes ;
  - muet : le serveur ne répond plus aux keepalive (réseau muet, la connexion TCP reste) ;
  - couper() : coupe brutalement toutes les connexions (panne réseau vue du client) ;
  - tmux=True : imite tmux : « command -v tmux » ; « tmux new-session -A -s NOM [\\; set-option -q @x V] » qui
    rejoue la session au rattachement et garde une commande « occupe » en cours ; « has-session », « list-sessions »
    (nom, création, clients attachés, @nom, @pc, commande en cours), « set-option -t NOM -q @nom V »,
    « kill-session -t NOM ». Sans tmux=True : tmux absent.
Commandes du shell :
  ansi     démo de rendu (16 couleurs, vives, 256, 24 bits, gras / italique / souligné / inverse, cadres, curseur placé)
  taille   taille du pty vue par le serveur        beaucoup  400 lignes (historique)
  tard     écrit « ARRIVÉ EN RETARD » 1,5 s après   occupe    commande qui tourne (pas d'invite) jusqu'à Ctrl+C
  plein    écran alternatif, « quitter » le referme   exit      ferme la session (code 0)
  yes      « y » sans fin (comme yes) jusqu'à Ctrl+C, puis « FIN_YES » et l'invite
  cat10    10 Mo de lignes colorées avec accents, puis « FIN_CAT » et l'invite (Ctrl+C l'arrête aussi)
"""
import io
import socket
import threading
import time

import paramiko

COMPTE = "essai"
MDP_ESSAI = "essai-pas-un-vrai-mdp"
PORTS = (8510, 8511, 8512, 8513, 8514)
INVITE = "\x1b[1;32messai@faux\x1b[0m:\x1b[1;34m~\x1b[0m$ "


def cle_essai():
    """Clé Ed25519 d'essai (cryptography -> paramiko)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    pem = ed25519.Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()).decode()
    return paramiko.Ed25519Key.from_private_key(io.StringIO(pem)), pem


def demo_ansi(cols=100):
    e = "\x1b["
    l = []
    l.append(f"{e}1mRendu ANSI du terminal Monitoring 3.0{e}0m  {e}2m(serveur d'essai){e}0m")
    l.append(" ".join(f"{e}{30 + i}m{n}{e}0m" for i, n in enumerate(
        ["noir", "rouge", "vert", "jaune", "bleu", "magenta", "cyan", "blanc"])))
    l.append(" ".join(f"{e}{90 + i}m{n}{e}0m" for i, n in enumerate(
        ["noir+", "rouge+", "vert+", "jaune+", "bleu+", "magenta+", "cyan+", "blanc+"])))
    l.append("".join(f"{e}48;5;{16 + i * 6}m  " for i in range(36)) + f"{e}0m  256 couleurs")
    l.append("".join(f"{e}48;2;{int(255 * i / 47)};{90};{int(255 - 255 * i / 47)}m " for i in range(48)) +
             f"{e}0m  24 bits")
    l.append(f"{e}1mgras{e}0m {e}3mitalique{e}0m {e}4msouligné{e}0m {e}7m inverse {e}0m {e}9mbarré{e}0m "
             f"{e}1;31mERREUR{e}0m {e}33mattention{e}0m {e}32m✔ fait{e}0m {e}44;97m fond bleu {e}0m")
    l.append("")
    l.append(f"{e}38;5;208m✻{e}0m {e}1mClaude Code{e}0m  {e}2m/rc · discussion « Monitoring »{e}0m")
    l.append(f"{e}38;5;245m╭" + "─" * 58 + f"╮{e}0m")
    l.append(f"{e}38;5;245m│{e}0m {e}1m>{e}0m Lance les tests du lot T" + " " * 31 + f"{e}38;5;245m│{e}0m")
    l.append(f"{e}38;5;245m╰" + "─" * 58 + f"╯{e}0m")
    l.append(f"  {e}2m? pour les raccourcis{e}0m" + " " * 20 + f"{e}36m● 3 onglets{e}0m")
    txt = "\r\n".join(l) + "\r\n"
    # curseur placé : écrit à droite de la 1re ligne, puis revient
    txt += f"{e}s{e}1;{max(60, cols - 22)}H{e}30;43m CURSEUR PLACÉ {e}0m{e}u"
    return txt


class _Serveur(paramiko.ServerInterface):
    def __init__(self, etat):
        self.etat = etat
        self.evt = threading.Event()
        self.demandes = {}                # id du canal -> None (shell) | commande (exec)

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def get_allowed_auths(self, username):
        return "publickey,password"

    def check_auth_none(self, username):
        return paramiko.AUTH_FAILED

    def check_auth_password(self, username, password):
        self.etat["essais_mdp"].append(password == MDP_ESSAI)
        return paramiko.AUTH_SUCCESSFUL if username == COMPTE and password == MDP_ESSAI else paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        cle = self.etat.get("cle_client")
        if username == COMPTE and cle is not None and key.asbytes() == cle.asbytes():
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_global_request(self, kind, msg):
        fin = time.monotonic() + 3600
        while self.etat["muet"] and not self.etat["arret"].is_set() and time.monotonic() < fin:
            time.sleep(0.05)              # réseau muet : aucune réponse (le fil du transport est bloqué, borné)
        self.etat["keepalives"].append((time.monotonic(), kind))
        self.etat["dernier_paquet"] = time.monotonic()
        return False                      # comme OpenSSH : « non » (mais une réponse)

    def check_channel_pty_request(self, channel, term, width, height, pixelwidth, pixelheight, modes):
        self.etat["pty"].append((term, width, height))
        return True

    def check_channel_window_change_request(self, channel, width, height, pixelwidth, pixelheight):
        self.etat["tailles"].append((width, height))
        return True

    def check_channel_shell_request(self, channel):
        self.demandes[channel.get_id()] = None
        self.evt.set()
        return True

    def check_channel_exec_request(self, channel, command):
        self.demandes[channel.get_id()] = command.decode("utf-8", "replace")
        self.etat["exec"].append(self.demandes[channel.get_id()])
        self.evt.set()
        return True


class _Sortie(object):
    """Canal d'une session tmux d'essai : tout ce qui est écrit est aussi gardé (rejoué au rattachement)."""

    def __init__(self, canal, journal):
        self.canal, self.journal = canal, journal

    def sendall(self, b):
        self.journal += b
        if len(self.journal) > 65536:
            del self.journal[:-65536]
        self.canal.sendall(b)

    def __getattr__(self, nom):
        return getattr(self.canal, nom)


def _shell(canal, etat, st=None, accueil=True):
    """Shell d'essai. `st` : état qui survit au détachement (session tmux d'essai) : commande « occupe » en cours."""
    st = st if st is not None else {"occupe": False}
    if accueil:
        canal.sendall(("Bienvenue sur le FAUX serveur d'essai (terminal 3.0)\r\n" + INVITE).encode())
    ligne = ""
    alterne = False
    flot = {"stop": threading.Event(), "fil": None}

    def couler(source, fin):
        """Envoie source() bloc par bloc jusqu'à épuisement ou Ctrl+C ; sendall bloque quand la fenêtre SSH est
        pleine (comme un vrai pty : le programme attend que le client lise)."""
        for bloc in source():
            if flot["stop"].is_set():
                break
            try:
                canal.sendall(bloc)
            except Exception:   # noqa: BLE001
                return
            etat["envoye"] = etat.get("envoye", 0) + len(bloc)
        try:
            canal.sendall(("^C\r\n" if flot["stop"].is_set() else "").encode() + fin + INVITE.encode())
        except Exception:   # noqa: BLE001
            pass

    def oui():
        bloc = b"y\r\n" * 10000
        while True:
            yield bloc

    def cat10():
        modele = "\x1b[32m%06d\x1b[0m élève café « déjà » \x1b[1;31mERREUR\x1b[0m " + "x" * 60 + "\r\n"
        total, i = 0, 0
        while total < 10 * 1024 * 1024:
            b = "".join(modele % (i + k) for k in range(200)).encode()
            i += 200
            total += len(b)
            yield b

    while True:
        try:
            d = canal.recv(1024)
        except Exception:   # noqa: BLE001
            return
        if not d:
            return
        etat["dernier_paquet"] = time.monotonic()
        etat["recu"] += d
        for ch in d.decode("utf-8", "replace"):
            if flot["fil"] is not None and flot["fil"].is_alive():
                if ch == "\x03":
                    flot["stop"].set()
                continue
            if st["occupe"]:
                if ch == "\x03":
                    st["occupe"] = False
                    canal.sendall(b"^C\r\n" + INVITE.encode())
                continue
            if ch == "\r":
                canal.sendall(b"\r\n")
                cmd, ligne = ligne.strip(), ""
                if cmd == "exit":
                    canal.sendall(b"au revoir\r\n")
                    canal.send_exit_status(0)
                    canal.close()
                    return
                if cmd == "ansi":
                    w = (etat["tailles"][-1] if etat["tailles"] else etat["pty"][-1][1:])[0]
                    canal.sendall(demo_ansi(w).encode())
                elif cmd == "taille":
                    w, h = etat["tailles"][-1] if etat["tailles"] else etat["pty"][-1][1:]
                    canal.sendall(f"taille {w}x{h}\r\n".encode())
                elif cmd == "beaucoup":
                    canal.sendall("".join(f"ligne {i:03d}\r\n" for i in range(400)).encode())
                elif cmd == "tard":
                    def plus_tard():
                        time.sleep(1.5)
                        try:
                            canal.sendall(b"ARRIVE EN RETARD\r\n" + INVITE.encode())
                        except Exception:   # noqa: BLE001
                            pass
                    threading.Thread(target=plus_tard, daemon=True).start()
                    continue
                elif cmd in ("yes", "cat10"):
                    flot["stop"].clear()
                    flot["fil"] = threading.Thread(target=couler, args=(oui, b"FIN_YES\r\n") if cmd == "yes"
                                                   else (cat10, b"FIN_CAT\r\n"), daemon=True)
                    flot["fil"].start()
                    continue
                elif cmd == "occupe":
                    st["occupe"] = True
                    canal.sendall(b"travail en cours (Ctrl+C pour arreter)...")
                    continue
                elif cmd == "plein":
                    alterne = True
                    canal.sendall(b"\x1b[?1049h\x1b[H\x1b[2JECRAN PLEIN (quitter pour sortir)\r\n")
                    continue
                elif cmd == "quitter" and alterne:
                    alterne = False
                    canal.sendall(b"\x1b[?1049l")
                elif cmd:
                    canal.sendall(f"{cmd}: commande d'essai inconnue\r\n".encode())
                canal.sendall(INVITE.encode())
            elif ch == "\x7f":
                if ligne:
                    ligne = ligne[:-1]
                    canal.sendall(b"\b \b")
            elif ch == "\x03":
                ligne = ""
                canal.sendall(b"^C\r\n" + INVITE.encode())
            elif ch >= " " or ch == "\t":
                ligne += ch
                canal.sendall(ch.encode())


class FauxSSH(object):
    """Faux serveur d'essai. f = FauxSSH(cle_client) ; f.port ; f.cle_hote ; f.etat ; f.couper() ; f.arreter()."""

    def __init__(self, cle_client=None, coupure_s=None, ports=PORTS, tmux=False):
        self.cle_hote = cle_essai()[0]
        self.etat = {"essais_mdp": [], "tailles": [], "pty": [], "recu": b"", "cle_client": cle_client,
                     "connexions": 0, "keepalives": [], "dernier_paquet": time.monotonic(), "muet": False,
                     "arret": threading.Event(), "coupees_inactivite": 0, "exec": [],
                     "tmux": {} if tmux else None}
        self.coupure_s = coupure_s
        self.transports = []
        self.srv = None
        for port in ports:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                s.close()
                continue
            self.srv = s
            break
        if self.srv is None:
            raise RuntimeError("aucun port libre entre 8510 et 8514")
        self.port = self.srv.getsockname()[1]
        self.srv.listen(8)
        self.srv.settimeout(0.5)
        self._fil = threading.Thread(target=self._boucle, daemon=True)
        self._fil.start()
        if coupure_s:
            threading.Thread(target=self._guetter_inactivite, daemon=True).start()

    def _servir(self, client):
        t = paramiko.Transport(client)
        self.transports.append(t)
        t.add_server_key(self.cle_hote)
        serveur = _Serveur(self.etat)
        try:
            t.start_server(server=serveur)
        except Exception:   # noqa: BLE001
            return
        while t.is_active() and not self.etat["arret"].is_set():   # plusieurs canaux par connexion (exec, pty)
            canal = t.accept(1)
            if canal is not None:
                threading.Thread(target=self._canal, args=(serveur, canal), daemon=True).start()

    def _canal(self, serveur, canal):
        try:
            self._canal_suite(serveur, canal)
        except Exception:   # noqa: BLE001  (client parti en route : normal dans un essai)
            pass

    def _canal_suite(self, serveur, canal):
        fin = time.monotonic() + 10
        while canal.get_id() not in serveur.demandes and time.monotonic() < fin:
            time.sleep(0.01)
        if canal.get_id() not in serveur.demandes:
            return
        cmd = serveur.demandes[canal.get_id()]
        if cmd is None:
            return _shell(canal, self.etat)
        tmux = self.etat["tmux"]                  # None : tmux absent ; sinon {nom: session d'essai}
        if cmd.startswith("command -v tmux"):
            canal.send_exit_status(0 if tmux is not None else 1)
            canal.close()
            return
        if tmux is None or not cmd.startswith("tmux "):
            canal.send_exit_status(127)
            canal.close()
            return
        import shlex
        mots = shlex.split(cmd)[1:]               # « \; » (échappé pour le shell) sépare les commandes tmux
        commandes, cour = [], []
        for m in mots:
            if m == ";":
                commandes.append(cour)
                cour = []
            else:
                cour.append(m)
        commandes.append(cour)
        attache = None
        code = 0
        for c in commandes:
            if c[:3] == ["new-session", "-A", "-s"]:
                nom = c[3]
                sess = tmux.get(nom)
                if sess is None:
                    sess = tmux[nom] = {"journal": bytearray(), "st": {"occupe": False}, "rattachements": 0,
                                        "cree": int(time.time()), "options": {}, "attaches": 0, "accueil": True}
                attache = sess
            elif c[:1] == ["set-option"]:
                cible = c[c.index("-t") + 1] if "-t" in c else None
                sess = tmux.get(cible) if cible else attache
                if sess is not None:
                    sess["options"][c[-2]] = c[-1]
                else:
                    code = 1
            elif c[:2] == ["has-session", "-t"]:
                code = 0 if c[2] in tmux else 1
            elif c[:1] == ["list-sessions"]:
                lignes = []
                for nom, x in tmux.items():
                    lignes.append("\t".join([nom, str(x["cree"]), str(x["attaches"]), x["options"].get("@nom", ""),
                                             x["options"].get("@pc", ""), "occupe" if x["st"]["occupe"] else "bash"]))
                donnees = ("\n".join(lignes) + ("\n" if lignes else "")).encode()
                code = 0 if tmux else 1           # comme tmux : « no server running » sans session
                if self.etat.get("statut_avant_donnees"):
                    # Serveur SSH qui envoie le code de fin AVANT la sortie (vu avec Tailscale SSH, 01/01/2027) :
                    # le client doit lire jusqu'à la fin du flux, pas s'arrêter au code de fin.
                    canal.send_exit_status(code)
                    time.sleep(0.2)
                    canal.sendall(donnees)
                    canal.close()
                    return
                canal.sendall(donnees)
            elif c[:2] == ["kill-session", "-t"]:
                sess = tmux.pop(c[2], None)
                for cn in (sess or {}).get("canaux", []):
                    try:
                        cn.send_exit_status(0)    # comme tmux : le client attaché voit « [exited] »
                        cn.close()
                    except Exception:   # noqa: BLE001
                        pass
                code = 0 if sess is not None else 1
            else:
                code = 1
        if attache is None:
            canal.send_exit_status(code)
            canal.close()
            return
        sortie = _Sortie(canal, attache["journal"])
        accueil = attache.pop("accueil", False)
        if not accueil:
            canal.sendall(b"\x1b[H\x1b[2J" + bytes(attache["journal"][-4096:]))   # tmux redessine la fenêtre
        attache["rattachements"] += 1
        attache["attaches"] += 1
        attache.setdefault("canaux", []).append(canal)
        try:
            _shell(sortie, self.etat, attache["st"], accueil)
        finally:
            attache["attaches"] -= 1

    def _boucle(self):
        arret = self.etat["arret"]
        while not arret.is_set():
            try:
                client, _ = self.srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.etat["connexions"] += 1
            self.etat["dernier_paquet"] = time.monotonic()
            threading.Thread(target=self._servir, args=(client,), daemon=True).start()

    def _guetter_inactivite(self):
        """Comme une box : une connexion qui ne reçoit rien pendant coupure_s secondes est coupée."""
        arret = self.etat["arret"]
        while not arret.wait(0.2):
            if time.monotonic() - self.etat["dernier_paquet"] > self.coupure_s:
                vivants = [t for t in self.transports if t.is_active()]
                if vivants:
                    self.etat["coupees_inactivite"] += 1
                    self.couper()

    def actifs(self):
        return [t for t in self.transports if t.is_active()]

    def couper(self):
        for t in list(self.transports):
            try:
                t.sock.shutdown(socket.SHUT_RDWR)
            except Exception:   # noqa: BLE001
                pass
            try:
                t.close()
            except Exception:   # noqa: BLE001
                pass

    def arreter(self):
        self.etat["arret"].set()
        self.etat["muet"] = False
        self.couper()
        self._fil.join(2)                 # accept() rend la main en 0,5 s au plus : le port est alors libéré
        try:
            self.srv.close()
        except OSError:
            pass


def main():
    """Lancé à part (mesure de CPU) : python faux_ssh3.py <clé privée d'essai> <durée s>. Écrit le port, s'arrête seul."""
    import sys
    cle = paramiko.Ed25519Key.from_private_key_file(sys.argv[1])
    f = FauxSSH(cle)
    print(f.port, flush=True)
    f.etat["arret"].wait(float(sys.argv[2]))
    f.arreter()


if __name__ == "__main__":
    main()
