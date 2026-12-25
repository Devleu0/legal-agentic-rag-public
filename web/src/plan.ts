import { deadlineDay } from './format'
import type { PlanStep } from './types'

/** The last day of a step's deadline for the calendar (format.deadlineDay); '' for a
 * passed one or none. */
export function calendarDay(deadline: string): string {
  const found = deadlineDay(deadline)
  return found && !found.passed ? found.day : ''
}

/** An all-day calendar event on the step's last day, with reminders three days before
 * and on the morning: the agent keeps no account, so the person's own calendar
 * carries the reminder. A data: URL, so nothing is sent anywhere. */
export function calendarFile(step: PlanStep): string {
  const day = calendarDay(step.deadline).replace(/-/g, '')
  const next = new Date(`${calendarDay(step.deadline)}T00:00:00`)
  next.setDate(next.getDate() + 1)
  const end = `${next.getFullYear()}${String(next.getMonth() + 1).padStart(2, '0')}${String(next.getDate()).padStart(2, '0')}`
  const escape = (text: string) => text.replace(/[\\,;]/g, (c) => `\\${c}`).replace(/\n/g, '\\n')
  const summary = escape(`기한: ${step.text.split('.')[0]}`)
  const description = escape([step.text, step.deadline, step.basis && `근거: ${step.basis}`].filter(Boolean).join('\n'))
  const alarm = (trigger: string) =>
    ['BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${summary}`, `TRIGGER:${trigger}`, 'END:VALARM']
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//jinhueng-legal-agent//ko',
    'BEGIN:VEVENT',
    `UID:${day}-${step.text.length}@jinhueng-legal-agent`,
    `DTSTAMP:${new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '')}`,
    `DTSTART;VALUE=DATE:${day}`,
    `DTEND;VALUE=DATE:${end}`,
    `SUMMARY:${summary}`,
    `DESCRIPTION:${description}`,
    ...alarm('-P3D'),
    ...alarm('PT9H'),
    'END:VEVENT',
    'END:VCALENDAR',
  ]
  return `data:text/calendar;charset=utf-8,${encodeURIComponent(lines.join('\r\n'))}`
}

/** "250만", "2,500,000", "1억 2천만" → won; null when it is not an amount. */
export function parseWon(text: string): number | null {
  const compact = text.replace(/[\s,원]/g, '')
  if (/^\d+$/.test(compact)) return Number(compact) || null
  const match = /^(?:(\d+)억)?(?:(\d+)천)?(?:(\d+)백)?(?:(\d+))?(만)?$/.exec(compact)
  if (!match || !compact) return null
  const [, eok, cheon, baek, rest, man] = match
  const small = Number(cheon ?? 0) * 1000 + Number(baek ?? 0) * 100 + Number(rest ?? 0)
  // Said aloud, "1억 2천" means 1억 2천만: after 억, a 천/백 part with no 만 is in 만.
  const inMan = man || (eok && (cheon || baek) && !rest)
  const total = Number(eok ?? 0) * 100_000_000 + small * (inMan ? 10_000 : 1)
  return total > 0 ? total : null
}
