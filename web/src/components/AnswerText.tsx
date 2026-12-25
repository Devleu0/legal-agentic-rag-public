import { useRef, useState, type ReactNode } from 'react'
import { tidyAnswer } from '../answerSections'
import { AUTHORITY_LABELS, articleName, citationLabel, citationTitle, sourceLines } from '../format'
import type { Citation } from '../types'

const INLINE = /(\*\*[^*]+\*\*|\[\d+(?:\s*,\s*\d+)*\])/g
const HIDE_DELAY_MS = 150

interface Props {
  text: string
  citations: Citation[]
  selected: number | null
  onOpen: (number: number) => void
  className?: string
}

/** The model's answer: paragraphs, lists, bold, and each [n] shown as the source's name
 * ("민법 제750조"), with a preview on hover and the sources panel on click. */
export function AnswerText({ text, citations, selected, onOpen, className }: Props) {
  const byNumber = new Map(citations.map((citation) => [citation.number, citation]))
  const [preview, setPreview] = useState<{ key: string; page: number } | null>(null)
  const hideTimer = useRef<number | undefined>(undefined)

  const show = (key: string) => {
    window.clearTimeout(hideTimer.current)
    setPreview((current) => (current?.key === key ? current : { key, page: 0 }))
  }
  const hide = () => {
    hideTimer.current = window.setTimeout(() => setPreview(null), HIDE_DELAY_MS)
  }

  const marker = (numbers: number[], key: string) => {
    const found = numbers.map((number) => byNumber.get(number)).filter((citation): citation is Citation => !!citation)
    if (found.length === 0) {
      return (
        <span key={key} className="cite cite--missing" title="이 번호의 근거를 찾지 못했어요">
          확인 안 됨
        </span>
      )
    }
    const first = found[0]
    const open = preview?.key === key
    const current = found[Math.min(preview?.page ?? 0, found.length - 1)]
    return (
      <span
        key={key}
        className="cite-wrap"
        onMouseEnter={() => show(key)}
        onMouseLeave={hide}
        // Focus moving to the preview's own buttons keeps it open, so it can be used from the keyboard.
        onFocus={() => show(key)}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) hide()
        }}
        onKeyDown={(event) => {
          if (event.key === 'Escape' && open) {
            event.stopPropagation()
            setPreview(null)
          }
        }}
      >
        <button
          type="button"
          className={`cite${found.some((citation) => citation.number === selected) ? ' cite--selected' : ''}`}
          onClick={() => onOpen(first.number)}
          aria-expanded={open}
          aria-label={`근거: ${found.map(citationLabel).join(', ')}, 근거 패널에서 열기`}
        >
          {citationLabel(first)}
          {found.length > 1 && <span className="cite__more">+{found.length - 1}</span>}
        </button>
        {open && (
          <span className="cite-preview" role="group" aria-label="근거 미리보기">
            <span className="cite-preview__head">
              <span className="source-number">{current.number}</span>
              <strong>{citationTitle(current)}</strong>
              <span className="muted">{articleName(current.text)}</span>
            </span>
            <span className={`badge badge--${current.authority_type}`}>{AUTHORITY_LABELS[current.authority_type]}</span>
            {current.verified && current.quote ? (
              // The sentence this source was confirmed by, rather than its first lines.
              <span className="cite-preview__text">
                <mark className="source-quote">{current.quote}</mark>
              </span>
            ) : (
              <span className="cite-preview__text">
                {sourceLines(current.text)
                  .filter((line) => line.kind === 'text')
                  .slice(0, 3)
                  .map((line) => line.text)
                  .join(' ')}
              </span>
            )}
            <span className="cite-preview__foot">
              {found.length > 1 ? (
                <span className="cite-preview__pager">
                  <button
                    type="button"
                    className="link-button"
                    aria-label="이전 근거"
                    onClick={() => setPreview({ key, page: (found.indexOf(current) + found.length - 1) % found.length })}
                  >
                    ‹
                  </button>
                  {found.indexOf(current) + 1} / {found.length}
                  <button
                    type="button"
                    className="link-button"
                    aria-label="다음 근거"
                    onClick={() => setPreview({ key, page: (found.indexOf(current) + 1) % found.length })}
                  >
                    ›
                  </button>
                </span>
              ) : (
                <span />
              )}
              <button type="button" className="link-button" onClick={() => onOpen(current.number)}>
                근거 자세히 보기
              </button>
            </span>
          </span>
        )}
      </span>
    )
  }

  const inline = (line: string, key: string): ReactNode[] =>
    line.split(INLINE).map((part, index) => {
      const partKey = `${key}-${index}`
      if (part.startsWith('**') && part.endsWith('**')) return <strong key={partKey}>{part.slice(2, -2)}</strong>
      const numbers = part.match(/^\[(\d+(?:\s*,\s*\d+)*)\]$/)
      if (!numbers) return part
      return marker(numbers[1].split(',').map((value) => Number(value.trim())), partKey)
    })

  return <div className={`answer-text${className ? ` ${className}` : ''}`}>{blocks(tidyAnswer(text)).map((block, index) => drawBlock(block, `${index}`, inline))}</div>
}

const LIST_ITEM = /^\s*(?:[-*]|\d+\.)\s+/

type Block = { kind: 'list'; ordered: boolean; lines: string[] } | { kind: 'heading'; line: string } | { kind: 'text'; lines: string[] }

/** Paragraphs split on blank lines, and within one, runs of list lines apart from the
 * lines around them: "**근거**" followed by "- …" lines on the next lines was drawn as
 * one paragraph with the dashes showing. */
function blocks(text: string): Block[] {
  const result: Block[] = []
  for (const paragraph of text.trim().split(/\n\s*\n/)) {
    const lines = paragraph.split('\n')
    if (lines.length === 1 && /^#{1,6}\s+/.test(lines[0])) {
      result.push({ kind: 'heading', line: lines[0].replace(/^#{1,6}\s+/, '') })
      continue
    }
    let current: Block | null = null
    for (const line of lines) {
      const listed = LIST_ITEM.test(line)
      if (listed && current?.kind === 'list') current.lines.push(line)
      else if (!listed && current?.kind === 'text') current.lines.push(line)
      else {
        current = listed ? { kind: 'list', ordered: /^\s*\d+\./.test(line), lines: [line] } : { kind: 'text', lines: [line] }
        result.push(current)
      }
    }
  }
  return result
}

function drawBlock(block: Block, key: string, inline: (line: string, key: string) => ReactNode[]): ReactNode {
  if (block.kind === 'heading') return <h3 key={key}>{inline(block.line, key)}</h3>
  if (block.kind === 'list') {
    const items = block.lines.map((line, index) => <li key={index}>{inline(line.replace(LIST_ITEM, ''), `${key}-${index}`)}</li>)
    return block.ordered ? <ol key={key}>{items}</ol> : <ul key={key}>{items}</ul>
  }
  return (
    <p key={key}>
      {block.lines.map((line, index) => (
        <span key={index}>
          {index > 0 && <br />}
          {inline(line.replace(/^#{1,6}\s+/, ''), `${key}-${index}`)}
        </span>
      ))}
    </p>
  )
}
