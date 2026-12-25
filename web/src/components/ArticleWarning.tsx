import { Icon } from '../icons'
import type { ArticleCheck, Citation } from '../types'

/** Notes under an answer the reader must not miss, written by the screen rather than
 * left to the answer model: articles no source backs, and sources the answer used
 * that are not yet in force. */
export function ArticleWarning({
  check,
  citations,
  unverified = [],
}: {
  check?: ArticleCheck | null
  citations: Citation[]
  unverified?: string[]
}) {
  const unsupported = [...new Set((check?.unsupported ?? []).map((mention) => `${mention.law} ${mention.article}`))]
  const named = new Set((check?.mentions ?? []).map((mention) => `${mention.law.replace(/\s/g, '')} ${mention.article}`))
  const scheduled = citations.filter(
    (citation) =>
      citation.scheduled &&
      (citation.cited_in_answer || named.has(`${citation.document_title.replace(/\s/g, '')} ${citation.article_number}`)),
  )
  const scheduledNames = [...new Set(scheduled.map((c) => `${c.document_title} ${c.article_number} (${c.effective_date} 시행)`))]

  return (
    <>
      {scheduledNames.length > 0 && (
        <p className="article-warning" role="note">
          <Icon name="alert" size={16} />
          <span>
            답변에 쓴 <strong>{scheduledNames.join(', ')}</strong>
            {' '}조문은 아직 시행 전인 개정 조문이에요. 지금 적용되는 내용과 다를 수 있으니 국가법령정보센터에서 현행 조문을 확인해 주세요.
          </span>
        </p>
      )}
      {unverified.length > 0 && (
        <p className="article-warning" role="note">
          <Icon name="alert" size={16} />
          <span>
            확인되지 않은 날짜·금액이 답변에 있어요: <strong>{unverified.join(', ')}</strong>. 기한이나 금액은 아래 할 일 카드의 계산 값이나 상담 기관에서 확인해 주세요.
          </span>
        </p>
      )}
      {unsupported.length > 0 && (
        <p className="article-warning" role="note">
          <Icon name="alert" size={16} />
          <span>
            찾은 근거에 없는 조문이 답변에 나왔어요: <strong>{unsupported.join(', ')}</strong>. 이 부분은 원문을 직접 확인해 주세요.
          </span>
        </p>
      )}
    </>
  )
}
