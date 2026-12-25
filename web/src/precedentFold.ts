/** How much of a precedent screen shows before the person asks for more (D-69). */
export const PRECEDENT_LIMITS = {
  /** 판시사항 items shown before "n개 더 보기". */
  summaryItems: 3,
  /** Characters of the first 판결요지 item shown while it is folded. */
  holdingPreviewChars: 150,
  /** 이 판례를 인용한 판례 shown before "n건 더 보기". */
  citedBy: 5,
  /** 이 판례가 인용한 판례 shown before "더 보기". */
  cites: 5,
  /** 비슷한 판례 shown before "더 보기". */
  similar: 3,
  /** 내 상황과 비슷한 판례 shown under an answer before "더 보기" (D-70). */
  situation: 3,
} as const

/** The first `limit` items, or all of them when `open`; `hidden` is how many are left out. */
export function visibleItems<T>(list: readonly T[], limit: number, open: boolean): { items: T[]; hidden: number } {
  if (open || list.length <= limit) return { items: [...list], hidden: 0 }
  return { items: list.slice(0, limit), hidden: list.length - limit }
}

/** The text cut to about `max` characters at a space when one is near, with "…" after it. */
export function previewText(text: string, max: number): string {
  const chars = [...text]
  if (chars.length <= max) return text
  const cut = chars.slice(0, max).join('')
  const space = cut.lastIndexOf(' ')
  return `${(space > max * 0.6 ? cut.slice(0, space) : cut).trimEnd()}…`
}

const MARKER = /^\s*\[\d+\]\s*/

/** 참조조문 entries without repeats: the same text under [1][2][3] shows once, without the markers.
 * Each lookup button shows once too, under the first entry that has it. */
export function dedupeReferences<T extends { text: string; lookups: string[] }>(entries: readonly T[]): T[] {
  const counts = new Map<string, number>()
  for (const entry of entries) {
    const plain = entry.text.replace(MARKER, '').trim()
    counts.set(plain, (counts.get(plain) ?? 0) + 1)
  }
  const seenText = new Set<string>()
  const seenLookups = new Set<string>()
  const result: T[] = []
  for (const entry of entries) {
    const plain = entry.text.replace(MARKER, '').trim()
    if (seenText.has(plain)) continue
    seenText.add(plain)
    const lookups = entry.lookups.filter((query) => !seenLookups.has(query))
    lookups.forEach((query) => seenLookups.add(query))
    result.push({ ...entry, text: (counts.get(plain) ?? 1) > 1 ? plain : entry.text, lookups })
  }
  return result
}
