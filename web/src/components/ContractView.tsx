import { useEffect, useRef, useState } from 'react'
import { checkContract, INVALID, isAbort } from '../api'
import { downloadDocx, type DocxParagraph } from '../docx'
import { ACCEPT, fileKind, HWP_MESSAGE } from '../documentFiles'
import { readFile } from '../documentReader'
import { markedParts, quoteMarks, sourceLines, type QuoteMarks } from '../format'
import { Icon } from '../icons'
import type { ContractBasis, ContractFinding, ContractResult, ContractSeverity } from '../types'

const SEVERITY_TITLES: Record<ContractSeverity, string> = {
  invalid: '효력이 없을 가능성이 큰 조항',
  caution: '불리할 수 있는 조항',
  check: '알아 두면 좋은 조항',
}
const MAX_LENGTH = 30000

/** "계약서 점검": a housing lease contract pasted in, read for the terms the API checks
 * (contract.py). The contract is kept in this screen's state only: not in the browser's
 * storage and not on the server. */
export function ContractView({ initialText = '' }: { initialText?: string }) {
  const [text, setText] = useState(initialText)
  const [result, setResult] = useState<ContractResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const abort = useRef<AbortController | null>(null)
  // Leaving the screen stops a check still running: nobody is left to read it.
  useEffect(() => () => abort.current?.abort(), [])
  const picker = useRef<HTMLInputElement>(null)
  // The contract read from a file (PDF, photo, .docx, .txt): read in this screen and put in
  // the box to look over, kept in state only like the pasted text (D-68).
  const [reading, setReading] = useState('')
  const [fileNote, setFileNote] = useState('')

  const load = async (file: File) => {
    setError('')
    setFileNote('')
    if (fileKind(file.name) === 'hwp') {
      setError(HWP_MESSAGE)
      return
    }
    setReading('읽는 중')
    try {
      const read = await readFile(file, setReading)
      setText(read.text.slice(0, MAX_LENGTH))
      setFileNote(`${file.name}에서 읽은 글이에요. 틀린 글자나 지우고 싶은 개인정보를 고친 뒤 점검하세요.${read.note ? ` ${read.note}` : ''}`)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setReading('')
    }
  }

  const run = async () => {
    abort.current?.abort()
    const controller = new AbortController()
    abort.current = controller
    setBusy(true)
    setError('')
    setResult(null)
    try {
      setResult(await checkContract(text, controller.signal))
    } catch (reason) {
      if (isAbort(reason)) return
      const message = reason instanceof Error ? reason.message : String(reason)
      setError(message === INVALID ? '계약서 조항을 읽지 못했어요. 계약서 본문(조항과 특약)을 붙여 넣었는지 확인해 주세요.' : message)
    } finally {
      if (abort.current === controller) setBusy(false)
    }
  }

  const tooShort = text.trim().length < 20
  return (
    <div className="documents contract">
      <h2 className="documents__title">계약서 점검</h2>
      <p className="documents__lead">
        주택 임대차(전세·월세) 계약서를 붙여 넣으면, 법에 어긋나 효력이 없을 수 있거나 임차인에게 불리한 조항을 찾아 근거 조문과 함께 보여 드려요. 사진이나 PDF로 된 계약서는 파일로 올리면 글자를 읽어 넣어 드려요.
      </p>

      {!result && (
        <form
          className="documents__form"
          onSubmit={(event) => {
            event.preventDefault()
            if (!tooShort && !busy) run()
          }}
        >
          <div className="documents__field">
            <span className="contract__field-head">
              <label htmlFor="contract-text">계약서 내용</label>
              <input
                ref={picker}
                type="file"
                className="sr-only"
                accept={ACCEPT}
                tabIndex={-1}
                aria-hidden="true"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  // The same file can be picked again.
                  event.target.value = ''
                  if (file) load(file)
                }}
              />
              <button type="button" className="button" disabled={!!reading || busy} onClick={() => picker.current?.click()}>
                <Icon name={reading ? 'loader' : 'paperclip'} size={14} className={reading ? 'spin' : undefined} /> {reading || '파일에서 불러오기'}
              </button>
            </span>
            <textarea
              id="contract-text"
              rows={10}
              value={text}
              maxLength={MAX_LENGTH}
              placeholder={'제1조 (보증금과 차임) …\n제2조 (임대차기간) …\n\n[특약사항]\n1. …'}
              onChange={(event) => setText(event.target.value)}
            />
            {fileNote && <p className="attach__notice">{fileNote}</p>}
            <p className="muted small">
              계약서 본문과 특약사항을 그대로 붙여 넣으세요. 이름·주소는 지우고 넣어도 돼요. 전화번호·계좌번호·주민등록번호는 가린 뒤 읽고, 계약서는 저장하지 않아요.
            </p>
          </div>
          {error && <div className="notice notice--error">{error}</div>}
          <button type="submit" className="button button--primary" disabled={tooShort || busy}>
            {busy ? '조항을 읽는 중…' : '점검하기'}
          </button>
        </form>
      )}

      {result && <ContractReport result={result} onEdit={() => setResult(null)} />}
      <p className="disclaimer">
        정해진 항목만 확인한 참고용 결과이며 법률 자문이 아니에요. 계약 전에 등기부등본으로 집주인과 근저당을 확인하고, 어려우면 대한법률구조공단(132)에 물어보세요.
      </p>
    </div>
  )
}

