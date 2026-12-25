import { describe, expect, it } from 'vitest'
import prompts from '../../src/legal_agentic_rag/prompts.py?raw'
import { plainLines, splitAnswer, tidyAnswer, type AnswerSection } from './answerSections'

// The answer layout the model is given (prompts.ANSWER_LAYOUT, D-24): the rules part
// names the headings, the "형식 예시" part shows an answer written with them.
// A Windows checkout may have CRLF; the server's answers have \n.
const layout = /ANSWER_LAYOUT = """([\s\S]*?)"""/.exec(prompts.replace(/\r\n/g, '\n'))?.[1] ?? ''
const [rules, example = ''] = layout.split('형식 예시')
const exampleAnswer = example.slice(example.indexOf('\n') + 1)

const keys = (sections: AnswerSection[] | null) => sections?.map((section) => section.key)

describe('splitAnswer with the headings the answer prompt asks for', () => {
  it('knows every heading the prompt names, as the backend test checks', () => {
    // tests/test_answer_quality.py checks the same five against answerSections.ts.
    const headings = [...rules.matchAll(/\*\*([^*]+)\*\*/g)].map((match) => match[1])
    expect(new Set(headings)).toEqual(new Set(['결론', '지금 할 일', '내 경우 달라지는 조건', '근거', '확인하지 못한 부분']))
    for (const heading of headings) {
      const sections = splitAnswer(`**결론** 甲은 보증금을 돌려받을 수 있습니다.\n**${heading}** 본문입니다.`)
      expect(sections?.map((section) => section.title)).toContain(heading)
    }
  })

  it('splits the prompt\'s own example into its five parts, in order', () => {
    const sections = splitAnswer(exampleAnswer)
    expect(keys(sections)).toEqual(['conclusion', 'todo', 'conditions', 'basis', 'unknown'])
    expect(sections?.map((section) => section.title)).toEqual([
      '결론',
      '지금 할 일',
      '내 경우 달라지는 조건',
      '근거',
      '확인하지 못한 부분',
    ])
    const [conclusion, todo] = sections!
    expect(conclusion.body).toBe('甲은 ~할 수 있습니다. 다만 ~라면 먼저 ~해야 합니다. [2]')
    expect(todo.body.split('\n')).toEqual(['1. ~(쉬운 풀이)을 ~에 신청하세요. ~한 날부터 N년 안에 해야 합니다. [3]', '2. ~'])
  })

  it('splits a resident answer and keeps the [n] markers in the bodies', () => {
    const answer = [
      '**결론** 계약이 끝났는데 보증금을 못 받았다면 임차권등기명령을 신청한 뒤 이사해도 대항력이 유지됩니다. [1]',
      '**지금 할 일**',
      '1. 집 주소지 관할 법원에 임차권등기명령을 신청하세요. [1]',
      '2. 등기가 된 것을 확인한 뒤 이사하세요.',
      '**내 경우 달라지는 조건** 전입신고를 하지 않았다면 대항력이 없습니다. [2]',
      '**근거** 주택임대차보호법 제3조의3 제1항: "임대차가 끝난 후 보증금이 반환되지 아니한 경우 임차인은 임차주택의 소재지를 관할하는 지방법원에 임차권등기명령을 신청할 수 있다." [1]',
      '**확인하지 못한 부분** 계약 종료일이 언제인지는 근거에 없습니다.',
    ].join('\n')
    const sections = splitAnswer(answer)!
    expect(keys(sections)).toEqual(['conclusion', 'todo', 'conditions', 'basis', 'unknown'])
    expect(sections[0].body).toBe('계약이 끝났는데 보증금을 못 받았다면 임차권등기명령을 신청한 뒤 이사해도 대항력이 유지됩니다. [1]')
    expect(sections[1].body).toBe('1. 집 주소지 관할 법원에 임차권등기명령을 신청하세요. [1]\n2. 등기가 된 것을 확인한 뒤 이사하세요.')
    expect(sections[3].body).toContain('주택임대차보호법 제3조의3 제1항')
  })
})

