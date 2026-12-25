import { useState } from 'react'
import { Icon } from '../icons'
import { answerSources, citationTitle } from '../format'
import type { QueryResult, Rating } from '../types'

interface Props {
  result: QueryResult
  rating?: Rating
  durationMs?: number
  /** Unset while nothing can be sent. */
  onRetry?: () => void
  onRate: (rating: Rating) => Promise<void>
  /** Ask for this answer in plain words; unset while another answer is being written. */
  onSummarize?: () => void
  /** Keep the answer in "보관함"; false when the browser would not keep it. */
  onSave?: () => boolean
}

/** Summarize in plain words, copy with sources, keep, answer again, rate; the answer time on the right. */
export function AnswerActions({ result, rating, durationMs, onRetry, onRate, onSummarize, onSave }: Props) {
  const [notice, setNotice] = useState('')

  const copy = async () => {
    const sources = answerSources(result.citations).map(
      (citation) => `[${citation.number}] ${citationTitle(citation)}${citation.source_url ? ` ${citation.source_url}` : ''}`,
    )
    try {
      await navigator.clipboard.writeText([result.answer ?? '', '', '근거', ...sources].join('\n'))
      setNotice('근거 목록과 함께 복사했어요.')
    } catch {
      setNotice('복사하지 못했어요.')
    }
  }

  const rate = async (choice: Rating) => {
    try {
      await onRate(choice)
      setNotice(choice === 'good' ? '도움이 됐다고 알려 주셨어요. 고마워요.' : '아쉬운 점을 알려 주셨어요. 더 나아지도록 살펴볼게요.')
    } catch {
      setNotice('평가를 보내지 못했어요. 다시 눌러 주세요.')
    }
  }

  const keep = () => setNotice(onSave?.() ? '보관함에 저장했어요. 왼쪽 목록에서 다시 볼 수 있어요.' : '이 브라우저에 저장하지 못했어요.')

  return (
    <div className="answer-actions">
      {onSummarize && (
        // The conclusion above is already in plain words (prompts.ANSWER_LAYOUT); this
        // asks the model once more for a few lines, so it stays a quiet option.
        <button type="button" className="button button--ghost answer-actions__summary" onClick={onSummarize} title="답변 전체를 서너 줄로 줄여요">
          <Icon name="sparkle" size={14} /> 쉽게 요약
        </button>
      )}
      <button type="button" className="icon-button" onClick={copy} aria-label="근거와 함께 복사" title="근거와 함께 복사">
        <Icon name="copy" />
      </button>
      {onSave && (
        <button type="button" className="icon-button" onClick={keep} aria-label="보관함에 저장" title="보관함에 저장">
          <Icon name="bookmark" />
        </button>
      )}
      <button type="button" className="icon-button" onClick={onRetry} disabled={!onRetry} aria-label="다시 답하기" title="다시 답하기">
        <Icon name="refresh" />
      </button>
      <button
        type="button"
        className={`icon-button${rating === 'good' ? ' icon-button--on' : ''}`}
        onClick={() => rate('good')}
        disabled={!!rating}
        aria-pressed={rating === 'good'}
        aria-label="도움이 됐어요"
        title="도움이 됐어요"
      >
        <Icon name="thumbs-up" />
      </button>
      <button
        type="button"
        className={`icon-button${rating === 'bad' ? ' icon-button--on' : ''}`}
        onClick={() => rate('bad')}
        disabled={!!rating}
        aria-pressed={rating === 'bad'}
        aria-label="아쉬워요"
        title="아쉬워요"
      >
        <Icon name="thumbs-down" />
      </button>
      <span className="answer-actions__notice" role="status">
        {notice}
      </span>
      {durationMs !== undefined && <span className="answer-actions__time">답변 {(durationMs / 1000).toFixed(1)}초</span>}
    </div>
  )
}
