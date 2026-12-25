import { useState } from 'react'
import { Icon } from '../icons'
import { AUTHORITY_LABELS, sourceLines } from '../format'
import type { ArticleLookup, ArticleMatch } from '../types'
import { ScheduledTag } from './ScheduledTag'

const PRECEDENTS_FIRST = 3

interface Props {
  lookup: ArticleLookup
  onAsk: (question: string) => void
  /** Open a citing precedent's view (D-69). */
  onOpenPrecedent: (documentId: string) => void
  /** Nothing can be sent now: the buttons that ask are disabled. */
  blocked: boolean
}

/** Screen 05: "민법 750조" typed on its own shows the article itself, no AI answer. */
export function ArticleView({ lookup, onAsk, onOpenPrecedent, blocked }: Props) {
  return (
    <div className="article-view">
      <p className="article-view__lead">
        <Icon name="book" size={16} /> 조문을 바로 찾았어요 · AI 답변 없이 원문을 보여 드려요
      </p>
      {lookup.articles.map((article) => (
        <ArticleBlock key={`${article.title}-${article.article_number}`} article={article} onAsk={onAsk} onOpenPrecedent={onOpenPrecedent} blocked={blocked} />
      ))}
    </div>
  )
}

function ArticleBlock({ article, onAsk, onOpenPrecedent, blocked }: { article: ArticleMatch; onAsk: (question: string) => void; onOpenPrecedent: (documentId: string) => void; blocked: boolean }) {
  const [allPrecedents, setAllPrecedents] = useState(false)
  const [copied, setCopied] = useState(false)
  const version = article.versions[0]
  const lines = sourceLines(version.text)
  // The heading line repeats the title shown above it.
  const body = lines[0]?.kind === 'heading' ? lines.slice(1) : lines
  const name = `${version.document_title} ${article.article_number}`
  const { cited_by: citedBy } = article
  const precedents = allPrecedents ? citedBy.recent_precedents : citedBy.recent_precedents.slice(0, PRECEDENTS_FIRST)

  const copy = async () => {
    const text = body.filter((line) => line.kind !== 'blank').map((line) => line.text).join('\n')
    try {
      await navigator.clipboard.writeText(`${name}${version.heading ? ` (${version.heading})` : ''}\n${text}\n${version.source_url}`)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <>
      <article className="article-card">
        <p className="article-card__meta">
          <span className={`badge badge--${version.authority_type}`}>{AUTHORITY_LABELS[version.authority_type] ?? version.authority_type}</span>
          {version.scheduled ? (
            <ScheduledTag date={version.effective_date} />
          ) : (
            version.effective_date && <span>시행 {version.effective_date}</span>
          )}
        </p>
        {version.section_path && (
          <p className="article-card__path">
            {version.document_title} › {version.section_path}
          </p>
        )}
        <h3 className="article-card__title">
          {name} {version.heading && <span className="article-card__heading">{version.heading}</span>}
        </h3>
        <div className="article-card__body">
          {body.map((line, index) =>
            line.kind === 'blank' ? null : line.kind === 'heading' ? (
              <h4 key={index}>{line.text}</h4>
            ) : (
              <p key={index} style={{ paddingLeft: `${line.indent}em` }}>
                {line.text}
              </p>
            ),
          )}
        </div>
        <div className="article-card__actions">
          <button type="button" className="button button--primary" disabled={blocked} onClick={() => onAsk(`${name}의 내용과 적용되는 경우를 쉽게 설명해 주세요.`)}>
            이 조문에 대해 질문하기
          </button>
          {version.source_url && (
            <a className="button" href={version.source_url} target="_blank" rel="noreferrer">
              국가법령정보센터 원문
            </a>
          )}
          <button type="button" className="icon-button article-card__copy" onClick={copy} aria-label="조문 복사" title={copied ? '복사했어요' : '조문 복사'}>
            <Icon name={copied ? 'check' : 'copy'} />
          </button>
        </div>
        {article.versions.length > 1 && (
          <p className="muted small">같은 조문이 다른 판본 {article.versions.length - 1}개에도 있어요.</p>
        )}
      </article>

      <div className="article-related">
        <section className="related-card">
          <h4>
            <Icon name="link" size={16} /> 이 조문을 인용한 판례
            <span className="muted">{citedBy.precedent_documents.toLocaleString('ko-KR')}건</span>
          </h4>
          {precedents.length === 0 ? (
            <p className="muted small">자료에서 이 조문을 인용한 판례를 찾지 못했어요.</p>
          ) : (
            <ul>
              {precedents.map((precedent) => (
                <li key={precedent.chunk_id}>
                  <button type="button" className="link-button related-card__item" onClick={() => onOpenPrecedent(precedent.document_id)}>
                    <span className="badge badge--precedent">판례</span>{' '}
                    {[precedent.court, precedent.decision_date && `${precedent.decision_date} 선고`, precedent.case_number]
                      .filter(Boolean)
                      .join(' ')}
                  </button>
                  <span className="related-card__sub">{precedent.document_title}</span>
                </li>
              ))}
            </ul>
          )}
          {citedBy.recent_precedents.length > PRECEDENTS_FIRST && (
            <button type="button" className="link-button" onClick={() => setAllPrecedents(!allPrecedents)}>
              {allPrecedents ? '접기' : `최근 판례 ${citedBy.recent_precedents.length}건 보기`} <Icon name="chevron-right" size={14} />
            </button>
          )}
        </section>

        {article.same_chapter.length > 0 && (
          <section className="related-card">
            <h4>
              <Icon name="link" size={16} /> 함께 보는 조문 <span className="muted">같은 장</span>
            </h4>
            <ul>
              {article.same_chapter.map((other) => (
                <li key={other.article_number}>
                  <button type="button" className="link-button related-card__item" disabled={blocked} onClick={() => onAsk(`${other.title} ${other.article_number}`)}>
                    <span className={`badge badge--${version.authority_type}`}>{AUTHORITY_LABELS[version.authority_type]}</span>{' '}
                    {other.title} {other.article_number}
                  </button>
                  {other.heading && <span className="related-card__sub">{other.heading}</span>}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  )
}
