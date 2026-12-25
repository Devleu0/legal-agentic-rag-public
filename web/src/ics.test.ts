import { describe, expect, it } from 'vitest'
import type { TimelineEvent } from './format'
import { deadlinesToIcs, escapeText, foldLine } from './ics'

const NOW = new Date('2026-12-04T09:00:00')
const deadline = (day: string, label: string, extra: Partial<TimelineEvent> = {}): TimelineEvent => ({ day, label, kind: 'deadline', ...extra })
const unfold = (text: string) => text.replace(/\r\n /g, '')

describe('foldLine', () => {
  it('keeps every line within 75 octets and never splits a Korean character', () => {
    const long = `SUMMARY:${'노동위원회에 구제신청을 합니다'.repeat(6)}`
    const folded = foldLine(long)
    for (const part of folded.split('\r\n')) expect(new TextEncoder().encode(part).length).toBeLessThanOrEqual(75)
    expect(folded.split('\r\n').length).toBeGreaterThan(1)
    expect(unfold(folded)).toBe(long)
    expect(folded).not.toContain('�')
  })
  it('leaves a short line alone', () => expect(foldLine('A:b')).toBe('A:b'))
})

describe('escapeText', () => {
  it('escapes backslash, comma, semicolon and newlines', () => {
    expect(escapeText('a,b;c\\d\ne')).toBe('a\\,b\\;c\\\\d\\ne')
  })
})

describe('deadlinesToIcs', () => {
  const ics = deadlinesToIcs(
    [
      deadline('2027-01-18', '구제신청을 합니다', { basis: '근로기준법 제28조, 제2항' }),
      deadline('2026-11-01', '지난 기한', { passed: true }),
      { day: '2026-12-10', label: '입사일', kind: 'fact' },
    ],
    NOW,
  )
  it('uses CRLF and wraps one VCALENDAR with PRODID', () => {
    expect(ics.startsWith('BEGIN:VCALENDAR\r\n')).toBe(true)
    expect(ics.endsWith('END:VCALENDAR\r\n')).toBe(true)
    expect(ics).toContain('PRODID:')
    expect(ics.replace(/\r\n/g, '')).not.toMatch(/[\r\n]/)
  })
  it('writes one all-day event for the future deadline only', () => {
    expect((ics.match(/BEGIN:VEVENT/g) ?? []).length).toBe(1)
    expect(ics).toContain('DTSTART;VALUE=DATE:20270118')
    expect(ics).toContain('DTEND;VALUE=DATE:20270119')
    expect(ics).toContain('DTSTAMP:20261204T')
    expect(ics).toMatch(/UID:20270118-[0-9a-f]{8}@/)
    expect(unfold(ics)).toContain('SUMMARY:기한: 구제신청을 합니다')
    expect(unfold(ics)).toContain('근거: 근로기준법 제28조\\, 제2항')
    expect(unfold(ics)).toContain('공휴일은 반영하지 않았으니')
    expect(ics).not.toContain('입사일')
  })
  it('adds 7-day and 1-day reminders', () => {
    expect(ics).toContain('TRIGGER:-P7D')
    expect(ics).toContain('TRIGGER:-P1D')
  })
  it('skips reminders that would already be in the past', () => {
    const soon = deadlinesToIcs([deadline('2026-12-08', '곧')], NOW)
    expect(soon).not.toContain('TRIGGER:-P7D')
    expect(soon).toContain('TRIGGER:-P1D')
    const today = deadlinesToIcs([deadline('2026-12-04', '오늘')], NOW)
    expect(today).toContain('BEGIN:VEVENT')
    expect(today).not.toContain('VALARM')
  })
  it('keeps the same UID when made again', () => {
    expect(deadlinesToIcs([deadline('2027-01-18', '가')], NOW)).toBe(deadlinesToIcs([deadline('2027-01-18', '가')], NOW))
  })
})
