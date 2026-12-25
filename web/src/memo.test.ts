import { describe, expect, it } from 'vitest'
import { consultMemo } from './memo'
import type { CaseState, Citation, QueryResult, Turn } from './types'

function citation(fields: Partial<Citation>): Citation {
  return {
    number: 1,
    chunk_id: 'chunk',
    found_by: 'vector',
    cited_in_answer: true,
    verified: false,
    document_title: '근로기준법',
    article_number: '제28조',
    section_path: '',
    effective_date: '2021-05-18',
    scheduled: false,
    source_path: '',
    source_url: '',
    text: '',
    authority_type: 'statute',
    ...fields,
  }
}

function result(answer: string | null, citations: Citation[]): QueryResult {
  return {
    status: 'ANSWERED',
    answer,
    trust: {
      trust_score: 0.72,
      threshold: 0.45,
      label: 'sufficient',
      relevance: 0.6,
      distinctiveness: 0.5,
      agreement: 0.5,
      authority: 1,
      exact_match: false,
      guessed: 0.8,
      reasons: [],
    },
    citations,
    user_reasons: [],
    suggested_questions: [],
    audit_id: 'audit',
    trajectory: [],
    interpretation: null,
    verification: null,
  }
}

const ANSWER = [
  '**결론** 정당한 이유 없이 해고됐다면 노동위원회에 부당해고 구제신청을 할 수 있습니다. [1]',
  '- 해고일부터 3개월 안에 해야 합니다. [1, 2]',
  '**내 경우 달라지는 조건** 일하는 사람이 5명 미만이면 적용되지 않습니다. [2]',
  '**근거** 근로기준법 제28조 제2항: "구제신청은 부당해고등이 있었던 날부터 3개월 이내에 하여야 한다." [1]',
  '**확인하지 못한 부분**',
  '1. 해고 사유가 취업규칙에 있는지는 근거에 없습니다.',
  '2. **통상임금**이 얼마인지는 근거에 없습니다. [3]',
].join('\n')

const caseState: CaseState = {
  issue: 'dismissal',
  issue_label: '해고',
  domain: 'labor',
  question: '회사에서 갑자기 해고됐어요. 구제받을 수 있나요?',
  facts: {},
  fact_list: [],
  asked: [],
  rounds: 1,
  answered: true,
}

const FIRST_STEP = '사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요.'

const turn: Turn = {
  id: 1,
  question: '해고 통보일: 2026-10-16',
  askedAt: 0,
  caseFacts: [
    { id: 'dismissal_date', label: '해고 통보일', value: '2026-10-16' },
    { id: 'monthly_wage', label: '월급(세전)', value: '2500000' },
    // Four digits or fewer is not taken for an amount.
    { id: 'weekly_hours', label: '주 근무시간', value: '40' },
    { id: 'workplace_size', label: '사업장 인원', value: '5명 이상' },
  ],
  plan: {
    diagnosis: ['5명 이상 사업장이라 부당해고 구제신청을 할 수 있습니다(근로기준법 제11조, 제28조).'],
    steps: [
      {
        text: FIRST_STEP,
        basis: '근로기준법 제28조',
        deadline: '2027-01-18까지(해고일부터 3개월인 2027-01-16이 주말이라 그다음 평일, 민법 제161조)',
      },
      { text: '30일 전에 해고를 예고받지 못했다면 해고예고수당을 회사에 청구하세요.', basis: '근로기준법 제26조', deadline: '' },
      { text: '대한법률구조공단에 상담하세요.', basis: '', deadline: '' },
    ],
    articles: [],
  },
  checked: [`step:${FIRST_STEP}`, 'item:해고통지서 사본'],
  result: result(ANSWER, [
    citation({ number: 1, article_number: '제28조' }),
    citation({ number: 2, article_number: '제11조', verified: true }),
    // Cited twice (two versions): listed once.
    citation({ number: 3, article_number: '제28조', chunk_id: 'older' }),
    citation({
      number: 4,
      authority_type: 'precedent',
      document_title: '부당해고구제재심판정취소',
      article_number: '',
      court: '대법원',
      decision_date: '1991-02-26',
      case_number: '90다6576',
      verified: true,
    }),
    // Not used by the answer: left out.
    citation({ number: 5, article_number: '제23조', cited_in_answer: false }),
  ]),
}

