import type { TimelineEvent } from './format'

const PRODID = '-//legal-agentic-rag//deadlines//KO'
const NOTE = '규칙으로 계산한 기한이에요. 공휴일은 반영하지 않았으니 해당 기관에 꼭 확인하세요.'
const REMIND_DAYS = [7, 1]
const DAY_MS = 24 * 60 * 60 * 1000

const encoder = new TextEncoder()

/** RFC 5545 text escaping: backslash, comma, semicolon and newlines. */
export function escapeText(text: string): string {
  return text.replace(/[\\,;]/g, (c) => `\\${c}`).replace(/\r?\n/g, '\\n')
}

/** Fold one content line at 75 octets (RFC 5545 3.1), never inside a UTF-8 character.
 * A continuation line starts with one space, which counts toward its 75. */
export function foldLine(line: string): string {
  const parts: string[] = []
  let current = ''
  let size = 0
  for (const char of line) {
    const bytes = encoder.encode(char).length
    const limit = parts.length === 0 ? 75 : 74
    if (size + bytes > limit) {
      parts.push(current)
      current = ''
      size = 0
    }
    current += char
    size += bytes
  }
  parts.push(current)
  return parts.join('\r\n ')
}

const compact = (day: string) => day.replace(/-/g, '')

function nextDay(day: string): string {
  const next = new Date(`${day}T00:00:00Z`)
  next.setUTCDate(next.getUTCDate() + 1)
  return next.toISOString().slice(0, 10)
}

function stamp(now: Date): string {
  return now.toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '')
}

/** A short stable hash, so the same deadline keeps its UID when the file is made again
 * (a calendar then updates the event instead of duplicating it). */
function hash(text: string): string {
  let h = 2166136261
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return (h >>> 0).toString(16).padStart(8, '0')
}

/** The deadlines still ahead (not passed, not before today). */
export function futureDeadlines(events: TimelineEvent[], today: string): TimelineEvent[] {
  return events.filter((event) => event.kind === 'deadline' && !event.passed && event.day >= today)
}

/** One all-day event per deadline still ahead, with reminders 7 and 1 day before when
 * that moment has not passed. Only the deadline's label, its legal basis and a note are
 * written: no facts the person gave (names, amounts, addresses). Built in the browser
 * and never sent anywhere (D-43). */
export function deadlinesToIcs(events: TimelineEvent[], now = new Date()): string {
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', `PRODID:${PRODID}`, 'CALSCALE:GREGORIAN']
  for (const event of futureDeadlines(events, today)) {
    const summary = escapeText(`기한: ${event.label}`)
    const description = escapeText([event.basis && `근거: ${event.basis}`, NOTE].filter(Boolean).join('\n'))
    lines.push(
      'BEGIN:VEVENT',
      `UID:${compact(event.day)}-${hash(event.label)}@legal-agentic-rag`,
      `DTSTAMP:${stamp(now)}`,
      `DTSTART;VALUE=DATE:${compact(event.day)}`,
      `DTEND;VALUE=DATE:${compact(nextDay(event.day))}`,
      `SUMMARY:${summary}`,
      `DESCRIPTION:${description}`,
    )
    const start = Date.parse(`${event.day}T00:00:00`)
    for (const days of REMIND_DAYS) {
      if (start - days * DAY_MS <= now.getTime()) continue
      lines.push('BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${summary}`, `TRIGGER:-P${days}D`, 'END:VALARM')
    }
    lines.push('END:VEVENT')
  }
  lines.push('END:VCALENDAR')
  return lines.map(foldLine).join('\r\n') + '\r\n'
}
