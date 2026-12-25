import { useEffect, useState } from 'react'
import { fetchMeta } from './api'
import { AUTHORITY_LABELS } from './format'
import type { AuthorityType, Meta } from './types'

// Highest authority first, the order the answer prefers its sources in.
const ORDER: AuthorityType[] = ['statute', 'precedent', 'ordinance', 'administrative_rule']

let cached: Promise<Meta> | null = null

/** /meta once per page load, shared by the sidebar card and the home screen. */
export function useMeta(): Meta | null {
  const [meta, setMeta] = useState<Meta | null>(null)
  useEffect(() => {
    cached ??= fetchMeta()
    cached.then(setMeta, () => {
      cached = null
    })
  }, [])
  return meta
}

/** "법령·판례·자치법규·행정규칙" */
export function scopeLabels(meta: Meta): string {
  return [...meta.sources]
    .sort((a, b) => ORDER.indexOf(a.authority_type) - ORDER.indexOf(b.authority_type))
    .map((source) => AUTHORITY_LABELS[source.authority_type] ?? source.authority_type)
    .join('·')
}
