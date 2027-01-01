"""Python 3.9 sur les PC de Louis (une annotation « int | None » a déjà fait planter le .exe) : syntaxe 3.9 de tout le
code de l'appli 3.0 écrit par le lot A (le lot B contrôle app3/ui/), comme scripts/controle_avant.py de la skill
monitoring-exe."""
import ast
from pathlib import Path

import pytest

APP3 = Path(__file__).resolve().parent.parent / "app3"
FICHIERS = sorted(p for p in APP3.glob("*.py"))


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda p: p.name)
def test_syntaxe_3_9(chemin):
    arbre = ast.parse(chemin.read_text(encoding="utf-8"), feature_version=(3, 9))
    for n in ast.walk(arbre):
        assert not isinstance(n, ast.Match), f"{chemin.name}:{n.lineno} match (3.10+)"
        ann = getattr(n, "annotation", None) if isinstance(n, (ast.AnnAssign, ast.arg)) else None
        assert not isinstance(ann, ast.BinOp), f"{chemin.name}:{n.lineno} annotation « | » (3.10+)"
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert not isinstance(n.returns, ast.BinOp), f"{chemin.name}:{n.lineno} retour « | » (3.10+)"


def test_fichiers_controles():
    assert {p.name for p in FICHIERS} >= {"__init__.py", "__main__.py", "client.py", "etat.py", "fenetre.py",
                                          "onglets.py", "pages.py", "reglages.py", "vue_ensemble.py"}
    assert not {"interface.py", "repli_ui.py"} & {p.name for p in FICHIERS}, "une seule apparence (verdict J2)"
