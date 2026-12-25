import { manCount } from '../format'
import { scopeLabels, useMeta } from '../meta'

/** What the answers are drawn from: source types, document count and the newest effective date. */
export function ScopeCard() {
  const meta = useMeta()
  if (!meta?.documents) return null
  return (
    <section className="scope" aria-label="검색 범위">
      <h3>검색 범위</h3>
      <p>
        {scopeLabels(meta)} {manCount(meta.documents)} 건
      </p>
      {meta.latest_effective_date && <p>{meta.latest_effective_date} 시행분까지 반영</p>}
    </section>
  )
}
