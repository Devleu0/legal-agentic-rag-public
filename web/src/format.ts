import type { AuthorityType, CaseFact, CasePlan, Citation, SavedItem, Trust } from './types'

export const SAVED_KIND: Record<SavedItem['kind'], string> = { document: '문서 초안', summary: '쉬운 요약', answer: '답변', memo: '상담 메모', precedent: '판례' }

export const AUTHORITY_LABELS: Record<AuthorityType, string> = {
  statute: '법령',
  precedent: '판례',
  ordinance: '자치법규',
  administrative_rule: '행정규칙',
  web: '웹 검색',
}

/** "[1] 민법 제750조" for laws, "대법원 1991-02-26 선고 90다6576" for precedents. */
export function citationTitle(citation: Citation): string {
  if (citation.authority_type === 'precedent' && citation.case_number) {
    return [citation.court, citation.decision_date && `${citation.decision_date} 선고`, citation.case_number]
      .filter(Boolean)
      .join(' ')
  }
  return [citation.document_title, citation.article_number].filter(Boolean).join(' ')
}

/** The name a source goes by in the answer: "민법 제750조", or a precedent's case number. */
export function citationLabel(citation: Citation): string {
  if (citation.authority_type === 'precedent') return citation.case_number || citation.document_title
  return [citation.document_title, citation.article_number].filter(Boolean).join(' ')
}

