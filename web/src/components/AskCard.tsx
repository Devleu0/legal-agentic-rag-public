import { useState } from 'react'
import { Icon } from '../icons'
import type { CaseQuestion } from '../types'

const YES_NO = ['네', '아니요', '모르겠어요']

interface Props {
  questions: CaseQuestion[]
  /** False once the conversation moved on; the card then only shows what was asked. */
  active: boolean
  /** Nothing can be sent now (offline): the card keeps its answers but cannot send them. */
  blocked: boolean
  onReply: (answers: Record<string, string>, display: string) => void
  onSkip: () => void
}

/** "정확히 답하려면 몇 가지만 알려 주세요": the facts the answer turns on, each with why. */
export function AskCard({ questions, active, blocked, onReply, onSkip }: Props) {
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const set = (id: string, value: string) => setAnswers((current) => ({ ...current, [id]: value }))
  const filled = questions.filter((question) => answers[question.id]?.trim())

  const submit = () => {
    const picked = Object.fromEntries(filled.map((question) => [question.id, answers[question.id].trim()]))
    const display = filled.map((question) => `${question.label}: ${shown(question, picked[question.id])}`).join(' · ')
    onReply(picked, display)
  }

  return (
    <section className={`ask-card${active ? '' : ' ask-card--past'}`} aria-label="답하기 전에 확인할 것">
      <p className="ask-card__lead">
        <Icon name="help" size={16} />
        정확히 답하려면 몇 가지만 알려 주세요. 모르면 비워 두셔도 돼요.
      </p>
      <ol className="ask-card__list">
        {questions.map((question) => (
          <li key={question.id} className="ask-card__item">
            <p className="ask-card__question">{question.question}</p>
            <p className="ask-card__why">{question.why}</p>
            {active && <Field question={question} value={answers[question.id] ?? ''} onChange={(value) => set(question.id, value)} />}
          </li>
        ))}
      </ol>
      {active && (
        <div className="ask-card__actions">
          <button type="button" className="button button--primary" disabled={blocked || filled.length === 0} onClick={submit}>
            알려 주기
          </button>
          <button type="button" className="link-button" disabled={blocked} onClick={onSkip}>
            건너뛰고 지금 답 받기
          </button>
        </div>
      )}
    </section>
  )
}

function Field({ question, value, onChange }: { question: CaseQuestion; value: string; onChange: (value: string) => void }) {
  const choices = question.kind === 'yes_no' ? YES_NO : question.kind === 'choice' ? question.options : null
  if (choices) {
    return (
      <div className="chips" role="radiogroup" aria-label={question.label}>
        {choices.map((choice) => (
          <button
            key={choice}
            type="button"
            role="radio"
            aria-checked={value === choice}
            className={`chip${value === choice ? ' chip--on' : ''}`}
            onClick={() => onChange(value === choice ? '' : choice)}
          >
            {choice}
          </button>
        ))}
      </div>
    )
  }
  if (question.kind === 'date') {
    return <input type="date" className="ask-card__input" aria-label={question.label} value={value} onChange={(event) => onChange(event.target.value)} />
  }
  return (
    <label className="ask-card__money">
      <input
        className="ask-card__input"
        placeholder="예: 5000만"
        aria-label={question.label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      <span>원</span>
    </label>
  )
}

function shown(question: CaseQuestion, value: string): string {
  return question.kind === 'number' ? `${value}원` : value
}
