import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { OverruledTag, PrecedentStatus } from './components/PrecedentStatus'
import { changedArticleList, changedArticleText, dotDate, hasStatus, isOverruled } from './precedentStatus'
import type { CitationStatus } from './types'

const overruled: CitationStatus = {
  overruled_by: [{ document_id: 'new', case_number: '2009다2', court: '대법원', decision_date: '2010-05-05', source: 'reference' }],
  changed_articles: [],
}
const changed: CitationStatus = {
  overruled_by: [],
  changed_articles: [
    { law: '근로기준법', article: '제23조', amended_on: '2021-05-18', scheduled: false, repealed: false },
    { law: '민법', article: '제750조', amended_on: '2026-04-07', scheduled: true, repealed: false },
    { law: '형법', article: '제1조', amended_on: '2020-01-01', scheduled: false, repealed: true },
  ],
}

describe('precedent status text', () => {
  it('writes dates the way laws do and names each changed article', () => {
    expect(dotDate('2021-05-18')).toBe('2021.5.18')
    expect(changedArticleText(changed.changed_articles[0])).toBe('근로기준법 제23조(2021.5.18 개정)')
    expect(changedArticleText(changed.changed_articles[1])).toBe('민법 제750조(2026.4.7 개정, 아직 시행 전)')
    expect(changedArticleText(changed.changed_articles[2])).toBe('형법 제1조(2020.1.1 삭제)')
    expect(changedArticleList(changed, 2)).toEqual({
      shown: ['근로기준법 제23조(2021.5.18 개정)', '민법 제750조(2026.4.7 개정, 아직 시행 전)'],
      more: 1,
    })
  })

  it('has nothing to say without a status or with empty lists', () => {
    expect(hasStatus(undefined)).toBe(false)
    expect(hasStatus({ overruled_by: [], changed_articles: [] })).toBe(false)
    expect(hasStatus(changed)).toBe(true)
    expect(isOverruled(changed)).toBe(false)
    expect(isOverruled(overruled)).toBe(true)
  })
})

describe('PrecedentStatus', () => {
  it('shows nothing for no status, empty lists, or unchanged precedents', () => {
    expect(renderToStaticMarkup(createElement(PrecedentStatus, {}))).toBe('')
    expect(renderToStaticMarkup(createElement(PrecedentStatus, { status: { overruled_by: [], changed_articles: [] } }))).toBe('')
    expect(renderToStaticMarkup(createElement(OverruledTag, { status: changed }))).toBe('')
  })

  it('warns "뒤집힌 판례", names the overruling case as a button, and says it may be partial', () => {
    const html = renderToStaticMarkup(createElement(PrecedentStatus, { status: overruled, onOpen: () => {} }))
    expect(html).toContain('뒤집힌 판례')
    expect(html).toContain('<button')
    expect(html).toContain('대법원 2010-05-05 선고 2009다2')
    expect(html).toContain('배치되는 범위')
    expect(html).not.toContain('바뀐 조문')
  })

  it('says amended articles may differ and never that the precedent is wrong', () => {
    const html = renderToStaticMarkup(createElement(PrecedentStatus, { status: changed }))
    expect(html).toContain('판결 뒤 바뀐 조문')
    expect(html).toContain('근로기준법 제23조(2021.5.18 개정)')
    expect(html).toContain('판결 뒤 개정됨, 지금 조문과 다를 수 있어요')
    expect(html).toContain('더는 맞지 않는다는 뜻은 아니에요')
    expect(html).not.toContain('뒤집힌')
  })

  it('has a compact form for lists, and a tag for a collapsed source', () => {
    const html = renderToStaticMarkup(createElement(PrecedentStatus, { status: { ...overruled, ...changed, overruled_by: overruled.overruled_by }, compact: true }))
    expect(html).toContain('precedent-status--compact')
    expect(html).toContain('외 1개')
    expect(renderToStaticMarkup(createElement(OverruledTag, { status: overruled }))).toContain('뒤집힌 판례')
  })
})
