import { describe, expect, it } from 'vitest'
import trustSource from '../../src/legal_agentic_rag/trust.py?raw'
import {
  AUTHORITY_LABELS,
  answerSources,
  articleName,
  caseTimeline,
  citationLabel,
  citationSubtitle,
  citationTitle,
  deadlineDay,
  evidenceSummary,
  isoDay,
  manCount,
  markedParts,
  quoteMarks,
  sourceLines,
  TRUST_LABELS,
  TRUST_PARTS,
} from './format'
import type { CasePlan, Citation } from './types'

function citation(fields: Partial<Citation> = {}): Citation {
  return {
    number: 1,
    chunk_id: 'chunk',
    found_by: 'vector',
    cited_in_answer: false,
    verified: false,
    document_title: '민법',
    article_number: '제750조',
    section_path: '제3편 채권 › 제5장 불법행위',
    effective_date: '2024-05-17',
    scheduled: false,
    source_path: '',
    source_url: '',
    text: '',
    authority_type: 'statute',
    ...fields,
  }
}

const precedent = citation({
  authority_type: 'precedent',
  document_title: '임차보증금반환',
  article_number: '',
  court: '대법원',
  decision_date: '1991-02-26',
  case_number: '90다6576',
})

describe('citation names', () => {
  it('names a law by its title and article, and a precedent by its court, date and case number', () => {
    expect(citationTitle(citation())).toBe('민법 제750조')
    expect(citationTitle(precedent)).toBe('대법원 1991-02-26 선고 90다6576')
    expect(citationTitle({ ...precedent, decision_date: undefined })).toBe('대법원 90다6576')
    // A precedent without a case number falls back to its title.
    expect(citationTitle({ ...precedent, case_number: '' })).toBe('임차보증금반환')
    expect(citationTitle(citation({ article_number: '' }))).toBe('민법')
  })

  it('labels a source as the answer names it', () => {
    expect(citationLabel(citation({ document_title: '주택임대차보호법', article_number: '제3조의3' }))).toBe('주택임대차보호법 제3조의3')
    expect(citationLabel(precedent)).toBe('90다6576')
    expect(citationLabel({ ...precedent, case_number: undefined })).toBe('임차보증금반환')
  })

  it('subtitles a law with its date in force, unless that date is still to come', () => {
    expect(citationSubtitle(citation())).toBe('시행 2024-05-17')
    expect(citationSubtitle(citation({ effective_date: '2027-03-01', scheduled: true }))).toBe('')
    expect(citationSubtitle(citation({ effective_date: '' }))).toBe('')
    expect(citationSubtitle(precedent)).toBe('임차보증금반환')
  })

  it('reads an article\'s name from the start of its chunk', () => {
    expect(articleName('##### 제750조 (불법행위의 내용)\n고의 또는 과실로 인한 위법행위로 …')).toBe('불법행위의 내용')
    expect(articleName('제6조의3(계약갱신 요구 등)')).toBe('계약갱신 요구 등')
    expect(articleName('고의 또는 과실로 인한 위법행위로')).toBe('')
  })

  it('counts documents in 만 above ten thousand', () => {
    expect(manCount(315454)).toBe('31.5만')
    expect(manCount(3906595)).toBe('390.7만')
    expect(manCount(50000)).toBe('5만')
    expect(manCount(9999)).toBe('9,999')
  })
})

describe('sourceLines', () => {
  it('turns stored Markdown into headings, text with indent, and blanks', () => {
    const text = '##### 제3조의3 (임차권등기명령)\n① 임대차가 끝난 후 **보증금**이 반환되지 아니한 경우\n\n    1\\. 임대차계약서\n          2\\. 주민등록'
    expect(sourceLines(text)).toEqual([
      { kind: 'heading', text: '제3조의3 (임차권등기명령)', indent: 0 },
      { kind: 'text', text: '① 임대차가 끝난 후 보증금이 반환되지 아니한 경우', indent: 0 },
      { kind: 'blank', text: '', indent: 0 },
      { kind: 'text', text: '1. 임대차계약서', indent: 2 },
      // Indent is capped at 4.
      { kind: 'text', text: '2. 주민등록', indent: 4 },
    ])
  })
})