function ContractReport({ result, onEdit }: { result: ContractResult; onEdit: () => void }) {
  const clauses = new Map(result.clauses.map((clause) => [clause.number, clause.text]))
  const found = new Set(result.findings.map((finding) => finding.rule))
  const counts = (['invalid', 'caution', 'check'] as const).map((severity) => [severity, result.findings.filter((f) => f.severity === severity).length] as const)

  return (
    <>
      <div className="contract__summary" role="status">
        {result.findings.length === 0 ? (
          <p>
            <Icon name="check" size={16} /> 점검한 {result.rules.length}개 항목에 해당하는 조항은 찾지 못했어요.
          </p>
        ) : (
          <>
            <p>조항 {result.clauses.length}개를 읽고 살펴볼 조항 {result.findings.length}곳을 찾았어요.</p>
            <p className="contract__counts">
              {counts
                .filter(([, count]) => count > 0)
                .map(([severity, count]) => (
                  <span key={severity} className={`contract__count contract__count--${severity}`}>
                    {SEVERITY_TITLES[severity]} {count}
                  </span>
                ))}
            </p>
          </>
        )}
        {result.truncated && <p className="small">계약서가 길어 앞부분만 읽었어요.</p>}
      </div>

      {result.findings.map((finding) => (
        <FindingCard key={`${finding.clause}-${finding.rule}`} finding={finding} clause={clauses.get(finding.clause) ?? ''} />
      ))}

      <details className="contract__rules">
        <summary>점검한 항목 {result.rules.length}개</summary>
        <ul>
          {result.rules.map((rule) => (
            <li key={rule.id}>
              <Icon name={found.has(rule.id) ? 'alert' : 'check'} size={14} className={found.has(rule.id) ? 'contract__hit' : 'contract__ok'} /> {rule.label}
              {found.has(rule.id) ? ' — 해당 조항 있음' : ''}
            </li>
          ))}
        </ul>
        <p className="muted small">이 목록에 없는 문제(집주인 확인, 근저당, 보증보험 등)는 점검하지 않았어요.</p>
      </details>

      <div className="doc-card__actions">
        <button type="button" className="button button--primary" onClick={() => downloadDocx('계약서 점검 결과', reportParagraphs(result))}>
          <Icon name="download" size={14} /> 결과를 문서 파일로 받기
        </button>
        <button type="button" className="button" onClick={onEdit}>
          계약서 고쳐서 다시 점검
        </button>
      </div>
    </>
  )
}

