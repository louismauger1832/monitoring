"""Terminal 3.0 : une séquence que l'écran ne comprend pas n'a aucun effet (bloc-notes de Louis, 31/12/2026 :
« ^[[?6clouis@serveur:~$ 6c » au lancement d'un terminal).

Cause : pyte 0.8 saute le préfixe « > » et répondait à ESC[>c (identité secondaire, demandée par tmux) comme à ESC[c ;
tmux tapait la réponse en trop dans le shell. Les tests échouent avec l'ancien ecran.py (archive/terminal_da_20261231).
"""
import fcntl
import os
import pty
import select
import shutil
import struct
import subprocess
import sys
import termios
import time
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app3.terminal.ecran import Ecran, Flux  # noqa: E402

pytestmark = pytest.mark.skipif(Ecran is None, reason="pyte absent")


def _ecran(cols=40, lignes=3):
    e = Ecran(cols, lignes)
    f = Flux(e)
    rep = []
    e.repondre = rep.append
    return e, f, rep


def test_identite_primaire_repond_une_fois():
    _, f, rep = _ecran()
    f.feed(b"\x1b[c")
    assert rep == ["\x1b[?6c"]


@pytest.mark.parametrize("q", [b"\x1b[>c", b"\x1b[>0c", b"\x1b[>0;1c", b"\x1b[=c", b"\x1b[<c"])
def test_question_inconnue_sans_reponse(q):
    _, f, rep = _ecran()
    f.feed(q)
    assert rep == []


@pytest.mark.parametrize("q", [b"\x1b[?6n", b"\x1b[?5n", b"\x1b[?1s", b"\x1b[?1u", b"\x1b[?4m", b"\x1b[?2H",
                               b"\x1b[?3A", b"\x1b[?1;2r", b"\x1b[?5X", b"\x1b[?2J"])
def test_sequence_privee_inconnue_sans_effet(q):
    """ESC[?6n (certains tmux) levait TypeError dans pyte (private=True inattendu) : aucune séquence privée ne fait
    planter l'écran ; une inconnue n'a ni réponse ni effet sur le texte ni sur le curseur."""
    e, f, rep = _ecran()
    f.feed(b"ab\r\ncd")
    avant = ([e.display[y] for y in range(e.lines)], e.cursor.x, e.cursor.y)
    f.feed(q)
    assert rep == []
    if not q.endswith(b"J"):                     # ESC[?2J (effacement sélectif) : connu de pyte, il agit
        assert ([e.display[y] for y in range(e.lines)], e.cursor.x, e.cursor.y) == avant
    f.feed(b"\x1b[?25l\x1b[?25h")                # les modes privés connus (h / l) marchent toujours
    assert e.cursor.hidden is False


@pytest.mark.parametrize("morceaux", [1, 2, 3, 128])
def test_sequence_ignoree_meme_coupee(morceaux):
    """ESC[>4;1m (modifyOtherKeys de vim / claude) ne met ni gras ni souligné, même coupé entre deux lectures ; le texte
    autour et une vraie couleur juste après restent justes."""
    e, f, rep = _ecran()
    data = b"ab\x1b[>4;1mcd\x1b[>1u\x1b[1mE\x1b[0mF"
    for i in range(0, len(data), morceaux):
        f.feed(data[i:i + morceaux])
    assert e.display[0].rstrip() == "abcdEF"
    ligne = e.buffer[0]
    assert not ligne[2].bold and not ligne[2].underscore
    assert ligne[4].bold and not ligne[5].bold
    assert (e.cursor.x, e.cursor.y) == (6, 0)          # ESC[>1u n'a pas remis le curseur ailleurs
    assert rep == []


def test_echap_seul_et_autres_sequences_intactes():
    e, f, _ = _ecran()
    f.feed(b"\x1b")
    f.feed(b"[31mR\x1b[0m\x1b[2;1Hx")
    assert e.buffer[0][0].fg == "red" and e.buffer[0][0].data == "R"
    assert e.buffer[1][0].data == "x"


def test_sequence_tronquee_par_un_echap():
    e, f, _ = _ecran()
    f.feed(b"\x1b[>4;\x1b[1mG")                       # séquence ignorée coupée net par une vraie
    assert e.buffer[0][0].data == "G" and e.buffer[0][0].bold


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux absent")
def test_tmux_reel_aucune_touche_fantome():
    """Le geste de Louis : ouvrir un terminal (tmux, comme l'appli) ; la ligne du shell ne contient rien de tapé."""
    sock = "essai_seq_" + uuid.uuid4().hex[:8]
    pid, fd = pty.fork()
    if pid == 0:                                       # pragma: no cover (fils)
        os.environ["TERM"] = "xterm-256color"
        os.environ["PS1"] = "PROMPT$ "
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 20, 100, 0, 0))   # taille de l'écran ci-dessous
        os.execvp("tmux", ["tmux", "-L", sock, "-f", "/dev/null", "new-session", "-A", "-s", "s",
                           "bash --norc --noprofile"])
    try:
        e = Ecran(100, 20)
        f = Flux(e)
        e.repondre = lambda s: os.write(fd, s.encode())
        # lire jusqu'à l'invite du shell (10 s au plus), puis encore 1 s de calme pour voir une touche fantôme tardive
        limite, calme = time.time() + 10, None
        while time.time() < limite and (calme is None or time.time() < calme):
            r, _, _ = select.select([fd], [], [], 0.2)
            if r:
                try:
                    f.feed(os.read(fd, 4096))
                except OSError:
                    break
            if calme is None and any("PROMPT$" in l for l in e.display):
                calme = time.time() + 1.0
        lignes = [l.rstrip() for l in e.display if l.strip()]
        invite = [l for l in lignes if "$" in l]
        assert invite, lignes
        assert all(l.endswith("$") for l in invite), lignes   # rien après l'invite : aucune touche fantôme
        assert not any("6c" in l or "^[" in l for l in lignes), lignes
    finally:
        subprocess.run(["tmux", "-L", sock, "kill-server"], capture_output=True, timeout=10)
        chemin = os.path.join(os.environ.get("TMUX_TMPDIR", "/tmp"), "tmux-%d" % os.getuid(), sock)
        if os.path.exists(chemin):
            os.unlink(chemin)                          # fichier de socket créé par CE test (nom aléatoire)
        try:
            os.waitpid(pid, 0)
        except ChildProcessError:
            pass
