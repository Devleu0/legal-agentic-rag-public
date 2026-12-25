import { useState } from 'react'
import { Icon } from '../icons'
import type { AnswerSummary } from '../types'

interface Props {
  summary: AnswerSummary
  elapsed: number
  /** Keep it in "보관함"; false when the browser would not keep it. */
  onSave: () => boolean
}

/** "쉽게 요약": the answer above in plain words. Written from that answer only, so it
 * points back to the answer and its sources for anything exact. */
export function SummaryCard({ summary, elapsed, onSave }: Props) {
  const [notice, setNotice] = useState('')
  if (summary.text === undefined) {
    return (
      <div className="progress-card" role="status">
        <div className="progress-card__head">
          <Icon name="loader" size={16} className="spin" />
          <strong>쉬운 말로 줄이고 있어요</strong>
          <span className="muted small">{elapsed}초</span>
        </div>
      </div>
    )
  }
  const [headline, ...rest] = summary.text.split('\n').filter((line) => line.trim())
  const lead = headline?.replace(/^한 줄 요약\s*[:：]\s*/, '')

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(summary.text ?? '')
      setNotice('복사했어요.')
    } catch {
      setNotice('복사하지 못했어요.')
    }
  }

  return (
    <section className="summary-card" aria-label="쉽게 요약">
      <h4 className="section-label">
        <Icon name="sparkle" size={14} /> 쉽게 요약
      </h4>
      {lead && <p className="summary-card__lead">{lead}</p>}
      {rest.length > 0 && (
        <ul className="summary-card__list">
          {rest.map((line) => (
            <li key={line}>{line.replace(/^[-•*]\s*/, '')}</li>
          ))}
        </ul>
      )}
      <p className="muted small">
        위 답변에 있는 내용만 쉬운 말로 줄였어요. 기한·금액·조문은 위 답변과 원문으로 확인하세요.
        {summary.dropped ? ` 답변에 없는 숫자가 들어간 문장 ${summary.dropped}개는 뺐어요.` : ''}
      </p>
      <div className="answer-actions">
        <button type="button" className="icon-button" onClick={copy} aria-label="요약 복사" title="요약 복사">
          <Icon name="copy" />
        </button>
        <button
          type="button"
          className="icon-button"
          onClick={() => setNotice(onSave() ? '보관함에 저장했어요.' : '이 브라우저에 저장하지 못했어요.')}
          aria-label="보관함에 저장"
          title="보관함에 저장"
        >
          <Icon name="bookmark" />
        </button>
        <span className="answer-actions__notice" role="status">
          {notice}
        </span>
      </div>
    </section>
  )
}
