import { termsIn } from '../glossary'
import { Icon } from '../icons'
import type { AnswerSection } from '../answerSections'
import type { CasePlan, Citation } from '../types'
import { AnswerText } from './AnswerText'

interface Props {
  sections: AnswerSection[]
  citations: Citation[]
  selected: number | null
  onOpen: (number: number) => void
  /** The steps the rules made. When there are some, the step card follows right below
   * with every step, deadline and place to get help, so they are not repeated here. */
  plan?: CasePlan | null
}

/** The first screen of an answer: the conclusion, and the answer's own "실무" part when
 * the rules made no steps. The steps, deadlines and where to get help come right below
 * from the rules (plan.py) or the scope notice (scope.py), each shown once. */
export function AnswerOverview({ sections, citations, selected, onOpen, plan }: Props) {
  const conclusion = sections.find((section) => section.key === 'conclusion')
  const steps = plan?.steps ?? []
  const todo = steps.length ? undefined : sections.find((section) => section.key === 'todo')
  const terms = termsIn([conclusion?.body ?? '', ...(steps.length ? steps.map((step) => step.text) : [todo?.body ?? ''])])
  if (!conclusion && !todo && terms.length === 0) return null

  return (
    <section className="overview" aria-label="한눈에 보기">
      {conclusion && (
        <div className="overview__part">
          <h3 className="overview__label">결론</h3>
          <AnswerText text={conclusion.body} citations={citations} selected={selected} onOpen={onOpen} className="overview__conclusion" />
        </div>
      )}

      {todo && (
        <div className="overview__part">
          <h3 className="overview__label">
            <Icon name="check" size={14} /> 지금 할 수 있는 일
          </h3>
          <AnswerText text={todo.body} citations={citations} selected={selected} onOpen={onOpen} />
        </div>
      )}

      {terms.length > 0 && (
        <details className="overview__glossary">
          <summary>
            어려운 말 풀이: {terms.map((entry) => entry.term).join(', ')}
          </summary>
          <dl>
            {terms.map((entry) => (
              <div key={entry.term}>
                <dt>{entry.term}</dt>
                <dd>
                  {entry.plain} <span className="muted small">({entry.basis})</span>
                </dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </section>
  )
}

/** The rest of the answer, folded: the articles quoted, exceptions and what the
 * sources could not answer, for whoever wants the legal detail. */
export function AnswerDetails({
  sections,
  citations,
  selected,
  onOpen,
  shown,
}: {
  sections: AnswerSection[]
  citations: Citation[]
  selected: number | null
  onOpen: (number: number) => void
  /** Sections already on the first screen. */
  shown: Set<string>
}) {
  const rest = sections.filter((section) => !shown.has(section.key))
  if (rest.length === 0) return null
  return (
    <details className="answer-details">
      <summary>
        <Icon name="book" size={16} /> 근거와 예외 자세히 보기
        <span className="muted small"> · {rest.map((section) => section.title).join(', ')}</span>
      </summary>
      {rest.map((section) => (
        <div key={section.key} className="answer-details__part">
          <h4 className="section-label">{section.title}</h4>
          <AnswerText text={section.body} citations={citations} selected={selected} onOpen={onOpen} />
        </div>
      ))}
    </details>
  )
}
