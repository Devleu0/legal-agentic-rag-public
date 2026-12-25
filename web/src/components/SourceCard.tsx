import { forwardRef, useEffect, useRef } from 'react'
import { Icon } from '../icons'
import { AUTHORITY_LABELS, articleName, citationSubtitle, citationTitle, markedParts, quoteMarks, sourceLines } from '../format'
import type { Citation } from '../types'
import { OverruledTag, PrecedentStatus } from './PrecedentStatus'
import { ScheduledTag } from './ScheduledTag'

interface Props {
  citation: Citation
  open: boolean
  full: boolean
  onToggle: () => void
  onToggleFull: () => void
  onLookup?: (query: string) => void
  /** Open the precedent view for a precedent source (D-69). */
  onOpenPrecedent?: (documentId: string, quote?: string) => void
  /** Nothing can be sent now: the lookup button is disabled. */
  blocked?: boolean
}

/** One source in the panel: a row that opens into the text, links and citing precedents. */
export const SourceCard = forwardRef<HTMLElement, Props>(function SourceCard(
  { citation, open, full, onToggle, onToggleFull, onLookup, onOpenPrecedent, blocked },
  ref,
) {
  const lines = sourceLines(citation.text)
  // The card title already names the article, so drop a leading heading that repeats it.
  const body = lines[0]?.kind === 'heading' && citation.article_number && lines[0].text.startsWith(citation.article_number)
    ? lines.slice(1)
    : lines
  const name = articleName(citation.text)
  // The sentence the source was confirmed by, marked where it sits in the text.
  const marks = citation.verified ? quoteMarks(body, citation.quote) : new Map<number, [number, number][]>()
  const bodyRef = useRef<HTMLDivElement>(null)

  // Bring the marked sentence into view when the card opens, or when the full text
  // opens; inside the clamped text the box itself scrolls, since the page does not.
  useEffect(() => {
    if (!open) return
    const box = bodyRef.current
    const mark = box?.querySelector('mark')
    if (!box || !(mark instanceof HTMLElement)) return
    if (full) {
      mark.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' })
    } else {
      box.scrollTop = Math.max(0, mark.offsetTop - 8)
    }
  }, [open, full])
  const subtitle = [
    name || (citation.authority_type === 'precedent' ? citation.document_title : ''),
    citation.section_path,
    citation.authority_type !== 'precedent' ? citationSubtitle(citation) : '',
  ]
    .filter(Boolean)
    .join(' · ')
  const lookup = citation.authority_type !== 'precedent' && citation.article_number
    ? `${citation.document_title} ${citation.article_number}`
    : ''

  return (
    <article ref={ref} className={`source-card${open ? ' source-card--open' : ''}`} aria-label={`근거 ${citation.number}번`}>
      <button type="button" className="source-card__head" aria-expanded={open} onClick={onToggle}>
        <span className="source-number">{citation.number}</span>
        <span className="source-card__titles">
          <span className="source-card__title">{citationTitle(citation)}</span>
          <span className="source-card__meta">
            <span className={`badge badge--${citation.authority_type}`}>{AUTHORITY_LABELS[citation.authority_type] ?? citation.authority_type}</span>
            {citation.verified && <span className="verified-tag" title="질문에 직접 답하는 내용인지 읽고 확인했어요">답과 맞는지 확인함</span>}
            {citation.scheduled && <ScheduledTag date={citation.effective_date} />}
            <OverruledTag status={citation.status} />
            {subtitle && <span>{subtitle}</span>}
            {citation.found_by === 'graph' && <span title="찾은 조문이 가리키는 조문이에요">함께 봐야 할 조문</span>}
            {citation.found_by === 'article' && <span title="질문에 적힌 조문을 바로 찾았어요">질문에 적힌 조문</span>}
            {citation.found_by === 'guessed' && <span title="질문을 법률 용어로 풀어 찾은 조문이에요">뜻이 비슷해 찾은 조문</span>}
            {citation.found_by === 'scoped' && <span title="질문이 속한 법령 안에서 질문과 가장 가까운 조문이에요">같은 법의 조문</span>}
            {citation.found_by === 'web' && <span title="웹 검색이 짚은 조문을 자료에서 찾았어요">웹 검색을 참고해 찾은 조문</span>}
            {citation.found_by === 'title' && <span title="질문한 지역 조례 중 제목이 질문 주제와 맞는 조례예요">우리 지역 조례</span>}
            {citation.found_by === 'reworded' && <span title="질문을 법률 용어로 풀어 쓴 문장과 가장 가까운 판례예요">질문을 풀어 찾은 판례</span>}
          </span>
        </span>
        <Icon name="chevron-down" className="source-card__chevron" />
      </button>

      {open && (
        <div className="source-card__detail">
          <PrecedentStatus status={citation.status} onOpen={onOpenPrecedent ? (documentId) => onOpenPrecedent(documentId) : undefined} compact />
          {citation.quote && (
            <p className="source-card__quote" title="질문에 답하는 문장으로 확인한 부분이에요">
              <strong>답이 되는 문장</strong> {citation.quote}
              {marks.size > 0 && <span className="source-card__quote-hint">아래 원문에 표시했어요</span>}
            </p>
          )}
          {!!citation.annexes?.length && (
            <p className="source-card__annex" title="별표의 표·기준·금액은 자료에 들어 있지 않아요">
              <strong>{citation.annexes.join(', ')}</strong>의 내용(표·기준·금액)은 이 자료에 없어요.
              {citation.source_url ? (
                <>
                  {' '}
                  <a href={citation.source_url} target="_blank" rel="noreferrer">원문 출처</a>에서 확인하세요.
                </>
              ) : (
                ' 국가법령정보센터에서 확인하세요.'
              )}
            </p>
          )}
          {citation.office && (
            <p className="source-card__office">
              <Icon name="pin" size={14} />
              신청·문의: {[citation.office.government, citation.office.department].filter(Boolean).join(' ')}
            </p>
          )}
          <div ref={bodyRef} className={`source-card__body${full ? '' : ' source-card__body--clamped'}`}>
            {body.map((line, index) =>
              line.kind === 'blank' ? null : line.kind === 'heading' ? (
                <h4 key={index}>{marked(line.text, marks.get(index))}</h4>
              ) : (
                <p key={index} style={{ paddingLeft: `${line.indent}em` }}>
                  {marked(line.text, marks.get(index))}
                </p>
              ),
            )}
          </div>
          {!!citation.cited_by_precedents && lookup && onLookup && (
            <button type="button" className="source-card__cited" disabled={blocked} onClick={() => onLookup(lookup)}>
              <Icon name="link" size={16} />
              이 조문을 인용한 판례 {citation.cited_by_precedents.toLocaleString('ko-KR')}건
              <Icon name="chevron-right" size={16} className="source-card__cited-arrow" />
            </button>
          )}
          <div className="source-card__links">
            {citation.source_url && (
              <a href={citation.source_url} target="_blank" rel="noreferrer">
                국가법령정보센터 원문 <Icon name="external" size={14} />
              </a>
            )}
            {citation.authority_type === 'precedent' && citation.document_id && onOpenPrecedent && (
              <button type="button" className="link-button" onClick={() => onOpenPrecedent(citation.document_id!, citation.verified ? citation.quote : undefined)}>
                판례 보기 <Icon name="chevron-right" size={14} />
              </button>
            )}
            <button type="button" className="link-button" onClick={onToggleFull}>
              {full ? '접기' : citation.authority_type === 'precedent' ? '판결문 전체 보기' : '조문 전체 보기'}
            </button>
          </div>
        </div>
      )}
    </article>
  )
})

function marked(text: string, spans: [number, number][] | undefined) {
  return markedParts(text, spans).map(([part, isMarked], index) =>
    isMarked ? (
      <mark key={index} className="source-quote" title="질문에 답하는 문장으로 확인한 부분이에요">
        {part}
      </mark>
    ) : (
      part
    ),
  )
}
