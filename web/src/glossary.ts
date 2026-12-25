/** Plain words for the legal terms an answer or a step uses, shown beside the answer.
 *
 * Written by hand, each within what its article says; the articles were read in the
 * chunk store (data/processed/chunks.sqlite3) on 2026-11-12. Not a model's words, so
 * no answer is changed: the explanation sits beside it. A person checks these before
 * release (docs/decisions.md D-45; docs/ROADMAP.md lists the review). */
export interface GlossaryEntry {
  term: string
  /** How the term appears in text; the term itself when unset. */
  pattern?: RegExp
  plain: string
  basis: string
}

export const GLOSSARY: GlossaryEntry[] = [
  {
    term: '대항력',
    plain: '집주인이 바뀌어도 새 집주인에게 세입자라고 주장할 수 있는 힘이에요. 집에 들어가 살고 전입신고를 마치면 그다음 날부터 생기고, 새 집주인은 원래 집주인의 지위를 이어받아요.',
    basis: '주택임대차보호법 제3조 제1항·제4항',
  },
  {
    term: '확정일자',
    plain: '임대차계약서에 기관이 찍어 주는 날짜예요. 주민센터·등기소·법원 등에서 받고, 대항력과 함께 갖추면 우선변제권이 생겨요.',
    basis: '주택임대차보호법 제3조의6 제1항, 제3조의2 제2항',
  },
  {
    term: '우선변제권',
    pattern: /우선\s?변제(?:권|를|받)/,
    plain: '집이 경매·공매로 팔릴 때 판 돈에서 뒤 순위 권리자나 다른 채권자보다 먼저 보증금을 받을 권리예요. 대항력과 확정일자를 갖춰야 생겨요.',
    basis: '주택임대차보호법 제3조의2 제2항',
  },
  {
    term: '임차권등기명령',
    plain: '계약이 끝났는데 보증금을 못 받았을 때 법원에 신청해 집 등기부에 임차권을 올려 두는 절차예요. 등기가 되면 이사하거나 전입을 옮겨도 이미 가진 대항력과 우선변제권이 그대로 유지돼요. 신청과 등기에 든 비용은 집주인에게 청구할 수 있어요.',
    basis: '주택임대차보호법 제3조의3 제1항·제5항·제8항',
  },
  {
    term: '계약갱신요구권',
    pattern: /(?:계약\s?)?갱신\s?요구(?:권)?/,
    plain: '계약이 끝나기 6개월 전부터 2개월 전까지 세입자가 계약을 한 번 더 이어 달라고 요구할 수 있는 권리예요. 한 번만 쓸 수 있고 늘어나는 기간은 2년이에요. 집주인이 실제로 들어와 살려는 경우처럼 법이 정한 사유가 있으면 거절될 수 있어요.',
    basis: '주택임대차보호법 제6조 제1항, 제6조의3 제1항·제2항',
  },
  {
    term: '주택임대차분쟁조정위원회',
    pattern: /주택\s?임대차\s?분쟁\s?조정\s?위원회/,
    plain: '보증금 반환, 임대차 기간처럼 집 임대차 다툼을 소송 전에 조정하는 위원회예요. 대한법률구조공단 지부 등에 있어요.',
    basis: '주택임대차보호법 제14조 제1항·제2항',
  },
  {
    term: '내용증명',
    plain: '어떤 내용의 문서를 언제 보냈는지 우체국이 증명해 주는 우편이에요. 나중에 요구한 사실을 보여 주는 자료가 돼요.',
    basis: '우편법 시행규칙 제25조 제1항 제4호 가목',
  },
  {
    term: '지급명령',
    plain: '돈을 달라는 청구에 대해 법원이 상대방을 부르지 않고 서류로 지급을 명하는 절차예요. 상대방이 받은 날부터 2주 안에 이의신청을 하지 않으면 확정판결과 같은 효력이 생겨요.',
    basis: '민사소송법 제462조, 제467조, 제470조, 제474조',
  },
  {
    term: '소액사건',
    plain: '소송으로 청구하는 돈이 3,000만원을 넘지 않는 민사사건이에요. 소액사건심판법이 정한 절차를 따라요.',
    basis: '소액사건심판규칙 제1조의2, 소액사건심판법 제2조',
  },
  {
    term: '강제집행',
    plain: '판결이나 확정된 지급명령이 있는데도 돈을 주지 않을 때, 법원을 통해 상대방 재산에서 받아 내는 절차예요.',
    basis: '민사집행법 제56조',
  },
  {
    term: '소멸시효',
    pattern: /소멸\s?시효|시효로\s?(?:소멸|사라)/,
    plain: '권리를 정해진 기간 동안 쓰지 않으면 사라지는 제도예요. 빌려준 돈 같은 채권은 10년이에요.',
    basis: '민법 제162조 제1항',
  },
  {
    term: '부당해고 구제신청',
    pattern: /부당\s?해고[^.]{0,30}구제\s?신청|노동위원회[^.]{0,30}구제\s?신청|구제\s?신청[^.]{0,30}노동위원회/,
    plain: '회사가 정당한 이유 없이 해고했을 때 노동위원회에 바로잡아 달라고 신청하는 것이에요. 해고된 날부터 3개월 안에 해야 해요.',
    basis: '근로기준법 제23조 제1항, 제28조',
  },
  {
    term: '해고예고수당',
    pattern: /해고\s?예고\s?수당|해고(?:의)?\s?예고/,
    plain: '회사가 해고하려면 30일 전에 알려야 하고, 알리지 않았으면 30일분 이상의 통상임금을 줘야 해요. 일한 지 3개월이 안 된 경우 등은 예외예요.',
    basis: '근로기준법 제26조',
  },
  {
    term: '대지급금',
    plain: '회사가 파산하거나 임금을 줄 능력이 없다고 인정되는 경우 등에, 퇴직한 근로자가 못 받은 임금 일부를 나라(고용노동부)가 회사 대신 주는 돈이에요.',
    basis: '임금채권보장법 제7조',
  },
  {
    term: '과태료 이의제기',
    pattern: /과태료[^.]{0,40}이의\s?제기|이의\s?제기[^.]{0,40}과태료/,
    plain: '과태료 고지를 받은 날부터 60일 안에 그 기관에 서면으로 불복하는 것이에요. 이의제기를 하면 과태료 부과는 효력을 잃고, 기관이 법원에 알려 재판으로 정해요.',
    basis: '질서위반행위규제법 제20조, 제21조',
  },
  {
    term: '행정심판',
    plain: '행정기관의 위법하거나 부당한 처분을 행정심판위원회에서 다투는 절차예요. 처분이 있음을 안 날부터 90일, 처분이 있었던 날부터 180일 안에 청구해야 해요.',
    basis: '행정심판법 제1조, 제27조 제1항·제3항',
  },
]

/** The entries whose term appears in the texts, in the order they first appear. */
export function termsIn(texts: string[], limit = 4): GlossaryEntry[] {
  const text = texts.join('\n')
  return GLOSSARY.map((entry) => ({ entry, at: text.search(entry.pattern ?? entry.term) }))
    .filter((item) => item.at >= 0)
    .sort((a, b) => a.at - b.at)
    .slice(0, limit)
    .map((item) => item.entry)
}
