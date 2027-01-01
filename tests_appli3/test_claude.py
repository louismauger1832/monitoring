"""Tests de l'onglet Claude (J3 lot P) : arbre Projet → discussion → agents → processus, tokens, totaux, lien
Avancement. Fonctions pures + page avec faux transport, puis sur le banc (faux journaux banc_claude.py)."""
import json

import pytest

from conftest import attendre
from app3 import page_claude as PC
from app3 import requetes
from app3.etat import Etat
from app3.ui import theme


def tok(total, exact=True):
    if total is None:
        return None
    return {"entree": 1, "sortie": 2, "cache_lecture": total - 3, "cache_creation": 0, "total": total,
            "exact": exact, "messages": 4}


def reponse(partiel=False, disc_b=True, total_jour=12345):
    if partiel:
        tj = {"entree": None, "sortie": None, "cache_lecture": None, "cache_creation": None, "total": None,
              "exact": False, "depuis": "2026-12-24T00:00:00"}
    else:
        tj = dict(tok(total_jour), depuis="2026-12-24T00:00:00")
    discs = [{"id": "aaaa1111", "titre": "Chantier A", "vivante": True, "etat": "au_travail",
              "tokens": None if partiel else tok(5000, exact=False), "tokens_principal": tok(4000),
              "tokens_agents": tok(1000),
              "agents": [{"id": "ag1", "parent": "aaaa1111", "description": "travailleur", "etat": "en_cours",
                          "tokens": tok(900)},
                         {"id": "ag2", "parent": "ag1", "description": "sous-agent", "etat": "fini",
                          "tokens": tok(100)}],
              "processus": [{"pid": 50, "ppid": 1, "nom": "claude", "cpu": 3.0, "ram_mo": 300.0, "duree_s": 99,
                             "principal": True}], "cpu": 3.0, "ram_mo": 300.0}]
    if disc_b:
        discs.append({"id": "bbbb2222", "titre": "Chantier B", "vivante": False, "etat": "fermee", "tokens": tok(10),
                      "agents": [], "processus": []})
    return {"disponible": True, "message": "lecture en cours" if partiel else "", "heure": "2026-12-24T16:00:00",
            "tableau": "http://100.64.0.10:8489/#avancement",
            "totaux": {"jour": tj, "semaine": dict(tj, depuis="2026-12-23T09:00:00")},
            "projets": [{"nom": "monitoring", "vivantes": 1, "tokens": None if partiel else tok(5010),
                         "discussions": discs}],
            "autres_processus": [], "lecture": {"partiel": partiel}}


# ------------------------------------------------------------------ fonctions pures
def test_arbre_sous_agent_sous_son_agent():
    a = PC.construire(reponse())
    disc = a[0]["enfants"][0]
    assert [n["genre"] for n in disc["enfants"]] == ["agent", "processus"]
    assert disc["enfants"][0]["enfants"][0]["d"]["description"] == "sous-agent"


def test_fusion_garde_les_places_et_grise_le_disparu():
    rangs = {}
    a1 = PC.construire(reponse())
    PC.ranger(a1, rangs)
    a1 = PC.fusionner([], a1, rangs)
    r2 = reponse(disc_b=False)
    r2["projets"][0]["discussions"].insert(0, {"id": "cccc3333", "titre": "Nouvelle", "vivante": True,
                                               "agents": [], "processus": []})
    a2 = PC.fusionner(a1, PC.construire(r2), rangs)
    titres = [n["d"].get("titre") for n in a2[0]["enfants"]]
    assert titres == ["Chantier A", "Chantier B", "Nouvelle"], "la nouvelle va à la fin, rien ne bouge"
    assert a2[0]["enfants"][1]["gris"], "la discussion disparue reste grisée à sa place"


def test_tokens_jamais_estimes():
    assert PC.tokens_txt(None, partiel=True) == "lecture en cours"
    assert PC.tokens_txt(None, partiel=False) == "—"
    assert PC.tokens_txt(tok(1234567)) == "1,23 M"
    assert PC.tokens_txt(tok(5000, exact=False)) == "≈ 5,0 k"
    assert PC.compact(999) == "999" and PC.compact(123456) == "123 k"


# ------------------------------------------------------------------ page (faux transport)
class Faux:
    def __init__(self, rep):
        self.rep = rep
        self.n = 0

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        self.n += 1
        assert chemin == "/v3/claude"
        return 200, json.loads(json.dumps(self.rep)), 100


