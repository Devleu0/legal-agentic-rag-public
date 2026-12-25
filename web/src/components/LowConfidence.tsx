import { Icon } from '../icons'
import type { QueryResult } from '../types'

/** Shown above an answer written from weak sources: it is given, but says why to doubt it. */
export function LowConfidence({ result }: { result: QueryResult }) {
  if (!result.low_confidence) return null
  const reasons = result.warnings ?? result.user_reasons ?? []
  return (
    <section className="low-confidence" role="alert">
      <h3>
        <Icon name="alert" size={16} /> 근거가 부족한 답변이에요
      </h3>
      <p>확실한 법률 근거를 찾지 못한 채 쓴 답이라 틀릴 수 있어요. 참고만 하고, 중요한 결정 전에는 꼭 확인해 주세요.</p>
      {reasons.length > 0 && (
        <ul>
          {reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      {result.suggested_action && <p>{result.suggested_action}</p>}
    </section>
  )
}
