"""Liste des sessions tmux quand le serveur SSH envoie le code de fin AVANT la sortie (01/01/2027).

Vu chez Louis (Tailscale SSH) : « Aucune session « monitoring » sur le serveur » alors que 13 sessions existaient.
Règle toujours vraie : la réponse d'une commande est ce qui arrive jusqu'à la FIN DU FLUX, quel que soit l'ordre
du code de fin et des données. Ce test échoue avec l'ancien `executer` (arrêt au code de fin)."""
import time

from faux_ssh3 import FauxSSH, cle_essai, COMPTE
from app3.terminal import ssh


CLE = cle_essai()[0]


def _connecter(f, tmp_path):
    import paramiko
    cle = CLE
    t = paramiko.Transport(("127.0.0.1", f.port))
    t.start_client(timeout=5)
    t.auth_publickey(COMPTE, cle)
    return t


def _banc(tmp_path, ordre_inverse):
    f = FauxSSH(CLE, tmux=True)
    f.etat["tmux"]["monitoring-pc-1"] = {"journal": bytearray(), "st": {"occupe": False}, "rattachements": 0,
                                         "cree": int(time.time()), "options": {"@pc": "pc"}, "attaches": 0}
    f.etat["statut_avant_donnees"] = ordre_inverse
    return f


def test_liste_lue_meme_si_le_code_de_fin_arrive_avant_la_sortie(tmp_path):
    f = _banc(tmp_path, True)
    try:
        t = _connecter(f, tmp_path)
        try:
            infos = ssh.lister_tmux(t)
            assert infos is not None and [i["nom"] for i in infos] == ["monitoring-pc-1"]
        finally:
            t.close()
    finally:
        f.arreter()


def test_liste_ordre_normal_toujours_lue_et_code_de_fin_garde(tmp_path):
    f = _banc(tmp_path, False)
    try:
        t = _connecter(f, tmp_path)
        try:
            assert [i["nom"] for i in ssh.lister_tmux(t)] == ["monitoring-pc-1"]
            assert ssh.executer(t, "tmux has-session -t monitoring-pc-1")[0] == 0
            assert ssh.executer(t, "tmux has-session -t absente")[0] == 1
            assert ssh.executer(t, "commande-inconnue")[0] == 127
        finally:
            t.close()
    finally:
        f.arreter()
