import { describe, expect, it } from 'vitest'
import { precedentHeading, precedentNote } from './precedent'
import type { PrecedentDetail } from './types'

const view = {
  document_id: 'a',
  document_title: '손해배상(기)',
  court: '대법원',
  decision_date: '2015-03-12',
  case_number: '2014다1',
  source_url: 'https://www.law.go.kr/x',
  result: { label: '상고 기각', unclear_text: '주문을 읽어 보세요', order: '상고를 기각한다.' },
  highlights: [{ heading: '판시사항', text: '불법행위의 성립 요건' }],
} as PrecedentDetail

describe('precedent text', () => {
  it('names a precedent by court, date and case number, leaving out what is missing', () => {
    expect(precedentHeading(view)).toBe('대법원 2015-03-12 선고 2014다1')
    expect(precedentHeading({ court: '', decision_date: '', case_number: '2014다1' })).toBe('2014다1')
  })

  it('keeps the court summary and the order as written, with the source link', () => {
    expect(precedentNote(view)).toBe(
      '대법원 2015-03-12 선고 2014다1\n\n손해배상(기)\n\n[판시사항]\n불법행위의 성립 요건\n\n[주문]\n상고를 기각한다.\n\nhttps://www.law.go.kr/x',
    )
  })
})