function FindingCard({ finding, clause }: { finding: ContractFinding; clause: string }) {
  const marks = quoteMarks([{ kind: 'text', text: clause, indent: 0 }], finding.quote)
  return (
    <section className={`contract-finding contract-finding--${finding.severity}`} aria-label={finding.label}>
      <header className="contract-finding__head">
        <span className={`contract-finding__tag contract-finding__tag--${finding.severity}`}>{finding.severity_label}</span>
        <h3>{finding.label}</h3>
      </header>
      <blockquote className="contract-finding__clause">
        <span className="muted small">계약서의 이 부분</span>
        <p>{marked(clause, marks.get(0))}</p>
      </blockquote>
      <p>{finding.explanation}</p>
      <p className="contract-finding__action">
        <Icon name="arrow-right" size={14} /> {finding.action}
      </p>
      <div className="contract-finding__basis">
        {finding.basis.map((basis) => (
          <BasisView key={`${basis.law}-${basis.article}`} basis={basis} />
        ))}
      </div>
    </section>
  )
}

function BasisView({ basis }: { basis: ContractBasis }) {
  const name = `${basis.law} ${basis.article}`
  if (!basis.text) return <p className="small">근거: {name}</p>
  const lines = sourceLines(basis.text)
  const marks: QuoteMarks = new Map()
  for (const quote of basis.quotes) {
    for (const [line, spans] of quoteMarks(lines, quote)) marks.set(line, [...(marks.get(line) ?? []), ...spans])
  }
  return (
    <details className="contract-basis">
      <summary>
        근거: <strong>{name}</strong>
        {basis.effective_date && <span className="muted small"> · 시행 {basis.effective_date}</span>}
      </summary>
      <div className="source-card__body">
        {lines.map((line, index) =>
          line.kind === 'blank' ? null : line.kind === 'heading' ? (
            <h4 key={index}>{marked(line.text, marks.get(index))}</h4>
          ) : (
            <p key={index} style={{ paddingLeft: `${line.indent}em` }}>
              {marked(line.text, marks.get(index))}
            </p>
          ),
        )}
      </div>
      {basis.source_url && (
        <a href={basis.source_url} target="_blank" rel="noreferrer" className="small">
          국가법령정보센터 원문 <Icon name="external" size={12} />
        </a>
      )}
    </details>
  )
}

function marked(text: string, spans: [number, number][] | undefined) {
  return markedParts(text, spans).map(([part, isMarked], index) =>
    isMarked ? (
      <mark key={index} className="source-quote">
        {part}
      </mark>
    ) : (
      part
    ),
  )
}

/** The findings as a Word file: each clause, what it means, what to do and the
 * sentences of the articles behind it, to take to the landlord or a counsellor. */
function reportParagraphs(result: ContractResult): DocxParagraph[] {
  const clauses = new Map(result.clauses.map((clause) => [clause.number, clause.text]))
  const paragraphs: DocxParagraph[] = [{ text: '주택 임대차 계약서 점검 결과', style: 'title' }]
  if (result.findings.length === 0) {
    paragraphs.push({ text: `점검한 ${result.rules.length}개 항목에 해당하는 조항은 찾지 못했어요.` })
  }
  for (const finding of result.findings) {
    paragraphs.push(
      { text: `${finding.label} (${finding.severity_label})`, style: 'heading' },
      { text: `계약서 문구: ${clauses.get(finding.clause) ?? ''}` },
      { text: finding.explanation },
      { text: `**할 일:** ${finding.action}` },
      ...finding.basis.map((basis) => ({
        text: `근거: ${basis.law} ${basis.article}${basis.quotes.length ? ` — "${basis.quotes.join(' … ')}"` : ''}`,
      })),
    )
  }
  paragraphs.push(
    { text: '점검한 항목', style: 'heading' },
    ...result.rules.map((rule) => ({ text: `- ${rule.label}` })),
    { text: '' },
    { text: '정해진 항목만 확인한 참고용 결과이며 법률 자문이 아니에요. 법령 원문은 국가법령정보센터에서 확인하세요.' },
  )
  return paragraphs
}
