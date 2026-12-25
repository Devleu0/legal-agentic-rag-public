import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { calendarDay, calendarFile, parseWon } from './plan'
import type { PlanStep } from './types'

// Deadlines as the rules write them (case.py, plan.py).
const MOVED_PAST_WEEKEND = '2027-01-18까지(해고일부터 3개월인 2027-01-16이 주말이라 그다음 평일, 민법 제161조)'
const WINDOW = '2026-05-01부터 2026-07-01 전까지 (남은 날 30일)'
const PASSED = '2026-12-30까지(통지 받은 날부터 60일) (오늘 2027-01-10 기준 지남)'

describe('calendarDay', () => {
  it('is the last day of a deadline that has a date and has not passed', () => {
    expect(calendarDay(MOVED_PAST_WEEKEND)).toBe('2027-01-18')
    // "… 전까지" ends the day before.
    expect(calendarDay(WINDOW)).toBe('2026-06-30')
  })

  it('is empty for a passed deadline, one without a date, or none', () => {
    expect(calendarDay(PASSED)).toBe('')
    expect(calendarDay('해고일부터 3개월 안')).toBe('')
    expect(calendarDay('공휴일이 겹쳤다면 아직 낼 수 있어요')).toBe('')
    expect(calendarDay('')).toBe('')
  })
})

describe('calendarFile', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-11-21T03:04:05.678Z'))
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  const step: PlanStep = {
    text: '해고가 정당한 이유 없이 이뤄졌다면, 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요. 해고일부터 3개월 안에 해야 합니다.',
    basis: '근로기준법 제28조, 민법 제161조',
    deadline: MOVED_PAST_WEEKEND,
  }

  const lines = (url: string) => {
    const prefix = 'data:text/calendar;charset=utf-8,'
    expect(url.startsWith(prefix)).toBe(true)
    return decodeURIComponent(url.slice(prefix.length)).split('\r\n')
  }

  it('is an all-day event on the last day with two reminders, escaped as iCalendar text', () => {
    expect(lines(calendarFile(step))).toEqual([
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//jinhueng-legal-agent//ko',
      'BEGIN:VEVENT',
      `UID:20270118-${step.text.length}@jinhueng-legal-agent`,
      'DTSTAMP:20261121T030405Z',
      'DTSTART;VALUE=DATE:20270118',
      'DTEND;VALUE=DATE:20270119',
      // The step's first sentence; commas are escaped.
      'SUMMARY:기한: 해고가 정당한 이유 없이 이뤄졌다면\\, 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요',
      'DESCRIPTION:' +
        '해고가 정당한 이유 없이 이뤄졌다면\\, 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요. 해고일부터 3개월 안에 해야 합니다.\\n' +
        '2027-01-18까지(해고일부터 3개월인 2027-01-16이 주말이라 그다음 평일\\, 민법 제161조)\\n' +
        '근거: 근로기준법 제28조\\, 민법 제161조',
      'BEGIN:VALARM',
      'ACTION:DISPLAY',
      'DESCRIPTION:기한: 해고가 정당한 이유 없이 이뤄졌다면\\, 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요',
      'TRIGGER:-P3D',
      'END:VALARM',
      'BEGIN:VALARM',
      'ACTION:DISPLAY',
      'DESCRIPTION:기한: 해고가 정당한 이유 없이 이뤄졌다면\\, 사업장 관할 지방노동위원회에 부당해고 구제신청을 하세요',
      'TRIGGER:PT9H',
      'END:VALARM',
      'END:VEVENT',
      'END:VCALENDAR',
    ])
  })

  it('ends the event on the next day across a month and a year', () => {
    const file = lines(calendarFile({ text: '계약갱신을 요구하세요.', basis: '', deadline: '2026-12-31까지' }))
    expect(file).toContain('DTSTART;VALUE=DATE:20261231')
    expect(file).toContain('DTEND;VALUE=DATE:20270101')
    // No basis: the description is the text and the deadline only.
    expect(file).toContain('DESCRIPTION:계약갱신을 요구하세요.\\n2026-12-31까지')
  })

  it('escapes semicolons and backslashes too', () => {
    const file = lines(calendarFile({ text: '서류 A;B\\C를 내세요', basis: '', deadline: '2027-02-01까지' }))
    expect(file).toContain('SUMMARY:기한: 서류 A\\;B\\\\C를 내세요')
  })
})

describe('parseWon', () => {
  it.each([
    ['250만', 2_500_000],
    ['250만 원', 2_500_000],
    ['2,500,000', 2_500_000],
    ['2,500,000원', 2_500_000],
    ['1억 2천만', 120_000_000],
    ['1억2천5백만', 125_000_000],
    ['3천500만', 35_000_000],
    ['1억 5000만', 150_000_000],
    ['2백만', 2_000_000],
    ['1억', 100_000_000],
    ['5천', 5_000],
  ])('reads "%s" as %i won', (text, won) => {
    expect(parseWon(text)).toBe(won)
  })

  it.each(['', '0', '만', '억', '월 250만', '이백만', '-250만', '2.5백만'])('"%s" is not an amount', (text) => {
    expect(parseWon(text)).toBeNull()
  })

  it('reads "1억 2천" as 120,000,000, like "1억 2천만"', () => {
    expect(parseWon('1억 2천')).toBe(120_000_000)
    expect(parseWon('1억 5백')).toBe(105_000_000)
  })
})
