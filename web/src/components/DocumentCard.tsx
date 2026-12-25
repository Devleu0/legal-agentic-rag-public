import { useState } from 'react'
import { downloadDocx, textParagraphs } from '../docx'
import { Icon } from '../icons'
import type { CaseDocument } from '../types'

const BLANK = /\[[^\]\n]+\]/g

type Values = Record<string, string>

/** "[반환 기한(예: 이 글을 받은 날부터 7일)]" → label "반환 기한", hint "예: 이 글을 받은 날부터 7일". */
function blankLabel(blank: string): { label: string; hint: string } {
  const inner = blank.slice(1, -1)
  const match = /^(.*?)\s*\((예[:：].*)\)$/.exec(inner)
  return match ? { label: match[1], hint: match[2] } : { label: inner, hint: '' }
}

/** The draft with each blank the person filled put in; the rest left as "[…]". */
function fill(template: string, values: Values): string {
  return template.replace(BLANK, (blank) => values[blank]?.trim() || blank)
}

type OnSave = (document: CaseDocument, text: string) => boolean

/** "문서 초안": drafts filled in code with the confirmed facts (documents.py). The
 * person fills each [빈칸] once (the same blank in every draft at once), edits the
 * wording if they want, and sends it themselves. What is typed stays on this screen
 * unless they keep the draft in "보관함" (this browser only). */
export function DocumentCard({ documents, onSave, requested = false }: { documents?: CaseDocument[]; onSave?: OnSave; requested?: boolean }) {
  const [values, setValues] = useState<Values>({})
  if (!documents || documents.length === 0) return null
  const setValue = (blank: string, value: string) => setValues((current) => ({ ...current, [blank]: value }))
  return (
    <section className="doc-card" aria-label="문서 초안">
      <h4 className="section-label">
        <Icon name="book" size={14} /> {requested ? '요청하신 문서 초안' : '문서 초안'}
      </h4>
      {documents.map((document, index) => (
        <Draft key={document.id} document={document} defaultOpen={requested && index === 0} values={values} onValue={setValue} onSave={onSave} />
      ))}
      <p className="muted small">확인한 사실만 채워 넣은 초안이에요. 빈칸을 채우고 내용을 직접 확인한 뒤 보내세요. 대신 보내 드리지는 않아요.</p>
    </section>
  )
}

interface DraftProps {
  document: CaseDocument
  defaultOpen?: boolean
  /** Blank values shared with the other drafts of the same answer; kept here when absent. */
  values?: Values
  onValue?: (blank: string, value: string) => void
  /** Keep the draft as filled and edited in "보관함"; false when the browser would not keep it. */
  onSave?: OnSave
}

