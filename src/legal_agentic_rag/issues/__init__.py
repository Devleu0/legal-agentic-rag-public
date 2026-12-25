"""The issues a case is seen through to the end, one module each (roadmap RF-3).

An issue module holds everything that is that issue's alone:
- ISSUE: id, domain, label, keywords, the facts to ask (case.FACTS ids, most decisive
  first) and the articles searched with the question (common.Issue);
- CLASSIFY_HINT: its line in the prompt that names a message's issue (case.CLASSIFY_PROMPT);
- FOLLOW_UPS: the questions offered after the answer (guide.FOLLOW_UPS);
- rule(f) -> Plan: the diagnosis and steps, worked out from the facts (plan.RULES);
- pushbacks(f) -> list[Pushback]: the "상대가 이렇게 말하면" cards (pushback.PUSHBACKS);
- drafts(facts, today) -> list[Document]: the drafts shown with the answer
  (documents.make_documents), and the draft functions themselves.

What the issues share stays outside them: the facts (case.FACTS), which issues of a
domain fit a message (case._fits and the patterns beside it), dates and the lines
derived from them (case.py), the building blocks (issues/common.py), amounts
(calculators.py), agencies (agencies.py), the petition two labor issues share
(documents.wage_petition) and the "문서 만들기" forms (forms.TEMPLATES).

Rules, cards and drafts are written by hand, a draft for the domain members (B: 전월세,
C: 임금·해고) to check against the articles and the official forms.
"""

from legal_agentic_rag.issues import (
    deposit_return,
    dismissal,
    disposition,
    money_claim,
    renewal,
    severance,
    unpaid_wages,
)

# Listed in this order wherever issues are (case.ISSUES, guide.FOLLOW_UPS, ...): when two
# issues' keywords match a message equally, keyword detection takes the first.
MODULES = (deposit_return, renewal, dismissal, unpaid_wages, severance, money_claim, disposition)
BY_ID = {module.ISSUE.id: module for module in MODULES}
