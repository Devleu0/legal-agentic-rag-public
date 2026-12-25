import type { PrecedentCard, PrecedentDetail } from './types'

export function precedentHeading(card: Pick<PrecedentCard, 'court' | 'decision_date' | 'case_number'>): string {
  return [card.court, card.decision_date && `${card.decision_date} 선고`, card.case_number].filter(Boolean).join(' ')
}

/** The text a kept precedent holds: the court's own summary and the 주문, as written. */
export function precedentNote(view: PrecedentDetail): string {
  return [
    precedentHeading(view),
    view.document_title,
    ...view.highlights.map((item) => `[${item.heading}]\n${item.text}`),
    ...(view.result.order ? [`[주문]\n${view.result.order}`] : []),
    view.source_url,
  ]
    .filter(Boolean)
    .join('\n\n')
}
