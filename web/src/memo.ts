import { plainLines, splitAnswer } from './answerSections'
import { answerSources, citationLabel } from './format'
import type { CaseState, Turn } from './types'

const MAX_SOURCES = 6

/** A one-page note to take to free legal counsel (대한법률구조공단, a council's 무료
 * 법률상담): what happened, the facts the person gave, what the rules made of them,
 * the steps and deadlines, the articles the answer rests on, the papers and what to ask.
 *
 * Built in this browser from what is on screen; nothing is sent anywhere and no model
 * writes it. The facts are only those the person gave (case.fact_list), as the drafts
 * do (documents.py): nothing is filled in for them. */
export function consultMemo(turn: Turn, caseState: CaseState | null | undefined, gather: string[], today = new Date()): string {
  const result = turn.result
  const checked = new Set(turn.checked ?? [])
  const lines: string[] = [
    '상담 준비 메모',
    `작성일 ${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`,
    '※ 법률 상담에 가져가려고 정리한 참고용 메모예요. 법률 자문이 아니에요.',
    '',
  ]
  const section = (title: string, body: string[]) => {
    if (body.length === 0) return
    lines.push(`■ ${title}`, ...body, '')
  }

  section('상담하고 싶은 일', [
    ...(caseState?.issue_label ? [`분야: ${caseState.issue_label}`] : []),
    `내가 쓴 질문: ${caseState?.question || turn.question}`,
  ])
  section(
    '내가 알려 준 사실',
    (turn.caseFacts ?? []).map((fact) => `- ${fact.label}: ${/^\d{5,}$/.test(fact.value) ? `${Number(fact.value).toLocaleString('ko-KR')}원` : fact.value}`),
  )
  section(
    '내 경우 판단 (법 조문에 위 사실을 대입한 일반 안내)',
    (turn.plan?.diagnosis ?? []).map((line) => `- ${line}`),
  )
  section(
    '할 일과 기한',
    (turn.plan?.steps ?? []).map((step, index) => {
      const extra = [step.deadline, step.basis && `근거: ${step.basis}`].filter(Boolean).join(', ')
      return `${checked.has(`step:${step.text}`) ? '[했음]' : `${index + 1}.`} ${step.text}${extra ? ` (${extra})` : ''}`
    }),
  )

  if (result?.status === 'ANSWERED') {
    const sections = splitAnswer(result.answer ?? '')
    const conclusion = sections?.find((part) => part.key === 'conclusion')
    section('답변의 결론', conclusion ? plainLines(conclusion.body) : [])
    // Those a reader confirmed answer the question first, as under the answer (TrustBand).
    const confirmed = [...answerSources(result.citations)].sort((a, b) => Number(b.verified) - Number(a.verified))
    const used = [...new Set(confirmed.map(citationLabel))].slice(0, MAX_SOURCES)
    section('답변이 근거로 쓴 조문·판례', used.map((label) => `- ${label}`))
  }

  section(
    '챙겨 갈 자료',
    gather.map((item) => `${checked.has(`item:${item}`) ? '[있음]' : '[ ]'} ${item}`),
  )

  const unknown =
    result?.status === 'ANSWERED'
      ? plainLines(splitAnswer(result.answer ?? '')?.find((part) => part.key === 'unknown')?.body ?? '')
      : []
  section('상담 때 물어볼 것', [
    ...unknown.map((line) => `- 답변이 자료로 확인하지 못했다고 한 점: ${line}`),
    turn.plan?.steps.length
      ? '- 제 경우 가장 먼저 해야 할 일과 기한이 위와 같은가요?'
      : '- 제 경우 어떤 법이 적용되고, 무엇부터 하면 되나요? 기한이 있나요?',
    '- 가져온 자료로 충분한가요? 더 필요한 자료가 있나요?',
    '- 드는 비용과, 비용이나 소송을 지원받을 수 있는 제도가 있나요?',
  ])
  section('메모', ['- ', '- ', '- '])
  return lines.join('\n').trimEnd()
}