describe('splitAnswer with older and freer answers', () => {
  it('still reads the 11-07 layout (결론 → 근거 → 예외와 준용 → 실무 → 근거로 답할 수 없는 부분)', () => {
    // The layout D-24 replaced (X-13); answers saved in the browser before it use these.
    const answer = [
      '**결론** 사용자는 근로자를 해고하려면 적어도 30일 전에 예고해야 합니다. [1]',
      '**근거** 근로기준법 제26조: "사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다." [1]',
      '**예외와 준용** 근로자가 계속 근로한 기간이 3개월 미만인 경우에는 예고하지 않아도 됩니다. [1]',
      '**실무** 지방노동위원회에 구제신청을 할 수 있습니다. [2]',
      '**근거로 답할 수 없는 부분** 회사의 취업규칙 내용은 근거에 없습니다.',
    ].join('\n')
    const sections = splitAnswer(answer)!
    expect(keys(sections)).toEqual(['conclusion', 'basis', 'conditions', 'todo', 'unknown'])
    // The title is the heading as written, so the screen can show the old words.
    expect(sections.map((section) => section.title)).toEqual(['결론', '근거', '예외와 준용', '실무', '근거로 답할 수 없는 부분'])
  })

  it('returns null for an answer with no headings, so it is drawn whole', () => {
    expect(splitAnswer('민법 제750조에 따라 고의 또는 과실로 손해를 입힌 사람은 배상할 책임이 있습니다. [1]')).toBeNull()
    expect(splitAnswer('')).toBeNull()
  })

  it('returns null when there are headings but no conclusion', () => {
    expect(splitAnswer('**근거** 민법 제750조 [1]\n**확인하지 못한 부분** 손해액은 근거에 없습니다.')).toBeNull()
  })

  it('reads Markdown headings, a colon inside or after the bold, and a heading alone on its line', () => {
    const answer = [
      '## 결론',
      '해고 예고를 받지 못했다면 해고예고수당을 청구할 수 있습니다.',
      '**지금 할 일:** 회사에 청구하세요.',
      '**근거**: 근로기준법 제26조 [1]',
      '확인하지 못한 부분:',
      '통상임금이 얼마인지는 근거에 없습니다.',
    ].join('\n')
    const sections = splitAnswer(answer)!
    expect(keys(sections)).toEqual(['conclusion', 'todo', 'basis', 'unknown'])
    expect(sections.map((section) => section.body)).toEqual([
      '해고 예고를 받지 못했다면 해고예고수당을 청구할 수 있습니다.',
      '회사에 청구하세요.',
      '근로기준법 제26조 [1]',
      '통상임금이 얼마인지는 근거에 없습니다.',
    ])
  })

  it('accepts a heading written without its spaces and names it as the prompt does', () => {
    const sections = splitAnswer('**결론** 신청할 수 있습니다.\n**지금할일** 신청서를 내세요.')!
    expect(sections[1]).toEqual({ key: 'todo', title: '지금 할 일', body: '신청서를 내세요.' })
  })

  it('does not split on a heading word inside a sentence', () => {
    const sections = splitAnswer('**결론** 판단의 **근거**는 아래와 같습니다. 결론적으로 신청할 수 있습니다.')!
    expect(sections).toEqual([
      { key: 'conclusion', title: '결론', body: '판단의 **근거**는 아래와 같습니다. 결론적으로 신청할 수 있습니다.' },
    ])
  })

  it('takes a line that starts with a bold heading word as a heading', () => {
    // Current behavior: "**근거**는 …" at the start of a line is read as the 근거 heading,
    // and "는 …" becomes its body. The prompt's headings never take a particle, so this is
    // pinned rather than treated as a bug.
    const sections = splitAnswer('**결론** 신청할 수 있습니다.\n**근거**는 근로기준법 제28조입니다.')!
    expect(sections[1]).toEqual({ key: 'basis', title: '근거', body: '는 근로기준법 제28조입니다.' })
  })

  it('puts text written before the first heading with the conclusion', () => {
    const sections = splitAnswer('질문하신 내용에 답합니다.\n**결론** 신청할 수 있습니다. [1]\n**근거** 근로기준법 제28조 [1]')!
    expect(sections[0].body).toBe('질문하신 내용에 답합니다.\n\n신청할 수 있습니다. [1]')
  })

  it('joins a heading written twice into one section, in the place of the first', () => {
    const sections = splitAnswer('**결론** 가능합니다.\n**근거** 민법 제750조 [1]\n**지금 할 일** 청구하세요.\n**근거** 민법 제751조 [2]')!
    expect(keys(sections)).toEqual(['conclusion', 'basis', 'todo'])
    expect(sections[1].body).toBe('민법 제750조 [1]\n\n민법 제751조 [2]')
  })

  it('drops sections with nothing under them, the conclusion included', () => {
    expect(keys(splitAnswer('**결론** 가능합니다.\n**지금 할 일**\n**근거** 민법 제750조'))).toEqual(['conclusion', 'basis'])
    expect(keys(splitAnswer('**결론**\n**근거** 민법 제750조'))).toEqual(['basis'])
  })
})

describe('plainLines', () => {
  it('takes out list marks, bold and [n] markers, and empty lines', () => {
    const body = '1. **임차권등기명령**을 신청하세요. [1]\n\n- 등기가 된 뒤 이사하세요. [1, 2]\n* 확정일자를 받아 두세요.[3]\n  2. 내용증명을 보내세요.'
    expect(plainLines(body)).toEqual([
      '임차권등기명령을 신청하세요.',
      '등기가 된 뒤 이사하세요.',
      '확정일자를 받아 두세요.',
      '내용증명을 보내세요.',
    ])
  })

  it('keeps a number that is not a list mark', () => {
    expect(plainLines('30일 전에 예고해야 합니다. [2]')).toEqual(['30일 전에 예고해야 합니다.'])
    expect(plainLines('-1은 목록 표시가 아닙니다')).toEqual(['-1은 목록 표시가 아닙니다'])
  })
})

describe('tidyAnswer', () => {
  it('keeps a marker after a sentence against that sentence', () => {
    expect(tidyAnswer('확인되지 않습니다. [3] 또한 임차인이')).toBe('확인되지 않습니다.[3] 또한 임차인이')
    expect(tidyAnswer('본다." [1]\n다음')).toBe('본다."[1]\n다음')
    expect(tidyAnswer('있습니다. [4][3]')).toBe('있습니다.[4][3]')
  })

  it('leaves a marker inside a sentence where it is', () => {
    expect(tidyAnswer('민법 [1] 에 따라')).toBe('민법 [1] 에 따라')
  })

  it('says the sources were found, not provided', () => {
    expect(tidyAnswer('제공된 근거에는 없고 제공된 자료에서 확인되지 않습니다.')).toBe('찾은 근거에는 없고 찾은 자료에서 확인되지 않습니다.')
  })
})
