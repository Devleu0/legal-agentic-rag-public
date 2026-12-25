""""상대가 이렇게 말하면": what the other side often says in each case, and a short
answer on the law's terms.

People who came with a deposit or a dismissal said the hard part was not the law but
the landlord's or the boss's reply ("새 세입자 들어와야 줘요", "5인 미만이라 마음대로
해도 돼요"). Each issue has a few such lines with an answer written by hand, the same
way as its rules (pushbacks beside rule in each module in issues/): the answer model
writes none of it, so it cannot invent an article. A card shows only when the facts make
it fit (a sale said in the question, a workplace of four or fewer), and its answer turns
on those facts too.

Like the rules, the lines are a draft for the domain members (B: 전월세, C: 임금·해고) to
check against the articles before release.
"""

from typing import Callable

from legal_agentic_rag.issues import MODULES
from legal_agentic_rag.issues.common import Facts, Pushback  # Pushback: imported here as before

PUSHBACKS: dict[str, Callable[[Facts], list[Pushback]]] = {module.ISSUE.id: module.pushbacks for module in MODULES}


def pushbacks(issue_id: str, f: Facts) -> list[Pushback]:
    cards = PUSHBACKS.get(issue_id)
    return cards(f) if cards else []