describe('quoteMarks and markedParts', () => {
  const article = sourceLines(
    [
      '##### 제26조(해고의 예고)',
      '사용자는 근로자를 해고(경영상 이유에 의한 해고를 포함한다)하려면 적어도 30일 전에 예고를 하여야 하고, <개정 2019. 1. 15.>',
      '30일 전에 예고를 하지 아니하였을 때에는 30일분 이상의 통상임금을 지급하여야 한다. 다만, 다음 각 호의 어느 하나에 해당하는 경우에는 그러하지 아니하다.',
      '    1\\. 근로자가 계속 근로한 기간이 3개월 미만인 경우',
      '    2\\. 천재ㆍ사변, 그 밖의 부득이한 사유로 사업을 계속하는 것이 불가능한 경우',
    ].join('\n'),
  )

  const markedText = (marks: Map<number, [number, number][]>) =>
    [...marks].map(([line, spans]) => spans.map(([start, end]) => article[line].text.slice(start, end)))

  it('marks a quote found whole, across lines, ignoring spacing, punctuation and notes', () => {
    const marks = quoteMarks(article, '적어도 30일 전에 예고를 하여야 하고 30일 전에 예고를 하지 아니하였을 때에는')
    expect([...marks.keys()]).toEqual([1, 2])
    expect(markedText(marks)).toEqual([
      // The note "<개정 …>" sits between the two lines and is skipped.
      ['적어도 30일 전에 예고를 하여야 하고'],
      ['30일 전에 예고를 하지 아니하였을 때에는'],
    ])
  })

  it('marks a quote cut into sentences and items when the pieces are close together', () => {
    // The model's quote skips the item number "1." between the pieces.
    const quote = '다만, 다음 각 호의 어느 하나에 해당하는 경우에는 그러하지 아니하다. 근로자가 계속 근로한 기간이 3개월 미만인 경우'
    const marks = quoteMarks(article, quote)
    expect(markedText(marks)).toEqual([
      ['다만, 다음 각 호의 어느 하나에 해당하는 경우에는 그러하지 아니하다'],
      ['근로자가 계속 근로한 기간이 3개월 미만인 경우'],
    ])
  })

  it('marks nothing for a missing, short or absent quote, or pieces too far apart', () => {
    expect(quoteMarks(article, undefined).size).toBe(0)
    expect(quoteMarks(article, '30일 전에').size).toBe(0)
    expect(quoteMarks(article, '사용자는 근로자에게 임금을 지급하여야 한다').size).toBe(0)
    // Both pieces are in the article, but item 1 lies between them (more than 12 letters).
    expect(quoteMarks(article, '그러하지 아니하다. 천재ㆍ사변, 그 밖의 부득이한 사유로').size).toBe(0)
    expect(quoteMarks(article, '그러하지 아니하다. 근로자가 계속 근로한 기간이').size).toBe(2)
  })

  it('cuts a line into marked and unmarked parts', () => {
    expect(markedParts('보증금을 돌려받을 수 있다', undefined)).toEqual([['보증금을 돌려받을 수 있다', false]])
    expect(markedParts('보증금을 돌려받을 수 있다', [[4, 9]])).toEqual([
      ['보증금을', false],
      [' 돌려받을', true],
      [' 수 있다', false],
    ])
    // Unsorted and overlapping spans are merged in order.
    expect(markedParts('abcdefghij', [[6, 8], [1, 3], [2, 4]])).toEqual([
      ['a', false],
      ['bc', true],
      ['d', true],
      ['ef', false],
      ['gh', true],
      ['ij', false],
    ])
  })
})

describe('answer sources and trust labels', () => {
  const cited = citation({ cited_in_answer: true, document_title: '근로기준법', article_number: '제23조' })
  const verified = citation({ verified: true, document_title: '근로기준법', article_number: '제26조' })
  const other = citation({ document_title: '근로기준법', article_number: '제28조' })

  it('uses the cited sources, else the verified ones, else every source', () => {
    expect(answerSources([cited, verified, other])).toEqual([cited])
    expect(answerSources([verified, other])).toEqual([verified])
    expect(answerSources([other])).toEqual([other])
    expect(answerSources([])).toEqual([])
  })

  it('counts the sources an answer used by kind', () => {
    const citedPrecedent = { ...precedent, cited_in_answer: true }
    expect(evidenceSummary([cited, { ...cited, article_number: '제28조' }, citedPrecedent, verified])).toBe('법령 2건 · 판례 1건')
    expect(evidenceSummary([])).toBe('')
  })

  it('labels each trust level and source kind in words', () => {
    expect(TRUST_LABELS).toEqual({ sufficient: '찾은 자료가 충분해요', moderate: '찾은 자료가 보통이에요', insufficient: '찾은 자료가 부족해요' })
    expect(AUTHORITY_LABELS.administrative_rule).toBe('행정규칙')
  })

  it('shows the same score weights as the backend (trust.WEIGHTS)', () => {
    const weights = /^WEIGHTS = \{([^}]*)\}/m.exec(trustSource)?.[1] ?? ''
    const backend = Object.fromEntries([...weights.matchAll(/"(\w+)": ([\d.]+)/g)].map(([, key, value]) => [key, Math.round(Number(value) * 100)]))
    expect(Object.fromEntries(TRUST_PARTS.map((part) => [part.key, part.weight]))).toEqual(backend)
    expect(Object.keys(backend)).toHaveLength(4)
  })
})

