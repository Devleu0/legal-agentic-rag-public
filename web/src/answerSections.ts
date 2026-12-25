/** The parts of an answer, by the headings the answer prompt asks for
 * (prompts.ANSWER_LAYOUT). The answer stays one string on the server, so the
 * article, number and sentence checks and the [n] markers work as before; the screen
 * only splits it to draw the conclusion first and fold the legal detail. */

export type SectionKey = 'conclusion' | 'todo' | 'conditions' | 'basis' | 'unknown'

export interface AnswerSection {
  key: SectionKey
  /** The heading as the answer wrote it ("예외와 준용"). */
  title: string
  body: string
}

// Today's headings, and the resident ones a later answer layout may use.
const TITLES: Record<string, SectionKey> = {
  결론: 'conclusion',
  실무: 'todo',
  '지금 할 일': 'todo',
  '예외와 준용': 'conditions',
  '내 경우 달라지는 조건': 'conditions',
  근거: 'basis',
  '근거로 답할 수 없는 부분': 'unknown',
  '확인하지 못한 부분': 'unknown',
}

const NAMES = Object.keys(TITLES)
  .sort((a, b) => b.length - a.length)
  .map((name) => name.replace(/\s/g, '\\s?'))
  .join('|')
// "**결론** 甲은 …", "**근거**" alone on a line, "## 결론", "**결론:**"
const HEADING = new RegExp(`^[ \\t]*(?:#{1,6}[ \\t]*)?(?:\\*\\*(${NAMES})[ \\t]*:?\\*\\*|(${NAMES})[ \\t]*:?[ \\t]*$)[ \\t]*:?[ \\t]*`, 'gm')

/** The answer's sections in the order written; null when it has no conclusion heading
 * (an older answer, or one the model wrote freely), so it is drawn whole as before. */
export function splitAnswer(text: string): AnswerSection[] | null {
  const marks = [...text.matchAll(HEADING)]
  if (!marks.some((mark) => TITLES[normalize(mark[1] ?? mark[2])] === 'conclusion')) return null
  const sections: AnswerSection[] = []
  const lead = text.slice(0, marks[0].index).trim()
  marks.forEach((mark, index) => {
    const title = normalize(mark[1] ?? mark[2])
    const end = index + 1 < marks.length ? marks[index + 1].index : text.length
    const body = text.slice(mark.index + mark[0].length, end).trim()
    const key = TITLES[title]
    const same = sections.find((section) => section.key === key)
    if (same) same.body = [same.body, body].filter(Boolean).join('\n\n')
    else sections.push({ key, title, body })
  })
  // Anything before the first heading belongs with the conclusion.
  const conclusion = sections.find((section) => section.key === 'conclusion')!
  if (lead) conclusion.body = [lead, conclusion.body].filter(Boolean).join('\n\n')
  return sections.filter((section) => section.body)
}

function normalize(title: string): string {
  const compact = title.replace(/\s/g, '')
  return NAMES ? Object.keys(TITLES).find((name) => name.replace(/\s/g, '') === compact) ?? title : title
}

/** The lines of a section as plain sentences: list marks, bold and [n] markers taken out. */
export function plainLines(body: string): string[] {
  return body
    .split('\n')
    .map((line) =>
      line
        .replace(/^\s*(?:[-*]|\d+\.)\s+/, '')
        .replace(/\*\*/g, '')
        .replace(/\s*\[\d+(?:\s*,\s*\d+)*\]/g, '')
        .trim(),
    )
    .filter(Boolean)
}

// Words from the answer prompt's side ("the sources provided") that read as the system
// talking to itself; the person sees "찾은 근거" instead (D-79). Shown text only: the
// stored answer and the server's checks keep the words as written.
const SYSTEM_WORDS: [RegExp, string][] = [
  [/제공된\s*(근거|자료|조문|문서|판례)/g, '찾은 $1'],
  [/주어진\s*(근거|자료|조문|문서|판례)/g, '찾은 $1'],
]

/** The answer as the person reads it: system words in plain ones, and each [n] that
 * followed a sentence's end kept against that sentence ("없습니다.[3] 또한"), so it is
 * not read as the start of the next one. */
export function tidyAnswer(text: string): string {
  let tidy = text
  for (const [pattern, plain] of SYSTEM_WORDS) tidy = tidy.replace(pattern, plain)
  return tidy.replace(/([.!?。"”')])[ \t]+((?:\[\d+(?:\s*,\s*\d+)*\])+)/g, '$1$2')
}