@pytest.fixture
def page(qapp):
    theme.appliquer(qapp, "pale")
    faux = Faux(reponse(partiel=True))
    liens = []
    p = PC.PageClaude(Etat(), {}, acces=requetes.Acces(lambda: ("x", "y"), faire_=faux), ouvrir_lien=liens.append)
    p.faux, p.liens = faux, liens
    p.resize(1300, 640)
    yield p
    p.hide()
    p.deleteLater()


def noms(p):
    return [l["cellules"]["nom"] for l in p.tableau.lignes]


def test_page_lecture_en_cours_puis_nombres(qapp, page):
    page.show()
    assert attendre(qapp, lambda: page.rep is not None, 5)
    assert page.c_jour.chiffre.valeur == "…" and "lecture en cours" in page.c_jour.detail.text()
    lignes = {l["cellules"]["nom"]: l for l in page.tableau.lignes}
    assert lignes["Chantier A"]["cellules"]["tokens"] == "lecture en cours"
    # J22 (n° 7) : discussions repliées par défaut, même ouvertes ; noms de processus lisibles
    assert noms(page) == ["monitoring", "Chantier A", "Chantier B"]
    page.basculer(("d", "aaaa1111"))
    assert noms(page) == ["monitoring", "Chantier A", "travailleur", "sous-agent", "Claude Code · PID 50", "Chantier B"]
    page.faux.rep = reponse()
    page.t_demande = 0
    page.tic()
    assert attendre(qapp, lambda: not page.partiel() and page.c_jour.chiffre.valeur != "…", 5)
    assert page.c_jour.chiffre.valeur == "12,3 k"
    lignes = {l["cellules"]["nom"]: l for l in page.tableau.lignes}
    assert lignes["Chantier A"]["cellules"]["tokens"] == "≈ 5,0 k"
    assert lignes["sous-agent"]["niveau"] == 3 and lignes["travailleur"]["niveau"] == 2


def test_page_replier_choisir_et_lien(qapp, page):
    page.faux.rep = reponse()
    page.show()
    assert attendre(qapp, lambda: page.rep is not None, 5)
    assert noms(page) == ["monitoring", "Chantier A", "Chantier B"]        # J22 : replié par défaut
    page.basculer(("d", "aaaa1111"))
    page.basculer(("d", "aaaa1111"))
    assert noms(page) == ["monitoring", "Chantier A", "Chantier B"]
    page.tableau.choisir(("d", "aaaa1111"))
    assert page.detail_titre.text() == "Chantier A"
    assert any("Tokens : ≈ 5,0 k" in t.text() for t in page.detail_lignes)
    page.b_avancement.click()
    assert page.liens == ["http://100.64.0.10:8489/#avancement"]


def test_page_rien_demande_onglet_cache(qapp, page):
    page.show()
    assert attendre(qapp, lambda: page.rep is not None, 5)
    page.hide()
    n = page.faux.n
    page.t_demande = 0
    page.tic()
    assert page.faux.n == n and not page._minuteur.isActive()


# ------------------------------------------------------------------ banc
@pytest.fixture(scope="module")
def banc3(tmp_path_factory):
    from banc_j3 import BancJ3
    b = BancJ3(tmp_path_factory.mktemp("bancj3c"))
    try:
        b.tout_lancer()
        yield b
    finally:
        b.arreter()


def test_banc_arbre_et_totaux(qapp, banc3):
    attendu = json.loads((banc3.bc / "attendu.json").read_text())
    banc3.attendre_claude_complet()
    theme.appliquer(qapp, "vif")
    p = PC.PageClaude(Etat(), {"relais": banc3.url, "jeton": banc3.jeton}, ouvrir_lien=lambda u: None)
    p.resize(1300, 640)
    p.show()
    try:
        assert attendre(qapp, lambda: p.rep is not None and not p.partiel(), 30)
        assert p.c_jour.chiffre.valeur == PC.compact(sum(attendu["jour"]))
        assert p.c_semaine.chiffre.valeur == PC.compact(sum(attendu["semaine"]))
        for proj in p.arbre:                          # J22 : discussions repliées par défaut, on les déplie
            for d in proj["enfants"]:
                if d["enfants"] and d["cle"] not in p.deplies:
                    p.basculer(d["cle"])
        texte = json.dumps([l["cellules"] for l in p.tableau.lignes], ensure_ascii=False)
        assert "cible_essai · PID" in texte, "processus rattaché à sa discussion"
        assert "SECRET" not in texte and "Bearer" not in texte and "hunter2" not in texte
    finally:
        p.hide()
        p.deleteLater()
        theme.appliquer(qapp, "pale")
