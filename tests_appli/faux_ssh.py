"""Faux serveur ssh d'ESSAI (J8 lot 2) : paramiko.ServerInterface sur 127.0.0.1, port 22990-22999.

Clé d'hôte générée pour l'essai, mot de passe d'essai MDP_ESSAI (jamais un vrai), clé cliente d'essai acceptée si
donnée. Le shell renvoie une invite, l'écho de ce qu'on tape, et quelques commandes :
  couleur  → texte coloré ANSI (rouge, vert gras, 256 couleurs, fond bleu)
  taille   → taille du pty vue par le serveur
  beaucoup → 400 lignes numérotées (historique)
  plein    → écran alternatif (?1049h), puis « quitter » le referme (?1049l)
  exit     → ferme la session
JAMAIS le vrai serveur : ce module n'ouvre que 127.0.0.1.
"""
import socket
import threading

import paramiko

MDP_ESSAI = "essai-pas-un-vrai-mdp"
INVITE = "\x1b[1;34mlouis@faux\x1b[0m:~$ "


class _Serveur(paramiko.ServerInterface):
    def __init__(self, etat):
        self.etat = etat
        self.evt = threading.Event()

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def get_allowed_auths(self, username):
        return "publickey,password"

    # 07/12/2026 : imitation de Tailscale SSH en mode « check » (etat["check_s"] = secondes avant validation) :
    # bannière avec un lien login.tailscale.com, puis « none » accepté après le délai
    def get_banner(self):
        if self.etat.get("check_s") is not None:
            return ("# Tailscale SSH requires an additional check.\n# To authenticate, visit: "
                    "https://login.tailscale.com/a/essai123\n", "en-US")
        return (None, None)

    def check_auth_none(self, username):
        d = self.etat.get("check_s")
        if d is None:
            return paramiko.AUTH_FAILED
        import time
        time.sleep(d)
        self.etat["auth_none"] = True
        return paramiko.AUTH_SUCCESSFUL

    def check_auth_password(self, username, password):
        self.etat["essais_mdp"].append(password == MDP_ESSAI)
        if username == "louis" and password == MDP_ESSAI:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        cle = self.etat.get("cle_client")
        if username == "louis" and cle is not None and key.asbytes() == cle.asbytes():
            self.etat["auth_cle"] = True
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_channel_pty_request(self, channel, term, width, height, pixelwidth, pixelheight, modes):
        self.etat["pty"] = (term, width, height)
        return True

    def check_channel_window_change_request(self, channel, width, height, pixelwidth, pixelheight):
        self.etat["tailles"].append((width, height))
        return True

    def check_channel_shell_request(self, channel):
        self.evt.set()
        return True


def _shell(canal, etat):
    canal.sendall((("Bienvenue sur le FAUX serveur d'essai\r\n") + INVITE).encode())
    ligne = ""
    alterne = False
    while True:
        try:
            d = canal.recv(1024)
        except Exception:   # noqa: BLE001
            return
        if not d:
            return
        etat["recu"] += d
        for ch in d.decode("utf-8", "replace"):
            if ch == "\r":
                canal.sendall(b"\r\n")
                cmd, ligne = ligne.strip(), ""
                if cmd == "exit":
                    canal.sendall(b"au revoir\r\n")
                    canal.send_exit_status(0)
                    canal.close()
                    return
                if cmd == "couleur":
                    canal.sendall(b"\x1b[31mROUGE\x1b[0m \x1b[1;32mVERT\x1b[0m \x1b[38;5;208mORANGE256\x1b[0m "
                                  b"\x1b[44;37mFONDBLEU\x1b[0m\r\n")
                elif cmd == "taille":
                    w, h = etat["tailles"][-1] if etat["tailles"] else etat["pty"][1:]
                    canal.sendall(f"taille {w}x{h}\r\n".encode())
                elif cmd == "beaucoup":
                    canal.sendall("".join(f"ligne {i:03d}\r\n" for i in range(400)).encode())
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


def demarrer(cle_client=None):
    """Démarre le faux serveur ; renvoie (port, cle_hote, etat, arreter)."""
    cle_hote = _generer_cle()                 # générée pour l'essai, jamais écrite sur disque
    etat = {"essais_mdp": [], "tailles": [], "pty": None, "recu": b"", "auth_cle": False, "cle_client": cle_client,
            "connexions": 0}
    srv = None
    for port in range(22990, 23000):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            s.close()
            continue
        srv = s
        break
    if srv is None:
        raise RuntimeError("aucun port libre entre 22990 et 22999")
    srv.listen(5)
    srv.settimeout(0.5)
    arret = threading.Event()
    transports = []

    def servir(client):
        t = paramiko.Transport(client)
        transports.append(t)
        t.add_server_key(cle_hote)
        serveur = _Serveur(etat)
        try:
            t.start_server(server=serveur)
        except Exception:   # noqa: BLE001
            return
        canal = t.accept(10)
        if canal is None:
            return
        if serveur.evt.wait(10):
            _shell(canal, etat)

    def boucle():
        while not arret.is_set():
            try:
                client, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            etat["connexions"] += 1
            threading.Thread(target=servir, args=(client,), daemon=True).start()

    threading.Thread(target=boucle, daemon=True).start()

    def arreter():
        arret.set()
        for t in transports:
            try:
                t.close()
            except Exception:   # noqa: BLE001
                pass
        srv.close()

    return srv.getsockname()[1], cle_hote, etat, arreter


def _generer_cle():
    """Clé d'hôte Ed25519 d'essai (cryptography), lue par paramiko."""
    import io
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    pem = ed25519.Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()).decode()
    return paramiko.Ed25519Key.from_private_key(io.StringIO(pem))

