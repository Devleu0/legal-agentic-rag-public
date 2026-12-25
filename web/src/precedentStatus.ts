import type { CitationStatus } from './types'

/** "2021-05-18" as courts and laws write it: "2021.5.18". */
export function dotDate(iso: string): string {
  const [year, month, day] = iso.split('-').map(Number)
  return year && month && day ? `${year}.${month}.${day}` : iso
}

/** True when there is something to say: an overruling decision or a changed article. */
export function hasStatus(status: CitationStatus | undefined): status is CitationStatus {
  return !!status && (status.overruled_by.length > 0 || status.changed_articles.length > 0)
}

/** True when a later decision of ours overrules the precedent. */
export function isOverruled(status: CitationStatus | undefined): boolean {
  return !!status && status.overruled_by.length > 0
}

/** One changed article as a short phrase: "근로기준법 제23조(2021.5.18 개정)". The date
 * is the amendment's, which can come before it takes effect. */
export function changedArticleText(article: CitationStatus['changed_articles'][number]): string {
  const when = `${dotDate(article.amended_on)} ${article.repealed ? '삭제' : '개정'}`
  return `${article.law} ${article.article}(${when}${article.scheduled ? ', 아직 시행 전' : ''})`
}

/** The changed articles up to `limit`, and how many more there are. */
export function changedArticleList(status: CitationStatus, limit: number): { shown: string[]; more: number } {
  const all = status.changed_articles.map(changedArticleText)
  return { shown: all.slice(0, limit), more: Math.max(0, all.length - limit) }
}
