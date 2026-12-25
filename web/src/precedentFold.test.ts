import { describe, expect, it } from 'vitest'
import { dedupeReferences, previewText, visibleItems } from './precedentFold'

describe('visibleItems', () => {
  it('cuts to the limit and counts what is hidden', () => {
    expect(visibleItems([1, 2, 3, 4, 5, 6, 7], 5, false)).toEqual({ items: [1, 2, 3, 4, 5], hidden: 2 })
  })
  it('shows everything when open or when the list is short', () => {
    expect(visibleItems([1, 2, 3], 5, false)).toEqual({ items: [1, 2, 3], hidden: 0 })
    expect(visibleItems([1, 2, 3, 4], 2, true)).toEqual({ items: [1, 2, 3, 4], hidden: 0 })
  })
})

describe('previewText', () => {
  it('keeps short text and cuts long text with an ellipsis', () => {
    expect(previewText('짧은 글', 150)).toBe('짧은 글')
    const cut = previewText('가나다 '.repeat(100), 150)
    expect(cut.endsWith('…')).toBe(true)
    expect([...cut].length).toBeLessThanOrEqual(151)
  })
})

describe('dedupeReferences', () => {
  it('shows identical entries once without the markers, and each lookup once', () => {
    const lookups = ['민법 제197조', '민법 제245조']
    const result = dedupeReferences([
      { text: '[1] 민법 제197조 제1항, 제245조 제1항', lookups },
      { text: '[2] 민법 제197조 제1항, 제245조 제1항', lookups },
      { text: '[3] 민법 제197조 제1항, 제245조 제1항', lookups },
      { text: '[4] 민사소송법 제202조', lookups: ['민사소송법 제202조', '민법 제197조'] },
    ])
    expect(result.map((item) => item.text)).toEqual(['민법 제197조 제1항, 제245조 제1항', '[4] 민사소송법 제202조'])
    expect(result[0].lookups).toEqual(lookups)
    expect(result[1].lookups).toEqual(['민사소송법 제202조'])
  })
})
