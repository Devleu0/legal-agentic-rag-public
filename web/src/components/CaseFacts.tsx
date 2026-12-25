import type { CaseFact } from '../types'

/** "확인한 사실" above an answer: what the answer took as true about the person's case. */
export function CaseFacts({ facts }: { facts?: CaseFact[] }) {
  if (!facts || facts.length === 0) return null
  return (
    <div className="case-facts" aria-label="확인한 사실">
      <span className="case-facts__title">확인한 사실</span>
      {facts.map((fact) => (
        <span key={fact.id} className="case-facts__item">
          {fact.label} <strong>{format(fact)}</strong>
        </span>
      ))}
    </div>
  )
}

function format(fact: CaseFact): string {
  // Money comes back as digits in won.
  return /^\d{5,}$/.test(fact.value) ? `${Number(fact.value).toLocaleString('ko-KR')}원` : fact.value
}
