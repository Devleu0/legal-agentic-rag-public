"""The issue modules (issues/) and the tables built from them."""

import os
import subprocess
import sys
from pathlib import Path

from legal_agentic_rag import case, guide, issues, plan, pushback

PACKAGE = Path(issues.__file__).parent


def test_every_issue_module_is_listed_once_and_named_by_its_id():
    files = {path.stem for path in PACKAGE.glob("*.py")} - {"__init__", "common"}
    assert sorted(module.__name__.rsplit(".", 1)[1] for module in issues.MODULES) == sorted(files)
    for module in issues.MODULES:
        assert module.__name__.endswith("." + module.ISSUE.id)
        assert isinstance(module.CLASSIFY_HINT, str) and module.CLASSIFY_HINT
        assert isinstance(module.FOLLOW_UPS, tuple) and module.FOLLOW_UPS
        assert callable(module.rule) and callable(module.pushbacks) and callable(module.drafts)
        assert all(fact_id in case.FACTS for fact_id in module.ISSUE.facts), module.ISSUE.id


def test_the_tables_are_read_from_the_modules_in_their_order():
    ids = [module.ISSUE.id for module in issues.MODULES]
    assert [issue.id for issue in case.ISSUES] == ids == list(guide.FOLLOW_UPS) == list(pushback.PUSHBACKS)
    assert set(plan.RULES) == set(ids) and set(issues.BY_ID) == set(ids)
    for module in issues.MODULES:
        assert f"- {module.ISSUE.id}: {module.CLASSIFY_HINT}" in case.CLASSIFY_PROMPT


def test_each_module_imports_first_without_a_cycle():
    """The tables (case.ISSUES, plan.RULES, ...) import the issue modules, which must not
    import them back at load time. Each module is imported first in a fresh state."""
    first = [
        "legal_agentic_rag.issues", "legal_agentic_rag.issues.common", *[module.__name__ for module in issues.MODULES],
        "legal_agentic_rag.case", "legal_agentic_rag.plan", "legal_agentic_rag.pushback", "legal_agentic_rag.guide",
        "legal_agentic_rag.documents", "legal_agentic_rag.forms", "legal_agentic_rag.calculators",
        "legal_agentic_rag.scope", "legal_agentic_rag.regions", "legal_agentic_rag.eval.scenarios",
    ]
    script = (
        "import importlib, sys\n"
        "for name in sys.argv[1:]:\n"
        "    for loaded in [key for key in sys.modules if key.startswith('legal_agentic_rag')]:\n"
        "        del sys.modules[loaded]\n"
        "    importlib.import_module(name)\n"
    )
    src = str(PACKAGE.parents[1])
    result = subprocess.run(
        [sys.executable, "-c", script, *first], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": src}
    )
    assert result.returncode == 0, result.stderr
