import { changedArticleList, dotDate, hasStatus } from '../precedentStatus'
import { precedentHeading } from '../precedent'
import type { CitationStatus } from '../types'

interface Props {
  status?: CitationStatus
  /** Open a precedent in the precedent view. */
  onOpen?: (documentId: string) => void
  /** A short form for lists and source cards: fewer articles, a shorter caveat. */
  compact?: boolean
}

const MAX_OVERRULERS = 3

/** Citator marks (D-73): "뒤집힌 판례" with the decision that overruled it, and the articles
 * amended since the decision. Read by code from court text; shows nothing without them. An
 * amendment is not a verdict: the precedent may still hold, so the wording says "may differ". */
export function PrecedentStatus({ status, onOpen, compact = false }: Props) {
  if (!hasStatus(status)) return null
  const overruled = status.overruled_by
  const articles = changedArticleList(status, compact ? 2 : 6)
  return (
    <div className={`precedent-status${compact ? ' precedent-status--compact' : ''}`}>
      {overruled.length > 0 && (
        <p className="precedent-status__overruled" role="note">
          <strong className="overruled-tag">뒤집힌 판례</strong>{' '}
          {overruled.slice(0, MAX_OVERRULERS).map((by, index) => (
            <span key={by.document_id}>
              {index > 0 && ', '}
              {onOpen ? (
                <button type="button" className="link-button" onClick={() => onOpen(by.document_id)}>
                  {precedentHeading(by)}
                </button>
              ) : (
                precedentHeading(by)
              )}
            </span>
          ))}
          {overruled.length > MAX_OVERRULERS && ` 외 ${overruled.length - MAX_OVERRULERS}건`}에서 이 판례를 변경했어요.{' '}
          <span className="muted">
            {compact
              ? '새 판결과 맞지 않는 범위만 바뀐 것일 수 있어요.'
              : '새 판결의 견해와 "배치되는 범위"에서만 바뀐 것일 수 있어요. 지금도 쓸 수 있는 부분이 있는지는 새 판결을 읽어 확인하세요.'}
          </span>
        </p>
      )}
      {articles.shown.length > 0 && (
        <p className="precedent-status__articles">
          <strong>판결 뒤 바뀐 조문</strong> {articles.shown.join(', ')}
          {articles.more > 0 && ` 외 ${articles.more}개`}.{' '}
          <span className="muted">
            판결 뒤 개정됨, 지금 조문과 다를 수 있어요.{compact ? '' : ' 이 판례가 더는 맞지 않는다는 뜻은 아니에요.'}
          </span>
        </p>
      )}
    </div>
  )
}

/** The short tag for a collapsed source row. */
export function OverruledTag({ status }: { status?: CitationStatus }) {
  if (!status || status.overruled_by.length === 0) return null
  const latest = status.overruled_by[0]
  return (
    <span className="overruled-tag" title={`${dotDate(latest.decision_date)} ${latest.case_number} 판결이 변경했어요`}>
      뒤집힌 판례
    </span>
  )
}