/** "불법행위의 내용" from a chunk starting "##### 제750조 (불법행위의 내용)". */
export function articleName(text: string): string {
  return text.match(/^\s*#*\s*제\s*\d+\s*조(?:\s*의\s*\d+)?\s*\(([^)]*)\)/)?.[1].trim() ?? ''
}

/** 315454 → "31.5만" */
export function manCount(count: number): string {
  return count >= 10_000 ? `${(count / 10_000).toFixed(1).replace(/\.0$/, '')}만` : count.toLocaleString('ko-KR')
}

export function citationSubtitle(citation: Citation): string {
  if (citation.authority_type === 'precedent') return citation.document_title
  // A scheduled date is shown as its own "시행 예정" tag instead.
  return citation.effective_date && !citation.scheduled ? `시행 ${citation.effective_date}` : ''
}

export interface SourceLine {
  kind: 'heading' | 'text' | 'blank'
  text: string
  indent: number
}

/** Turn stored Markdown into plain lines: headings become labels, emphasis and escapes go. */
export function sourceLines(text: string): SourceLine[] {
  return text.split('\n').map((raw) => {
    const heading = raw.match(/^\s{0,3}#{1,6}\s+(.*)$/)
    const clean = (value: string) => value.replace(/\*\*/g, '').replace(/\\([.\-*_#()[\]])/g, '$1')
    if (heading) return { kind: 'heading', text: clean(heading[1]).trim(), indent: 0 }
    if (!raw.trim()) return { kind: 'blank', text: '', indent: 0 }
    const indent = raw.match(/^\s*/)![0].length
    return { kind: 'text', text: clean(raw.trim()), indent: Math.min(Math.floor(indent / 2), 4) }
  })
}

/** Per line of sourceLines(), the [start, end) character ranges to mark. */
export type QuoteMarks = Map<number, [number, number][]>

// Compared without these, as verify.quoted_in compares: spacing, markup, brackets and
// punctuation. Notes like "<개정 2008.2.5>" are skipped too.
const QUOTE_NOISE = /[\s*\\#·ㆍ「」『』"'“”‘’()（）[\].,]/
const QUOTE_NOTE = /<[^<>]{0,200}>/g
// Where a quote may be cut into pieces: after a sentence, before a numbered item.
const QUOTE_PIECE = /(?<=다)\.\s*|\s(?=\d+\\?\.\s)/
// Letters the pieces may skip between them (an item number), as verify.MAX_GAP.
const QUOTE_GAP = 12
const MIN_QUOTE_CHARS = 8

function plainQuote(text: string): string {
  return [...text.replace(QUOTE_NOTE, '')].filter((char) => !QUOTE_NOISE.test(char)).join('')
}

/** Where the quote the source was confirmed by sits in its lines, to be marked.
 * The quote was checked against the source on the server (verify.quoted_in), with
 * spacing, markup and notes aside, so it is found here the same way: the whole quote,
 * or its sentence-sized pieces in order and close together. Empty when not found. */
export function quoteMarks(lines: SourceLine[], quote: string | undefined): QuoteMarks {
  const marks: QuoteMarks = new Map()
  if (!quote) return marks
  // The source's letters without noise, each with the line and column it came from.
  let source = ''
  const where: [number, number][] = []
  lines.forEach((line, lineIndex) => {
    const notes = [...line.text.matchAll(QUOTE_NOTE)].map((match) => [match.index, match.index + match[0].length])
    ;[...line.text].forEach((char, column) => {
      if (QUOTE_NOISE.test(char) || notes.some(([start, end]) => column >= start && column < end)) return
      source += char
      where.push([lineIndex, column])
    })
  })
  const whole = plainQuote(quote)
  if (whole.length < MIN_QUOTE_CHARS) return marks

  let found: [number, number][] = []
  const at = source.indexOf(whole)
  if (at >= 0) {
    found = [[at, at + whole.length]]
  } else {
    const pieces = quote.split(QUOTE_PIECE).map(plainQuote).filter(Boolean)
    if (pieces.length < 2 || pieces.some((piece) => piece.length < 4)) return marks
    for (let start = source.indexOf(pieces[0]); start >= 0 && found.length === 0; start = source.indexOf(pieces[0], start + 1)) {
      const ranges: [number, number][] = [[start, start + pieces[0].length]]
      for (const piece of pieces.slice(1)) {
        const end = ranges[ranges.length - 1][1]
        const next = source.indexOf(piece, end)
        if (next < 0 || next - end > QUOTE_GAP) break
        ranges.push([next, next + piece.length])
      }
      if (ranges.length === pieces.length) found = ranges
    }
  }

  // Each range of letters, as one span per line from its first to its last letter.
  for (const [start, end] of found) {
    const spans = new Map<number, [number, number]>()
    for (const [lineIndex, column] of where.slice(start, end)) {
      const span = spans.get(lineIndex)
      spans.set(lineIndex, span ? [span[0], column + 1] : [column, column + 1])
    }
    for (const [lineIndex, span] of spans) marks.set(lineIndex, [...(marks.get(lineIndex) ?? []), span])
  }
  return marks
}

/** A line's text cut at the marks: [text, marked] parts in order. */
export function markedParts(text: string, spans: [number, number][] | undefined): [string, boolean][] {
  if (!spans?.length) return [[text, false]]
  const parts: [string, boolean][] = []
  let at = 0
  for (const [start, end] of [...spans].sort((a, b) => a[0] - b[0])) {
    if (start > at) parts.push([text.slice(at, start), false])
    if (end > Math.max(start, at)) parts.push([text.slice(Math.max(start, at), end), true])
    at = Math.max(at, end)
  }
  if (at < text.length) parts.push([text.slice(at), false])
  return parts
}

export const TRUST_LABELS: Record<Trust['label'], string> = {
  sufficient: '찾은 자료가 충분해요',
  moderate: '찾은 자료가 보통이에요',
  insufficient: '찾은 자료가 부족해요',
}

/** The sources an answer used; failing that, the ones a model confirmed answer the
 * question; failing that, every source. */
export function answerSources(citations: Citation[]): Citation[] {
  const used = citations.filter((citation) => citation.cited_in_answer)
  if (used.length > 0) return used
  const verified = citations.filter((citation) => citation.verified)
  return verified.length > 0 ? verified : citations
}

/** "법률 2건 · 판례 1건": the sources an answer used (answerSources). */
export function evidenceSummary(citations: Citation[]): string {
  const counts = new Map<AuthorityType, number>()
  for (const citation of answerSources(citations)) {
    counts.set(citation.authority_type, (counts.get(citation.authority_type) ?? 0) + 1)
  }
  return [...counts].map(([type, count]) => `${AUTHORITY_LABELS[type]} ${count}건`).join(' · ')
}

type TrustPartKey = keyof Pick<Trust, 'guessed' | 'relevance' | 'distinctiveness' | 'authority'>

export const TRUST_PARTS: { key: TrustPartKey; label: string; weight: number; help: string }[] = [
  {
    key: 'guessed',
    label: '질문에 맞는 조문',
    weight: 40,
    help: '질문을 법률 용어로 풀어 짚은 조문이 자료에 있고, 질문과 얼마나 가까운지예요.',
  },
  {
    key: 'relevance',
    label: '질문과 가까운 정도',
    weight: 20,
    help: '가장 가까운 문서가 질문과 얼마나 비슷한 내용인지예요.',
  },
  {
    key: 'distinctiveness',
    label: '뚜렷한 정도',
    weight: 20,
    help: '가장 가까운 문서가 같은 종류의 다른 후보보다 얼마나 앞서는지예요.',
  },
  {
    key: 'authority',
    label: '출처 종류',
    weight: 20,
    help: '법률·판례일수록 높고, 행정규칙일수록 낮아요.',
  },
]

/** The last day of a step's deadline ("2027-01-18까지(… 2027-01-16이 주말이라 …)" →
 * 2027-01-18; a window ending "… 2026-10-31 전까지" → 2026-10-30), and whether the
 * deadline says it has passed. Null when it names no date ("해고일부터 3개월 안"). */
export function deadlineDay(deadline: string): { day: string; passed: boolean } | null {
  if (!deadline) return null
  const passed = deadline.includes('지남') || deadline.includes('지났')
  const match = /(\d{4}-\d{2}-\d{2})\s*(전)?까지/.exec(deadline) ?? /(\d{4}-\d{2}-\d{2})/.exec(deadline)
  if (!match) return null
  if (!match[2]) return { day: match[1], passed }
  const day = new Date(`${match[1]}T00:00:00`)
  day.setDate(day.getDate() - 1)
  return { day: isoDay(day), passed }
}

export function isoDay(day: Date): string {
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`
}

export interface TimelineEvent {
  day: string // YYYY-MM-DD
  label: string
  kind: 'fact' | 'today' | 'deadline'
  /** For a deadline: already passed (by the plan's own words, or before today). */
  passed?: boolean
  basis?: string
}

/** The case in date order: the dates the person confirmed (입사일, 해고일, 계약 종료일 …),
 * today, and the deadlines the rules computed (plan.py). Nothing here is new: each
 * date is a confirmed fact or a deadline already worked out in code, so the order is
 * the only thing added. */
export function caseTimeline(facts: CaseFact[] | undefined, plan: CasePlan | null | undefined, today: string): TimelineEvent[] {
  const events: TimelineEvent[] = []
  for (const fact of facts ?? []) {
    if (/^\d{4}-\d{2}-\d{2}$/.test(fact.value)) events.push({ day: fact.value, label: fact.label, kind: 'fact' })
  }
  for (const step of plan?.steps ?? []) {
    const found = deadlineDay(step.deadline)
    if (!found) continue
    events.push({
      day: found.day,
      // The step's first sentence: "노동위원회에 부당해고 구제신청을 합니다".
      label: step.text.split(/(?<=[다요])\.\s/)[0].replace(/\.$/, ''),
      kind: 'deadline',
      passed: found.passed || found.day < today,
      basis: step.basis,
    })
  }
  if (events.length < 2) return []
  events.push({ day: today, label: '오늘', kind: 'today' })
  const order = { fact: 0, today: 1, deadline: 2 }
  return events.sort((a, b) => a.day.localeCompare(b.day) || order[a.kind] - order[b.kind])
}
