import { useEffect, useState } from 'react'
import { draftDocument, fetchTemplates, INVALID } from '../api'
import { Icon } from '../icons'
import type { CaseDocument, DocumentField, DocumentTemplate } from '../types'
import { Draft } from './DocumentCard'

interface Props {
  onSave: (document: CaseDocument, text: string) => boolean
}

/** "문서 만들기": pick a draft, answer a short form, get the draft filled in code
 * (forms.py). Names and addresses stay as [빈칸] filled on this screen only. */
export function DocumentsView({ onSave }: Props) {
  const [templates, setTemplates] = useState<DocumentTemplate[] | null>(null)
  const [error, setError] = useState('')
  const [chosen, setChosen] = useState<DocumentTemplate | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    fetchTemplates()
      .then((data) => setTemplates(data.templates))
      .catch((reason: Error) => setError(reason.message))
  }, [attempt])

  if (chosen) return <TemplateForm key={chosen.id} template={chosen} onBack={() => setChosen(null)} onSave={onSave} />

  const groups = [...new Set((templates ?? []).map((template) => template.group))]
  return (
    <div className="documents">
      <h2 className="documents__title">문서 만들기</h2>
      <p className="documents__lead">
        필요한 서류를 고르고 몇 가지만 적으면 초안을 만들어 드려요. 정해진 틀에 적은 내용을 그대로 넣을 뿐, AI가 내용을 지어내지 않아요.
      </p>
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
          <button
            type="button"
            className="button notice__retry"
            onClick={() => {
              setError('')
              setAttempt((count) => count + 1)
            }}
          >
            <Icon name="refresh" size={14} /> 다시 불러오기
          </button>
        </div>
      )}
      {!templates && !error && <p className="muted">서류 목록을 불러오고 있어요.</p>}
      {groups.map((group) => (
        <section key={group}>
          <h3 className="section-label">{group}</h3>
          <div className="documents__grid">
            {templates!
              .filter((template) => template.group === group)
              .map((template) => (
                <button key={template.id} type="button" className="documents__pick" onClick={() => setChosen(template)}>
                  <strong>{template.title}</strong>
                  <span className="muted small">{template.summary}</span>
                </button>
              ))}
          </div>
        </section>
      ))}
      <p className="disclaimer">초안은 참고용이에요. 공식 서식과 비교하고, 어려우면 대한법률구조공단(132)에 도움을 받으세요.</p>
    </div>
  )
}

function TemplateForm({ template, onBack, onSave }: { template: DocumentTemplate; onBack: () => void; onSave: Props['onSave'] }) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [document, setDocument] = useState<CaseDocument | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const make = async () => {
    setBusy(true)
    setError('')
    try {
      setDocument(await draftDocument(template.id, values))
    } catch (reason) {
      // Only a refused value is about the form; a dropped connection is not.
      const message = reason instanceof Error ? reason.message : String(reason)
      setError(message === INVALID ? '초안을 만들지 못했어요. 날짜와 금액을 형식에 맞게 적었는지 확인해 주세요.' : message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="documents">
      <button type="button" className="link-button documents__back" onClick={onBack}>
        <Icon name="chevron-right" size={14} className="flip" /> 서류 목록
      </button>
      <h2 className="documents__title">{template.title}</h2>
      <p className="documents__lead">{template.summary}</p>
      {document ? (
        <div className="doc-card">
          <Draft document={document} defaultOpen onSave={onSave} />
          <button type="button" className="link-button" onClick={() => setDocument(null)}>
            적은 내용 고치기
          </button>
        </div>
      ) : (
        <form
          className="documents__form"
          onSubmit={(event) => {
            event.preventDefault()
            make()
          }}
        >
          <p className="muted small">아는 것만 적으세요. 비워 둔 칸은 초안에 [빈칸]으로 남아요. 이름·주소·주민등록번호는 여기 말고 초안에서 직접 채우세요.</p>
          {template.fields.map((field) => (
            <FieldInput key={field.id} field={field} value={values[field.id] ?? ''} onChange={(value) => setValues({ ...values, [field.id]: value })} />
          ))}
          {error && <div className="notice notice--error">{error}</div>}
          <button type="submit" className="button button--primary" disabled={busy}>
            {busy ? '만드는 중…' : '초안 만들기'}
          </button>
        </form>
      )}
    </div>
  )
}

function FieldInput({ field, value, onChange }: { field: DocumentField; value: string; onChange: (value: string) => void }) {
  const id = `field-${field.id}`
  let input
  if (field.kind === 'choice' || field.kind === 'yes_no') {
    input = (
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">모름 / 고르지 않음</option>
        {field.options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    )
  } else if (field.kind === 'long_text') {
    input = <textarea id={id} rows={6} maxLength={2000} value={value} onChange={(event) => onChange(event.target.value)} />
  } else {
    input = (
      <input
        id={id}
        type={field.kind === 'date' ? 'date' : 'text'}
        inputMode={field.kind === 'number' ? 'numeric' : undefined}
        maxLength={field.kind === 'text' ? 200 : undefined}
        placeholder={field.kind === 'number' ? '예: 3000000' : undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    )
  }
  return (
    <div className="documents__field">
      <label htmlFor={id}>{field.label}</label>
      {input}
      {field.hint && <p className="muted small">{field.hint}</p>}
    </div>
  )
}
