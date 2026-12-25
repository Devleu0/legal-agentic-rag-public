import { describe, expect, it } from 'vitest'
import { caseNumberOf, isArticleQuery, isCaseNumberQuery, isSummaryRequest } from './routing'

// D-46: only a message that is nothing but a request for a plainer answer is sent to
// the summary; anything else is answered as a question, which is never wrong.
describe('isSummaryRequest', () => {
  it.each([
    '요약해줘',
    '요약해 줘',
    '요약',
    '쉽게 설명해 주세요',
    '간단히 정리해 줘',
    '짧게 요약해 주실래요?',
    '한줄로 요약',
    '세줄로 요약 부탁드려요',
    '요약해서 알려줘',
    '줄여 주세요',
    '쉽게',
    // What the request points at, and filler words, are allowed around it.
    '이 답변을 요약해 주세요',
    '위 내용 좀 쉽게 설명해줘',
    '방금 답 다시 한번 짧게 정리해 줘',
    '이거 더 쉽게 말해 줘요',
    '답변 요약 부탁합니다',
    // Or the message only says the answer was too long or hard.
    '너무 길어요',
    '너무 어려워요!',
    '무슨 말인지 모르겠어요',
    '무슨 뜻이에요?',
    '이해가 안 돼요',
    '이해를 못 했어요',
  ])('"%s" asks for a summary', (message) => {
    expect(isSummaryRequest(message)).toBe(true)
  })

  it.each([
    // The example in routing.ts: "쉽게" in a real question.
    '전세 계약을 쉽게 해지할 수 있나요?',
    '보증금 요약',
    '퇴직금 계산해줘',
    '요약해줘 그리고 퇴직금은 언제 받아요?',
    '이 답변이 맞나요?',
    '너무 어려워서 변호사를 찾아야 하나요',
    '해고 예고수당을 쉽게 받는 방법을 알려 주세요',
    // A verb alone, without how or "요약", is not enough.
    '정리해 줘',
    '설명해 줘',
    '',
  ])('"%s" is answered as a question', (message) => {
    expect(isSummaryRequest(message)).toBe(false)
  })

  it('treats a message over 40 characters as a question whatever it says', () => {
    const padded = `요약해 줘${' '.repeat(36)}`
    expect(padded.length).toBe(41)
    expect(isSummaryRequest(padded)).toBe(false)
    expect(isSummaryRequest(padded.slice(0, 40))).toBe(true)
  })
})

describe('isArticleQuery', () => {
  it.each([
    '민법 750',
    '민법 750조',
    '민법 제750조',
    '민법 제 750 조',
    '근로기준법 제26조',
    '주택임대차보호법 제6조의3',
    '주택임대차보호법 6조의3',
    '근로기준법 시행령 제3조',
    '소액사건심판규칙 제1조의2',
    '서울특별시 주차장 설치 및 관리 조례 제5조',
    '전세사기피해자 지원 및 주거안정에 관한 특별법 제2조',
  ])('"%s" is just an article', (message) => {
    expect(isArticleQuery(message)).toBe(true)
  })

  it.each([
    // The example in routing.ts: ends in a number but names no law.
    '보증금 5000',
    '민법 750조가 뭐야?',
    '부당해고 3개월',
    '민법',
    '임대차 3법',
    '해고된 지 3개월이 지났는데 근로기준법 제28조로 구제신청할 수 있나요',
    // A bare article number names no law.
    '제750조',
  ])('"%s" is not sent to the article lookup', (message) => {
    expect(isArticleQuery(message)).toBe(false)
  })
})

// D-69: a case number on its own opens that precedent.
describe('isCaseNumberQuery', () => {
  it.each(['2019다12345', '2019 다 12345', '대법원 2019다12345', '97다5', '2020구합1234', '2019두 1234'])('"%s" is a case number', (message) => {
    expect(isCaseNumberQuery(message)).toBe(true)
  })

  it.each(['민법 750', '보증금 5000', '2019년 판례', '2019다', '해고 사건 2019다12345 알려줘', '근로기준법 제26조'])('"%s" is not', (message) => {
    expect(isCaseNumberQuery(message)).toBe(false)
  })

  it('spells the number without the court or spaces', () => {
    expect(caseNumberOf('대법원 2019 다 12345')).toBe('2019다12345')
  })
})