describe('consultMemo', () => {
  it('writes the whole memo for a case answer with sources, a plan and ticked items', () => {
    const memo = consultMemo(turn, caseState, ['해고통지서 사본', '근로계약서', '급여 명세서'], new Date(2026, 10, 21))
    expect(memo).toBe(
      [
        '상담 준비 메모',
        '작성일 2026-11-21',
        '※ 법률 상담에 가져가려고 정리한 참고용 메모예요. 법률 자문이 아니에요.',
        '',
        '■ 상담하고 싶은 일',
        '분야: 해고',
        '내가 쓴 질문: 회사에서 갑자기 해고됐어요. 구제받을 수 있나요?',
        '',
        '■ 내가 알려 준 사실',
        '- 해고 통보일: 2026-10-16',
        '- 월급(세전): 2,500,000원',
        '- 주 근무시간: 40',
        '- 사업장 인원: 5명 이상',
        '',
        '■ 내 경우 판단 (법 조문에 위 사실을 대입한 일반 안내)',
        '- 5명 이상 사업장이라 부당해고 구제신청을 할 수 있습니다(근로기준법 제11조, 제28조).',
        '',
        '■ 할 일과 기한',
        '[했음] 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요. (2027-01-18까지(해고일부터 3개월인 2027-01-16이 주말이라 그다음 평일, 민법 제161조), 근거: 근로기준법 제28조)',
        '2. 30일 전에 해고를 예고받지 못했다면 해고예고수당을 회사에 청구하세요. (근거: 근로기준법 제26조)',
        '3. 대한법률구조공단에 상담하세요.',
        '',
        '■ 답변의 결론',
        '정당한 이유 없이 해고됐다면 노동위원회에 부당해고 구제신청을 할 수 있습니다.',
        '해고일부터 3개월 안에 해야 합니다.',
        '',
        // Those a reader confirmed come first.
        '■ 답변이 근거로 쓴 조문·판례',
        '- 근로기준법 제11조',
        '- 90다6576',
        '- 근로기준법 제28조',
        '',
        '■ 챙겨 갈 자료',
        '[있음] 해고통지서 사본',
        '[ ] 근로계약서',
        '[ ] 급여 명세서',
        '',
        '■ 상담 때 물어볼 것',
        '- 답변이 자료로 확인하지 못했다고 한 점: 해고 사유가 취업규칙에 있는지는 근거에 없습니다.',
        '- 답변이 자료로 확인하지 못했다고 한 점: 통상임금이 얼마인지는 근거에 없습니다.',
        '- 제 경우 가장 먼저 해야 할 일과 기한이 위와 같은가요?',
        '- 가져온 자료로 충분한가요? 더 필요한 자료가 있나요?',
        '- 드는 비용과, 비용이나 소송을 지원받을 수 있는 제도가 있나요?',
        '',
        '■ 메모',
        '- ',
        '- ',
        // The memo is trimmed at the end, so the last blank line loses its space.
        '-',
      ].join('\n'),
    )
  })

  it('leaves out the sections it has nothing for', () => {
    const plain: Turn = { id: 2, question: '민법 제750조가 무슨 뜻인가요?', askedAt: 0 }
    const memo = consultMemo(plain, null, [], new Date(2026, 0, 5))
    expect(memo.split('\n■ ').map((part) => part.split('\n')[0])).toEqual([
      '상담 준비 메모',
      '상담하고 싶은 일',
      '상담 때 물어볼 것',
      '메모',
    ])
    expect(memo).toContain('작성일 2026-01-05')
    // No case: the person's own question, and no field.
    expect(memo).toContain('■ 상담하고 싶은 일\n내가 쓴 질문: 민법 제750조가 무슨 뜻인가요?\n')
    expect(memo).not.toContain('분야:')
    // No steps: the general question instead of checking them.
    expect(memo).toContain('- 제 경우 어떤 법이 적용되고, 무엇부터 하면 되나요? 기한이 있나요?')
  })

  it('uses the turn\'s question when the case has none', () => {
    const memo = consultMemo({ ...turn, result: undefined }, { ...caseState, question: '' }, [])
    expect(memo).toContain('내가 쓴 질문: 해고 통보일: 2026-10-16')
  })

  it('has no conclusion for an answer without headings, but still lists its sources', () => {
    const free = result('민법 제750조에 따라 손해를 배상해야 합니다. [1]', [citation({ document_title: '민법', article_number: '제750조' })])
    const memo = consultMemo({ id: 3, question: '손해배상', askedAt: 0, result: free }, null, [])
    expect(memo).not.toContain('■ 답변의 결론')
    expect(memo).toContain('■ 답변이 근거로 쓴 조문·판례\n- 민법 제750조\n')
    expect(memo).not.toContain('확인하지 못했다고 한 점')
  })

  it('lists at most six sources', () => {
    const many = Array.from({ length: 8 }, (_, index) => citation({ number: index + 1, article_number: `제${index + 1}조` }))
    const memo = consultMemo({ id: 4, question: '질문', askedAt: 0, result: result(ANSWER, many) }, null, [])
    const sources = memo.split('■ 답변이 근거로 쓴 조문·판례\n')[1].split('\n\n')[0].split('\n')
    expect(sources).toEqual(['- 근로기준법 제1조', '- 근로기준법 제2조', '- 근로기준법 제3조', '- 근로기준법 제4조', '- 근로기준법 제5조', '- 근로기준법 제6조'])
  })

  it('has no answer sections for a turn without a result, and no null answer breaks it', () => {
    const memo = consultMemo({ ...turn, result: undefined }, caseState, [])
    expect(memo).toContain('■ 할 일과 기한')
    expect(memo).not.toContain('■ 답변')
    expect(memo).not.toContain('■ 챙겨 갈 자료')
    expect(() => consultMemo({ ...turn, result: result(null, []) }, caseState, [])).not.toThrow()
  })
})
