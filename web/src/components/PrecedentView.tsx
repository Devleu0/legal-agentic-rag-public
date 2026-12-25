import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { fetchPrecedent, fetchPrecedentByCase } from '../api'
import { Icon } from '../icons'
import { markedParts, quoteMarks, sourceLines } from '../format'
import type { QuoteMarks } from '../format'
import { precedentHeading, precedentNote } from '../precedent'
import { PrecedentStatus } from './PrecedentStatus'
import { PRECEDENT_LIMITS, dedupeReferences, previewText, visibleItems } from '../precedentFold'
import type { PrecedentCard, PrecedentDetail } from '../types'

export type PrecedentTarget = { documentId: string } | { caseNumber: string }

interface Props {
  target: PrecedentTarget
  /** The sentence an answer quoted from this precedent: marked where it sits in the text. */
  quote?: string
  /** Open another precedent. */
  onOpen: (documentId: string) => void
  /** Look an article up ("민법 제750조"). */
  onLookup: (query: string) => void
  /** Keep a text summary in 보관함; false when the browser would not keep it. */
  onSave?: (title: string, body: string) => boolean
  onBack?: () => void
  /** Nothing can be sent now: the article buttons are disabled. */
  blocked: boolean
}

/** Screen for one precedent (D-69): the court's own summary, the ruling as written, the
 * precedents that cite it or are cited by it, and ones with similar text. */
