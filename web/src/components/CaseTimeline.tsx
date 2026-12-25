import { caseTimeline, isoDay } from '../format'
import { Icon } from '../icons'
import { deadlinesToIcs, futureDeadlines } from '../ics'
import type { CaseFact, CasePlan } from '../types'

const DAY_MS = 24 * 60 * 60 * 1000

/** "사건 흐름": the dates the person confirmed and the deadlines the rules computed, in
 * order around today, so it is plain what has happened and how long is left. */
export function CaseTimeline({ facts, plan }: { facts?: CaseFact[]; plan?: CasePlan | null }) {
  const today = isoDay(new Date())
  const events = caseTimeline(facts, plan, today)
  if (events.length === 0) return null
  const upcoming = futureDeadlines(events, today).length
  return (
    <section className="case-timeline" aria-label="사건 흐름">
      <h4 className="section-label">
        <Icon name="calendar" size={14} /> 사건 흐름
      </h4>
      <ol className="case-timeline__list">
        {events.map((event) => {
          const left = Math.round((Date.parse(`${event.day}T00:00:00`) - Date.parse(`${today}T00:00:00`)) / DAY_MS)
          return (
            <li
              key={`${event.kind}-${event.day}-${event.label}`}
              className={`case-timeline__item case-timeline__item--${event.kind}${event.passed ? ' case-timeline__item--passed' : ''}`}
              aria-current={event.kind === 'today' ? 'date' : undefined}
            >
              <span className="case-timeline__dot" aria-hidden="true" />
              <time dateTime={event.day} className="case-timeline__day">
                {event.day}
              </time>
              <span className="case-timeline__label">
                {event.kind === 'deadline' && <strong className="case-timeline__tag">기한</strong>}
                {event.label}
                {event.kind === 'deadline' && (
                  <span className="case-timeline__left">
                    {event.passed ? '지남' : left === 0 ? '오늘까지' : `${left}일 남음`}
                  </span>
                )}
                {event.basis && <span className="muted small"> · {event.basis}</span>}
              </span>
            </li>
          )
        })}
      </ol>
      <p className="muted small">확인한 날짜와 규칙으로 계산한 기한만 순서대로 놓았어요. 공휴일은 반영하지 않았어요.</p>
      {upcoming > 0 && (
        <a
          className="button button--ghost"
          href={`data:text/calendar;charset=utf-8,${encodeURIComponent(deadlinesToIcs(events))}`}
          download="사건-기한.ics"
        >
          <Icon name="calendar" size={14} /> 기한 모두 달력에 넣기
        </a>
      )}
    </section>
  )
}