export function Draft({ document, defaultOpen = false, values: shared, onValue, onSave }: DraftProps) {
  const [open, setOpen] = useState(defaultOpen)
  const [template, setTemplate] = useState(document.body)
  const [own, setOwn] = useState<Values>({})
  const [copied, setCopied] = useState(false)
  const [kept, setKept] = useState<'' | 'saved' | 'failed'>('')
  const values = shared ?? own
  const setValue = (blank: string, value: string) => {
    if (onValue) onValue(blank, value)
    else setOwn((current) => ({ ...current, [blank]: value }))
    setKept('')
  }
  const blanks = [...new Set(template.match(BLANK) ?? [])]
  const left = blanks.filter((blank) => !values[blank]?.trim())
  const text = fill(template, values)
  const unfilled = text.match(BLANK) ?? []

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }

  // Printed from a hidden frame holding only the draft, so the page around it is not.
  const print = () => {
    const frame = Object.assign(window.document.createElement('iframe'), { title: '인쇄' })
    frame.style.cssText = 'position:fixed;width:0;height:0;border:0;visibility:hidden'
    window.document.body.append(frame)
    const page = frame.contentDocument
    const view = frame.contentWindow
    if (!page || !view) {
      frame.remove()
      return
    }
    page.open()
    page.write(
      '<!doctype html><meta charset="utf-8"><title></title>' +
        '<style>@page{margin:20mm}body{margin:0;font:11pt/1.8 "Malgun Gothic",sans-serif;color:#000}pre{margin:0;white-space:pre-wrap;font:inherit}</style><pre></pre>',
    )
    page.close()
    page.querySelector('pre')!.textContent = text
    view.focus()
    view.print()
    window.setTimeout(() => frame.remove(), 1000)
  }

  return (
    <div className="doc-card__item">
      <div className="doc-card__head">
        <div>
          <strong>{document.title}</strong>
          <p className="muted small">{document.purpose}</p>
        </div>
        <button type="button" className="button" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? '접기' : '초안 열기'}
        </button>
      </div>
      {open && (
        <>
          {blanks.length > 0 && (
            <fieldset className="doc-card__blanks">
              <legend className="doc-card__sub">
                빈칸 채우기 <span className="muted">({blanks.length - left.length}/{blanks.length})</span>
              </legend>
              {blanks.map((blank) => {
                const { label, hint } = blankLabel(blank)
                return (
                  <label key={blank} className="doc-card__field">
                    <span>{label}</span>
                    <input
                      type="text"
                      value={values[blank] ?? ''}
                      placeholder={hint || label}
                      autoComplete="off"
                      onChange={(event) => setValue(blank, event.target.value)}
                    />
                  </label>
                )
              })}
            </fieldset>
          )}
          <h5 className="doc-card__sub">완성본</h5>
          <div className="doc-card__preview" aria-label={`${document.title} 완성본`}>
            {text.split(BLANK).flatMap((part, index) =>
              index < unfilled.length
                ? [part, <mark key={index} className="doc-card__left">{unfilled[index]}</mark>]
                : [part],
            )}
          </div>
          <p className="small">
            {left.length > 0 ? `남은 빈칸 ${left.length}개는 노란색으로 표시했어요.` : '빈칸을 모두 채웠어요. 보내기 전에 내용을 한 번 더 확인하세요.'}
          </p>
          <div className="doc-card__actions">
            <button
              type="button"
              className="button button--primary"
              onClick={() => downloadDocx(document.title, textParagraphs(text, { titleFirst: true }))}
              title="Word·한글·구글 문서에서 열고 고칠 수 있는 파일(.docx)로 받아요"
            >
              <Icon name="download" size={14} /> 문서 파일로 받기
            </button>
            <button type="button" className="button" onClick={print}>
              인쇄
            </button>
            <button type="button" className="button" onClick={copy}>
              <Icon name={copied ? 'check' : 'copy'} size={14} /> {copied ? '복사했어요' : '복사'}
            </button>
            {onSave && (
              <button type="button" className="button" onClick={() => setKept(onSave(document, text) ? 'saved' : 'failed')}>
                <Icon name={kept === 'saved' ? 'check' : 'bookmark'} size={14} /> {kept === 'saved' ? '보관함에 저장했어요' : '보관함에 저장'}
              </button>
            )}
          </div>
          {kept === 'failed' && <p className="small doc-card__warn">이 브라우저에 저장하지 못했어요. 문서 파일로 받아 두세요.</p>}
          <details className="doc-card__edit">
            <summary>문장 직접 고치기</summary>
            <p className="muted small">대괄호 [ ] 안은 위 빈칸 채우기에서 넣은 값으로 바뀌어요.</p>
            <textarea
              className="doc-card__text"
              aria-label={`${document.title} 초안 문장`}
              value={template}
              onChange={(event) => {
                setTemplate(event.target.value)
                setKept('')
              }}
              rows={14}
            />
            <button type="button" className="link-button" onClick={() => setTemplate(document.body)}>
              처음 문장으로
            </button>
          </details>
          <h5 className="doc-card__sub">보내는 방법</h5>
          <ol className="doc-card__list">
            {document.how_to_send.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ol>
          {document.attachments.length > 0 && (
            <>
              <h5 className="doc-card__sub">함께 챙길 것</h5>
              <ul className="doc-card__list">
                {document.attachments.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  )
}