export function PrecedentView({ target, quote, onOpen, onLookup, onSave, onBack, blocked }: Props) {
  const [view, setView] = useState<PrecedentDetail | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const key = 'documentId' in target ? target.documentId : target.caseNumber
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let current = true
    setView(null)
    setError('')
    setNotice('')
    const load = 'documentId' in target ? fetchPrecedent(target.documentId) : fetchPrecedentByCase(target.caseNumber)
    load
      .then((detail) => current && setView(detail))
      // A missing case number and a dropped connection fail the same way here, so neither is claimed.
      .catch(() => current && setError('이 판례를 불러오지 못했어요. 자료에 없는 사건번호이거나 연결이 잠시 끊겼을 수 있어요.'))
    return () => {
      current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  // Bring the quoted sentence into view once the text is on screen.
  useEffect(() => {
    if (!view || !quote) return
    const mark = root.current?.querySelector('mark')
    if (mark instanceof HTMLElement) {
      mark.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' })
    }
  }, [view, quote])

  if (error) {
    return (
      <div className="precedent-view">
        {onBack && <BackButton onBack={onBack} />}
        <p className="notice notice--error">{error}</p>
      </div>
    )
  }
  if (!view) {
    return (
      <div className="precedent-view" role="status">
        <p className="muted">
          <Icon name="loader" size={16} className="spin" /> 판례를 불러오고 있어요
        </p>
      </div>
    )
  }

  const full = view.sections.find((section) => section.key === 'full')
  const fullLines = full ? sourceLines(full.text) : []
  const fullMarks = quoteMarks(fullLines, quote)
  const save = () => setNotice(onSave?.(`판례 ${view.case_number}`, precedentNote(view)) ? '보관함에 저장했어요.' : '저장하지 못했어요.')

  return (
    <div className="precedent-view" ref={root}>
      {onBack && <BackButton onBack={onBack} />}
      <article className="precedent-card">
        <p className="article-card__meta">
          <span className="badge badge--precedent">판례</span>
          <span>{precedentHeading(view)}</span>
          {view.case_type && <span>{view.case_type}</span>}
        </p>
        <h3>{view.document_title}</h3>
        <PrecedentStatus status={view.status} onOpen={onOpen} />

        <div className="precedent-result">
          <p>
            판결 결과{' '}
            <strong className="precedent-result__label">{view.result.label ?? view.result.unclear_text}</strong>
          </p>
          {view.result.order && <p className="precedent-result__order">{view.result.order}</p>}
          <p className="muted small">
            {view.result.label
              ? '주문을 글자 그대로 읽어 정리한 말이에요. 정확한 내용은 위 주문을 확인하세요.'
              : '주문만으로 결과를 정하기 어려워 그대로 보여 드려요.'}
          </p>
        </div>

        <div className="precedent-view__actions">
          {view.source_url && (
            <a className="button" href={view.source_url} target="_blank" rel="noreferrer">
              국가법령정보센터 원문 <Icon name="external" size={14} />
            </a>
          )}
          {onSave && (
            <button type="button" className="button" onClick={save}>
              <Icon name="bookmark" size={14} /> 보관함에 저장
            </button>
          )}
        </div>
        {notice && (
          <p className="muted small" role="status">
            {notice}
          </p>
        )}
      </article>

      {view.highlights.length > 0 && (
        <section className="precedent-card precedent-highlights">
          <h4>판례 요점</h4>
          <p className="muted small">법원이 판결문에 직접 정리한 판시사항과 판결요지예요.</p>
          {view.highlights.map((item) => (
            <Highlight key={item.heading} heading={item.heading} text={item.text} quote={quote} />
          ))}
        </section>
      )}

      <section className="precedent-card">
        <h4>
          이 판례를 인용한 판례 <span className="muted">{view.cited_by.available ? `${view.cited_by.count.toLocaleString('ko-KR')}건` : ''}</span>
        </h4>
        {!view.cited_by.available ? (
          <p className="muted small">인용 정보를 아직 만들지 않았어요.</p>
        ) : (
          <>
            <p className="muted small">우리가 가진 판례의 참조판례에 적힌 것만 센 수라서, 실제 인용 수보다 적을 수 있어요.</p>
            {view.cited_by.precedents.length === 0 ? (
              <p className="muted small">자료에서 이 판례를 인용한 판례를 찾지 못했어요.</p>
            ) : (
              <CardList cards={view.cited_by.precedents} onOpen={onOpen} limit={PRECEDENT_LIMITS.citedBy} unit="건" />
            )}
          </>
        )}
      </section>

      {view.cites.length > 0 && (
        <section className="precedent-card">
          <h4>이 판례가 인용한 판례</h4>
          <Folded items={view.cites} limit={PRECEDENT_LIMITS.cites} unit="건">
            {(cited) => (
              <li key={`${cited.case_number}-${cited.decision_date}`}>
                {cited.document_id ? (
                  <button type="button" className="link-button" onClick={() => onOpen(cited.document_id!)}>
                    {precedentHeading(cited)}
                  </button>
                ) : (
                  <span>{precedentHeading(cited)}</span>
                )}
                {cited.document_title ? <span className="related-card__sub">{cited.document_title}</span> : <span className="related-card__sub">자료에 없는 판례예요</span>}
              </li>
            )}
          </Folded>
        </section>
      )}

      {view.referenced_articles.length > 0 && (
        <section className="precedent-card">
          <h4>참조조문</h4>
          <ul>
            {dedupeReferences(view.referenced_articles).map((item) => (
              <li key={item.text}>
                <span>{item.text}</span>
                {item.lookups.length > 0 && (
                  <span>
                    {item.lookups.map((query) => (
                      <button key={query} type="button" className="link-button" disabled={blocked} onClick={() => onLookup(query)}>
                        {query} 보기
                      </button>
                    ))}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="precedent-card">
        <h4>비슷한 판례</h4>
        <p className="muted small">글이 비슷한 판례를 컴퓨터가 찾은 것이에요. 법적으로 같은 사건이라는 판단은 아니에요.</p>
        {!view.similar.available ? (
          <p className="muted small">지금은 비슷한 판례를 찾을 수 없어요.</p>
        ) : view.similar.precedents.length === 0 ? (
          <p className="muted small">비슷한 판례를 찾지 못했어요.</p>
        ) : (
          <CardList cards={view.similar.precedents} onOpen={onOpen} limit={PRECEDENT_LIMITS.similar} unit="건" />
        )}
      </section>

      {view.other_matches && view.other_matches.length > 0 && (
        <section className="precedent-card">
          <h4>같은 사건번호의 다른 판결</h4>
          <CardList cards={view.other_matches} onOpen={onOpen} limit={view.other_matches.length} unit="건" />
        </section>
      )}

      {full && (
        <details className="precedent-card precedent-full" open={fullMarks.size > 0}>
          <summary>판결문 전문 보기</summary>
          <Lines lines={fullLines} marks={fullMarks} />
        </details>
      )}
    </div>
  )
}

function BackButton({ onBack }: { onBack: () => void }) {
  return (
    <button type="button" className="link-button precedent-view__back" onClick={onBack}>
      ← 돌아가기
    </button>
  )
}

/** A list that shows its first `limit` items and a button for the rest. */
function Folded<T>({ items, limit, unit, children }: { items: readonly T[]; limit: number; unit: string; children: (item: T) => ReactNode }) {
  const [open, setOpen] = useState(false)
  const { items: shown, hidden } = visibleItems(items, limit, open)
  return (
    <>
      <ul>{shown.map(children)}</ul>
      {(hidden > 0 || (open && items.length > limit)) && (
        <button type="button" className="link-button" onClick={() => setOpen(!open)}>
          {open ? '접기' : `${hidden}${unit} 더 보기`}
        </button>
      )}
    </>
  )
}

function CardList({ cards, onOpen, limit, unit }: { cards: PrecedentCard[]; onOpen: (documentId: string) => void; limit: number; unit: string }) {
  return (
    <Folded items={cards} limit={limit} unit={unit}>
      {(card) => (
        <li key={card.document_id}>
          <button type="button" className="link-button" onClick={() => onOpen(card.document_id)}>
            {precedentHeading(card)}
          </button>
          <span className="related-card__sub">{card.document_title}</span>
        </li>
      )}
    </Folded>
  )
}

/** 판시사항 shows its first items; 판결요지 stays folded to a short first item (the opinions are inside it). */
function Highlight({ heading, text, quote }: { heading: string; text: string; quote?: string }) {
  const lines = sourceLines(text)
  const marks = quoteMarks(lines, quote)
  const textLines = lines.map((line, index) => ({ line, index })).filter(({ line }) => line.kind === 'text')
  const folds = heading === '판결요지'
  const limit = folds ? 0 : PRECEDENT_LIMITS.summaryItems
  // A sentence an answer quoted is never left behind the fold.
  const quotedHidden = textLines.slice(limit).some(({ index }) => marks.has(index))
  const [open, setOpen] = useState(quotedHidden)
  const { items, hidden } = visibleItems(textLines, limit, open)
  const shownIndexes = new Set(items.map(({ index }) => index))
  if (folds) {
    const first = textLines[0]
    return (
      <div>
        <h5>{heading}</h5>
        {open ? (
          <Lines lines={lines} marks={marks} />
        ) : (
          first && <p>{previewText(first.line.text, PRECEDENT_LIMITS.holdingPreviewChars)}</p>
        )}
        {textLines.length > 0 && (
          <button type="button" className="link-button" onClick={() => setOpen(!open)}>
            {open ? `${heading} 접기` : `${heading} 펼치기`}
          </button>
        )}
      </div>
    )
  }
  return (
    <div>
      <h5>{heading}</h5>
      <Lines lines={lines.map((line, index) => (open || shownIndexes.has(index) || line.kind !== 'text' ? line : { kind: 'blank' as const, text: '', indent: 0 }))} marks={marks} />
      {(hidden > 0 || (open && textLines.length > limit)) && (
        <button type="button" className="link-button" onClick={() => setOpen(!open)}>
          {open ? '접기' : `${hidden}개 더 보기`}
        </button>
      )}
    </div>
  )
}

function Lines({ lines, marks }: { lines: ReturnType<typeof sourceLines>; marks: QuoteMarks }) {
  return (
    <>
      {lines.map((line, index) =>
        line.kind === 'blank' ? null : (
          <p key={index} style={{ paddingLeft: `${line.indent}em` }}>
            {markedParts(line.text, marks.get(index)).map(([part, isMarked], partIndex) =>
              isMarked ? (
                <mark key={partIndex} className="source-quote" title="답변이 인용한 문장이에요">
                  {part}
                </mark>
              ) : (
                part
              ),
            )}
          </p>
        ),
      )}
    </>
  )
}