describe('deadlines and the case timeline', () => {
  it('finds the last day of a deadline and whether it has passed', () => {
    expect(deadlineDay('2027-01-18까지(해고일부터 3개월인 2027-01-16이 주말이라 그다음 평일, 민법 제161조)')).toEqual({ day: '2027-01-18', passed: false })
    // A window "… 전까지" ends the day before, across a month.
    expect(deadlineDay('2026-05-01부터 2026-11-01 전까지 (남은 날 30일)')).toEqual({ day: '2026-10-31', passed: false })
    expect(deadlineDay('2027-01-01 전까지')).toEqual({ day: '2026-12-31', passed: false })
    expect(deadlineDay('2026-12-30까지(통지 받은 날부터 60일) (오늘 2027-01-10 기준 지남)')).toEqual({ day: '2026-12-30', passed: true })
    expect(
      deadlineDay('2026-12-30까지(통지 받은 날부터 60일) (오늘 2027-01-02 기준 지났을 수 있음: 마지막 날이 공휴일이었다면 그다음 날까지, 민법 제161조)'),
    ).toEqual({ day: '2026-12-30', passed: true })
    // A date with no "까지" is still the day.
    expect(deadlineDay('계약 종료일 2027-03-31')).toEqual({ day: '2027-03-31', passed: false })
    expect(deadlineDay('해고일부터 3개월 안')).toBeNull()
    expect(deadlineDay('')).toBeNull()
  })

  it('writes a day as YYYY-MM-DD in local time', () => {
    expect(isoDay(new Date(2027, 0, 5))).toBe('2027-01-05')
  })

  const plan: CasePlan = {
    diagnosis: [],
    articles: [],
    steps: [
      {
        text: '사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요. 해고일부터 3개월 안에 해야 합니다.',
        basis: '근로기준법 제28조',
        deadline: '2027-01-18까지(해고일부터 3개월인 2027-01-16이 주말이라 그다음 평일, 민법 제161조)',
      },
      { text: '해고예고수당을 회사에 청구하세요.', basis: '근로기준법 제26조', deadline: '' },
      { text: '임금 체불 진정을 하세요.', basis: '근로기준법 제36조', deadline: '2026-11-01까지' },
    ],
  }

  it('orders confirmed dates, today and deadlines, and marks deadlines before today as passed', () => {
    const facts = [
      { id: 'dismissal_date', label: '해고 통보일', value: '2026-10-16' },
      { id: 'monthly_wage', label: '월급(세전)', value: '2500000' },
      { id: 'start_date', label: '입사일', value: '2024-03-02' },
    ]
    expect(caseTimeline(facts, plan, '2026-11-21')).toEqual([
      { day: '2024-03-02', label: '입사일', kind: 'fact' },
      { day: '2026-10-16', label: '해고 통보일', kind: 'fact' },
      { day: '2026-11-01', label: '임금 체불 진정을 하세요', kind: 'deadline', passed: true, basis: '근로기준법 제36조' },
      { day: '2026-11-21', label: '오늘', kind: 'today' },
      { day: '2027-01-18', label: '사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요', kind: 'deadline', passed: false, basis: '근로기준법 제28조' },
    ])
  })

  it('puts a fact before today, and today before a deadline, on the same day', () => {
    const facts = [{ id: 'contract_end', label: '계약 종료일', value: '2026-11-01' }]
    const events = caseTimeline(facts, { ...plan, steps: [plan.steps[2]] }, '2026-11-01')
    expect(events.map((event) => event.kind)).toEqual(['fact', 'today', 'deadline'])
    // Due today is not passed.
    expect(events[2].passed).toBe(false)
  })

  it('is empty with fewer than two dates, since today alone says nothing', () => {
    expect(caseTimeline([{ id: 'dismissal_date', label: '해고 통보일', value: '2026-10-16' }], null, '2026-11-21')).toEqual([])
    expect(caseTimeline(undefined, undefined, '2026-11-21')).toEqual([])
  })
})
