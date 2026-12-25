import { describe, expect, it } from 'vitest'
import { GLOSSARY, termsIn } from './glossary'

const terms = (texts: string[], limit?: number) => termsIn(texts, limit).map((entry) => entry.term)

describe('termsIn', () => {
  it('finds the terms in the order they first appear, across texts', () => {
    const conclusion = '계약이 끝났는데 보증금을 못 받았다면 임차권등기명령을 신청한 뒤 이사해도 대항력이 유지됩니다.'
    const step = '확정일자를 받아 두세요.'
    expect(terms([conclusion, step])).toEqual(['임차권등기명령', '대항력', '확정일자'])
  })

  it('finds a term written the ways its pattern allows', () => {
    expect(terms(['경매에서 우선 변제를 받을 수 있습니다.'])).toEqual(['우선변제권'])
    expect(terms(['만료 6개월 전부터 갱신 요구를 할 수 있습니다.'])).toEqual(['계약갱신요구권'])
    expect(terms(['빌려준 돈은 10년이 지나면 시효로 소멸합니다.'])).toEqual(['소멸시효'])
    expect(terms(['해고의 예고 없이 해고됐다면'])).toEqual(['해고예고수당'])
    expect(terms(['지방노동위원회에 부당해고 구제신청을 하세요.'])).toEqual(['부당해고 구제신청'])
    expect(terms(['구제신청은 노동위원회에 합니다.'])).toEqual(['부당해고 구제신청'])
    expect(terms(['과태료 고지서를 받은 날부터 60일 안에 이의제기를 하세요.'])).toEqual(['과태료 이의제기'])
  })

  it('does not take a word that only looks like a term', () => {
    // "우선 변제" alone, without 권/를/받, is not the right's name.
    expect(terms(['우선 변제 순위가 궁금합니다.'])).toEqual([])
    // A sentence ends between the two words.
    expect(terms(['부당해고를 당했습니다. 구제신청서를 어디에 내나요?'])).toEqual([])
    expect(terms(['민법 제750조에 따라 손해를 배상해야 합니다.'])).toEqual([])
    expect(terms([])).toEqual([])
  })

  it('gives at most four, or the limit asked for', () => {
    const text = '대항력과 확정일자를 갖추면 우선변제권이 생기고, 임차권등기명령을 신청하거나 내용증명을 보내고 지급명령을 신청할 수 있습니다.'
    expect(terms([text])).toEqual(['대항력', '확정일자', '우선변제권', '임차권등기명령'])
    expect(terms([text], 2)).toEqual(['대항력', '확정일자'])
    expect(terms([text], 10)).toHaveLength(6)
  })
})

describe('GLOSSARY', () => {
  it('finds each entry by its own term, so no pattern is broken', () => {
    for (const entry of GLOSSARY) expect(terms([entry.term], GLOSSARY.length)).toContain(entry.term)
  })

  it('has one entry per term, each with a plain explanation and an article', () => {
    expect(new Set(GLOSSARY.map((entry) => entry.term)).size).toBe(GLOSSARY.length)
    for (const entry of GLOSSARY) {
      expect(entry.plain).not.toBe('')
      expect(entry.basis).toMatch(/제\d+조/)
    }
  })
})
