import { useState } from 'react'
import { Icon } from '../icons'
import type { QueryResult } from '../types'

/** "조문 12건을 찾아 근거 4건을 확인했어요"; opens into how the sources were found. */
export function StatusLine({ result }: { result: QueryResult }) {
  const [open, setOpen] = useState(false)
  const found = result.citations.length
  // Sources the answer marked [n]; failing markers, those it names ("근로기준법 제26조"),
  // and failing those, the ones a reader confirmed.
  const named = new Set(
    (result.article_check?.mentions ?? [])
      .filter((mention) => mention.status === 'source')
      .map((mention) => `${mention.law.replace(/\s/g, '')} ${mention.article}`),
  )
  const used =
    result.citations.filter((citation) => citation.cited_in_answer).length ||
    result.citations.filter((citation) => named.has(`${citation.document_title.replace(/\s/g, '')} ${citation.article_number}`)).length ||
    result.citations.filter((citation) => citation.verified).length
  const answered = result.status === 'ANSWERED' && !result.low_confidence
  const search = result.trajectory?.find((step) => step.step === 'dual_search')
  // Worth showing only when the rewording says something the question did not.
  const understood = !!result.interpretation && result.interpretation.query.trim() !== ''

  return (
    <div className={`status-line${answered ? '' : ' status-line--caution'}`}>
      <button type="button" className="status-line__toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name={answered ? 'check' : 'alert'} size={16} />
        {answered
          ? `자료 ${found}건을 찾아 근거 ${used}건을 확인했어요`
          : `자료 ${found}건을 찾았지만 확실한 근거는 확인하지 못했어요`}
        <Icon name="chevron-down" size={16} className={open ? 'rotate' : undefined} />
      </button>
      {understood && (
        <p className="status-line__understood">
          {/* The model's article list is left out: only the ones found in the data reach the sources. */}
          찾아본 내용: <span>{result.interpretation!.query}</span>
        </p>
      )}
      {open && search && (
        <ol className="status-line__steps">
          {!!search.article_result_count && <li>질문에 적힌 조문을 바로 찾았어요 · {search.article_result_count}건</li>}
          {!!search.guessed_result_count && <li>질문을 법률 용어로 풀어 조문을 찾았어요 · {search.guessed_result_count}건</li>}
          {!!search.scoped_result_count && <li>질문이 속한 법령 안에서 가까운 조문을 더했어요 · {search.scoped_result_count}건</li>}
          <li>법률·판례·기타 자료를 나눠 비슷한 내용을 찾았어요 · {search.vector_result_count ?? 0}건</li>
          {!!search.graph_result_count && <li>찾은 조문이 가리키는 조문을 더했어요 · {search.graph_result_count}건</li>}
          {result.verification && result.verification.checked.length > 0 && (
            <li>
              위쪽 자료 {result.verification.checked.length}건을 읽고 질문에 직접 답하는 {result.verification.supporting.length}건을 확인했어요
            </li>
          )}
          <li>{answered ? `근거를 확인하고 ${used}건으로 답했어요` : '근거가 기준에 못 미쳤지만, 찾은 자료로 답하고 경고를 붙였어요'}</li>
        </ol>
      )}
    </div>
  )
}
