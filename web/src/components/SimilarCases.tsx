import { useState } from 'react'
import { Icon } from '../icons'
import { precedentHeading } from '../precedent'
import { PrecedentStatus } from './PrecedentStatus'
import { PRECEDENT_LIMITS, visibleItems } from '../precedentFold'
import type { SimilarCase } from '../types'

interface Props {
  cases?: SimilarCase[]
  /** Open the precedent screen, with the sentence the answer quoted marked when there is one. */
  onOpen: (documentId: string, quote?: string) => void
}

/** Precedents found for the person's situation (D-70): who decided what, as the court wrote it.
 * Found by text likeness to the question, so it is not a forecast for the person's own case.
 * Folded at first, with the count, so the answer stays short (D-78). */
export function SimilarCases({ cases, onOpen }: Props) {
  const [open, setOpen] = useState(false)
  if (!cases?.length) return null
  const { items, hidden } = visibleItems(cases, PRECEDENT_LIMITS.situation, open)
  return (
    <details className="precedent-card similar-cases">
      <summary>
        <Icon name="chevron-down" size={14} /> 내 상황과 비슷한 판례 {cases.length}건
      </summary>
      <p className="muted small">질문과 글이 비슷해 찾은 판례예요. 내 사건도 같은 결과가 나온다는 뜻은 아니에요.</p>
      <ul>
        {items.map((item) => (
          <li key={item.document_id}>
            <button type="button" className="link-button" onClick={() => onOpen(item.document_id, item.quote || undefined)}>
              {precedentHeading(item)}
            </button>
            {item.document_title && <span className="related-card__sub">{item.document_title}</span>}
            <span className="related-card__sub" title={item.result.order || undefined}>
              판결 결과 <strong>{item.result.label ?? '주문을 읽어 보세요'}</strong>
            </span>
            {item.summary && <span className="related-card__sub">{item.summary}</span>}
            <PrecedentStatus status={item.status} onOpen={(documentId) => onOpen(documentId)} compact />
          </li>
        ))}
      </ul>
      {(hidden > 0 || (open && cases.length > PRECEDENT_LIMITS.situation)) && (
        <button type="button" className="link-button" onClick={() => setOpen(!open)}>
          {open ? '접기' : `${hidden}건 더 보기`}
        </button>
      )}
    </details>
  )
}
