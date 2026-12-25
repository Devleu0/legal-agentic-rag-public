import { useState } from 'react'
import { Icon } from '../icons'
import { tidyAnswer } from '../answerSections'
import { answerSources, citationLabel, evidenceSummary, TRUST_LABELS, TRUST_PARTS } from '../format'
import type { Citation, Trust } from '../types'

const SHOWN_SOURCES = 3

interface Props {
  trust: Trust
  citations: Citation[]
  /** What the sources could not answer, from the answer's own part on it. */
  unknown?: string[]
  /** The answer used facts the person gave (a case). */
  hasFacts?: boolean
  /** The rules made steps for the case, checked against the articles apart from the answer. */
  planned?: boolean
}

/** What the answer was checked against, in words: the sources it rests on and what
 * the person should check for themselves. The score tells whether to answer, not
 * whether the answer is right (ROADMAP 1.4: AUC 0.51 for a right answer), so it is
 * shown only under "판단 기준", never as a percentage. */
export function TrustBand({ trust, citations, unknown = [], hasFacts = false, planned = false }: Props) {
  const [open, setOpen] = useState(false)
  // Those a reader confirmed answer the question come first (verify.py).
  const used = [...new Map(answerSources(citations).map((citation) => [citationLabel(citation), citation])).values()].sort(
    (a, b) => Number(b.verified) - Number(a.verified),
  )
  const names = used.slice(0, SHOWN_SOURCES).map(citationLabel)
  const scheduled = used.filter((citation) => citation.scheduled)
  const checks = [
    // The model adds its own "not legal advice" line; the page already says so under the question box.
    ...unknown.filter((line) => !/법률\s*자문이\s*아닙?니/.test(line)).map(tidyAnswer),
    ...scheduled.map((citation) => `${citationLabel(citation)}은 아직 시행 전인 개정 조문이에요(시행 ${citation.effective_date}). 지금 적용되는 내용과 다를 수 있어요.`),
    hasFacts
      ? '계약서·고지서·문자에 적힌 날짜와 금액이 위 "확인한 사실"과 같은지 확인하세요. 다르면 답이 달라질 수 있어요.'
      : '내 사정이 질문에 적은 것과 조금이라도 다르면 답이 달라질 수 있어요.',
  ]
  return (
    <section className={`trust-band trust-band--${trust.label}`} aria-label="답변이 확인한 근거">
      <div className="trust-band__row">
        <Icon name="shield" size={18} />
        <span className="trust-band__text">
          {names.length > 0 ? (
            <>
              확인하고 답한 근거: <strong>{names.join(', ')}</strong>
              {used.length > names.length && ` 외 ${used.length - names.length}건`}
              {summaryNote(citations)}
            </>
          ) : (
            '답변에 쓴 근거를 아래에서 확인할 수 있어요.'
          )}
        </span>
      </div>
      <div className="trust-band__checks">
        <strong>스스로 확인할 것</strong>
        {/* The answer's "could not confirm" part may say a procedure was not in its sources
            while the steps above name it with an article: they were checked apart (D-79). */}
        {planned && unknown.length > 0 && (
          <p className="trust-band__planned">위 할 일과 기한은 법 조문에 확인한 사실을 넣어 따로 정리한 것이에요. 아래는 답변 글을 쓸 때 찾은 근거로 확인하지 못한 부분이에요.</p>
        )}
        <ul>
          {checks.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>
      <p className="trust-band__note">이 표시는 답이 맞을 확률이 아니라, 어떤 자료를 확인하고 답했는지를 보여 줘요.</p>
      <button type="button" className="link-button trust-band__toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? '판단 기준 접기' : '근거를 판단한 기준 보기'}
      </button>
      {open && <TrustDetails trust={trust} />}
    </section>
  )
}

function summaryNote(citations: Citation[]): string {
  const summary = evidenceSummary(citations)
  return summary ? ` (${summary})` : ''
}

export function TrustDetails({ trust }: { trust: Trust }) {
  return (
    <div className="trust-details">
      <p className="small">
        자료 확인 정도: <strong>{TRUST_LABELS[trust.label]}</strong>
      </p>
      <p className="muted small">
        {trust.exact_match
          ? '질문에 적힌 조문을 자료에서 바로 찾아 가장 높은 점수를 줬어요.'
          : '아래 네 값을 비중대로 더한 점수가 기준보다 낮으면 "근거가 부족한 답변" 경고를 붙여요.'}{' '}
        (이번 점수 {trust.trust_score.toFixed(2)} · 기준 {trust.threshold.toFixed(2)})
      </p>
      {TRUST_PARTS.map((part) => {
        const value = trust[part.key]
        return (
          <div key={part.key}>
            <div className="trust-details__head">
              <span>
                {part.label} <span className="muted">(비중 {part.weight}%)</span>
              </span>
              <span>{value.toFixed(2)}</span>
            </div>
            <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={1} aria-valuenow={value} aria-label={part.label}>
              <div className="meter__fill" style={{ width: `${Math.round(value * 100)}%` }} />
            </div>
            <p className="muted small">{part.help}</p>
          </div>
        )
      })}
    </div>
  )
}
