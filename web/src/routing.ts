/** Where a typed message goes before it is sent as a question: a plain-language summary
 * of the last answer, or an article shown as-is. Both tests are strict on purpose: a
 * message that fails them is answered as a question, which is never wrong. */

// Longer messages are new questions whatever they say.
const SUMMARY_MAX_LENGTH = 40
// "이 답변을", "위 내용", "그거": what the request points at.
const SUMMARY_OBJECT = /^(?:이|그|위|방금)?(?:답변|답|내용|설명|글|거|것|말)(?:을|를|이|은|는|도)?/
const SUMMARY_FILLER = /좀|다시|조금|한번|더/g
const SUMMARY_HOW = '(?:쉽게|짧게|간단히|간단하게|쉬운말로|한줄로|세줄로)'
const SUMMARY_VERB = '(?:요약|정리|설명|말|얘기|알려|풀어|줄여|간추려)(?:해서|해|서)?'
const SUMMARY_ENDING = '(?:줘요?|주세요|줄래요?|주실래요|주시겠어요|주라|봐요?|부탁(?:해요?|드려요|합니다|드립니다)?|바랍니다)?'
// The whole message is the request: "요약해 줘", "쉽게 설명해 주세요", "간단히 정리해 줘".
const SUMMARY_ASKED = new RegExp(`^(?:${SUMMARY_HOW}+(?:${SUMMARY_VERB})*|(?:요약|간추려|줄여)(?:해서|해|서)?(?:${SUMMARY_VERB})*)${SUMMARY_ENDING}$`)
// Or it only says the answer was too long or hard: "너무 길어요", "무슨 말인지 모르겠어요".
const SUMMARY_COMPLAINT = /^(?:너무(?:길어요?|길다|깁니다|어려워요?|어렵다|어렵습니다)|무슨(?:말|뜻|소리|내용)(?:인지|이야|이에요|인가요)?(?:모르겠어요?|모르겠습니다)?|이해(?:가|를)?(?:안|못)(?:돼요?|가요?|됩니다|하겠어요?|했어요?))$/

/** True when the message asks for the last answer in plain words and nothing else.
 * "전세 계약을 쉽게 해지할 수 있나요?" has "쉽게" in it and is a question: sent as a
 * summary request it got a summary of an unrelated answer. */
export function isSummaryRequest(message: string): boolean {
  if (message.length > SUMMARY_MAX_LENGTH) return false
  const compact = message.replace(/[\s.!?？~,]/g, '').replace(SUMMARY_FILLER, '')
  const request = compact.replace(SUMMARY_OBJECT, '')
  return SUMMARY_ASKED.test(request) || SUMMARY_COMPLAINT.test(compact)
}

// A law's name ("민법", "… 법률", "… 시행령", "… 규칙", "… 조례") then a number, or any
// name then "제N조": "민법 750", "근로기준법 제26조", "주택임대차보호법 제6조의3".
const ARTICLE_ONLY = /^[^\d?？]{1,40}?(?:(?:법|법률|령|규칙|조례)\s*(?:제\s*)?\d+\s*조?|\s*제\s*\d+\s*조)(?:\s*의\s*\d+)?\s*$/

/** True when the message is just a law and an article number, to show the article
 * itself. "보증금 5000" ends in a number too, and is not sent to the article lookup
 * (GET /articles puts the text in the address). */
export function isArticleQuery(message: string): boolean {
  return ARTICLE_ONLY.test(message)
}

// A case number on its own: "2019다12345", "2019 다 12345", "대법원 2019다12345".
const CASE_NUMBER_ONLY = /^(?:[가-힣]{2,10}\s+)?(?:\d{2}|\d{4})\s*[가-힣]{1,4}\s*\d+\s*$/

/** True when the message is just a case number, to show that precedent itself. */
export function isCaseNumberQuery(message: string): boolean {
  return CASE_NUMBER_ONLY.test(message.trim())
}

/** "대법원 2019 다 12345" → "2019다12345". */
export function caseNumberOf(message: string): string {
  return message.replace(/^[가-힣]{2,10}\s+/, '').replace(/\s+/g, '')
}
