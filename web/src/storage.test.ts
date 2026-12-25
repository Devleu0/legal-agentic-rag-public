import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Conversation, QueryResult, SavedItem, Turn } from './types'

const KEY = 'legal-rag:conversations:v2'
const OLD_KEY = 'legal-rag:turns:v1'
const UNREADABLE_KEY = 'legal-rag:conversations:unreadable'
const INTERRUPTED = '답변을 받기 전에 페이지를 닫았어요. 다시 물어봐 주세요.'

/** localStorage in memory: a quota in characters, as a browser's quota in bytes, and
 * blocked when the browser refuses storage altogether. */
class FakeStorage implements Storage {
  items = new Map<string, string>()
  private quota: number
  private blocked: boolean
  constructor(quota = Infinity, blocked = false) {
    this.quota = quota
    this.blocked = blocked
  }
  get length() {
    return this.items.size
  }
  key(index: number) {
    return [...this.items.keys()][index] ?? null
  }
  getItem(key: string) {
    if (this.blocked) throw new DOMException('blocked', 'SecurityError')
    return this.items.get(key) ?? null
  }
  setItem(key: string, value: string) {
    if (this.blocked) throw new DOMException('blocked', 'SecurityError')
    const used = [...this.items].reduce((sum, [name, stored]) => sum + (name === key ? 0 : name.length + stored.length), 0)
    if (used + key.length + value.length > this.quota) throw new DOMException('full', 'QuotaExceededError')
    this.items.set(key, value)
  }
  removeItem(key: string) {
    if (this.blocked) throw new DOMException('blocked', 'SecurityError')
    this.items.delete(key)
  }
  clear() {
    this.items.clear()
  }
}

let storage: FakeStorage

// storage.ts remembers a failed load between calls, so each test gets a fresh copy.
async function load(fake = new FakeStorage()) {
  storage = fake
  vi.stubGlobal('localStorage', storage)
  vi.resetModules()
  return import('./storage')
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 10, 21, 15, 0))
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const answered = { status: 'ANSWERED', answer: '**결론** 신청할 수 있습니다.' } as QueryResult

function turn(id: number, fields: Partial<Turn> = {}): Turn {
  return { id, question: `질문 ${id}`, askedAt: 1_700_000_000_000 + id, ...fields }
}

function conversation(id: number, turns: Turn[] = [turn(id, { result: answered })]): Conversation {
  return { id: `c${id}`, createdAt: 1_700_000_000_000 + id, turns }
}

describe('loadConversations', () => {
  it('is empty when nothing was saved', async () => {
    const { loadConversations } = await load()
    expect(loadConversations()).toEqual([])
  })

  it('loads version 2 and marks a turn closed before its answer came', async () => {
    const fake = new FakeStorage()
    const card = turn(2, { questions: [] })
    const waiting = turn(3)
    const summary = turn(4, { summary: { ofTurn: 1, text: '쉽게 말하면 …' } })
    const pendingSummary = turn(5, { summary: { ofTurn: 1 } })
    fake.items.set(KEY, JSON.stringify([conversation(1, [turn(1, { result: answered }), card, waiting, summary, pendingSummary])]))
    const { loadConversations } = await load(fake)
    const [loaded] = loadConversations()
    expect(loaded.id).toBe('c1')
    expect(loaded.turns.map((item) => item.error)).toEqual([undefined, undefined, INTERRUPTED, undefined, INTERRUPTED])
    // A question card is waiting on the person, not on an answer.
    expect(loaded.turns[1]).toEqual(card)
  })

  it('drops a case-number lookup that was running when the page closed', async () => {
    const fake = new FakeStorage()
    const lookingUp = turn(2, { lookup: 'precedent' })
    const found = turn(3, { lookup: 'precedent', precedentRef: { documentId: 'd1' } })
    fake.items.set(KEY, JSON.stringify([conversation(1, [lookingUp, found])]))
    const { loadConversations } = await load(fake)
    const [loaded] = loadConversations()
    expect(loaded.turns.map((item) => item.lookup)).toEqual([undefined, undefined])
    expect(loaded.turns[0].error).toBe(INTERRUPTED)
    expect(loaded.turns[1].error).toBeUndefined()
  })

  it('turns each version 1 question into its own conversation', async () => {
    const fake = new FakeStorage()
    const dated = turn(7, { result: answered })
    const undated = { id: 8, question: '보증금을 못 받았어요', result: answered } as Turn
    fake.items.set(OLD_KEY, JSON.stringify([dated, undated]))
    const { loadConversations } = await load(fake)
    const now = Date.now()
    expect(loadConversations()).toEqual([
      { id: 'c7', createdAt: dated.askedAt, turns: [dated] },
      // Saved before askedAt was kept: dated now.
      { id: 'c8', createdAt: now, turns: [{ ...undated, askedAt: now }] },
    ])
  })

  it('prefers version 2 when both are there', async () => {
    const fake = new FakeStorage()
    fake.items.set(KEY, JSON.stringify([conversation(1)]))
    fake.items.set(OLD_KEY, JSON.stringify([turn(9, { result: answered })]))
    const { loadConversations } = await load(fake)
    expect(loadConversations().map((item) => item.id)).toEqual(['c1'])
  })

  it('is empty when storage is blocked, and saving then does not throw', async () => {
    const { loadConversations, saveConversations } = await load(new FakeStorage(Infinity, true))
    expect(loadConversations()).toEqual([])
    expect(() => saveConversations([conversation(1)])).not.toThrow()
  })
})

describe('an unreadable history', () => {
  it.each([
    ['broken JSON', KEY, '[{"id":"c1","turns":[{"id":1'],
    ['JSON that is not a list', KEY, '{"id":"c1"}'],
    ['a broken version 1 list', OLD_KEY, '[{"id":1,'],
  ])('is kept, not overwritten: %s', async (_name, key, value) => {
    const fake = new FakeStorage()
    fake.items.set(key, value)
    const { loadConversations, saveConversations } = await load(fake)
    expect(loadConversations()).toEqual([])

    // The page starts empty; saving that would erase the history.
    saveConversations([])
    expect(fake.items.get(key)).toBe(value)
    expect(fake.items.has(UNREADABLE_KEY)).toBe(false)

    // A new conversation is saved, and the old value moved aside first.
    saveConversations([conversation(2)])
    expect(fake.items.get(UNREADABLE_KEY)).toBe(value)
    expect(JSON.parse(fake.items.get(KEY)!)).toEqual([conversation(2)])
    expect(fake.items.has(OLD_KEY)).toBe(false)

    // Only once: a later save leaves the copy as it is.
    fake.items.set(UNREADABLE_KEY, 'kept')
    saveConversations([conversation(3), conversation(2)])
    expect(fake.items.get(UNREADABLE_KEY)).toBe('kept')
  })

  it('still saves the new conversation when there is no room for the copy', async () => {
    const broken = `[${'x'.repeat(5_000)}`
    const fake = new FakeStorage(7_000)
    fake.items.set(KEY, broken)
    const { loadConversations, saveConversations } = await load(fake)
    loadConversations()
    saveConversations([conversation(1)])
    expect(fake.items.has(UNREADABLE_KEY)).toBe(false)
    expect(JSON.parse(fake.items.get(KEY)!)).toEqual([conversation(1)])
  })

  it('is forgotten when the history is cleared', async () => {
    const fake = new FakeStorage()
    fake.items.set(KEY, 'not json')
    fake.items.set(OLD_KEY, '[]')
    fake.items.set(UNREADABLE_KEY, 'older copy')
    const { clearConversations, loadConversations, saveConversations } = await load(fake)
    loadConversations()
    clearConversations()
    expect(fake.items.size).toBe(0)
    // Nothing is left to protect: an empty history is saved as such.
    saveConversations([])
    expect(fake.items.get(KEY)).toBe('[]')
    expect(fake.items.has(UNREADABLE_KEY)).toBe(false)
  })
})

describe('saveConversations', () => {
  it('saves the newest 30 and removes the version 1 list', async () => {
    const fake = new FakeStorage()
    fake.items.set(OLD_KEY, '[]')
    const { saveConversations } = await load(fake)
    const conversations = Array.from({ length: 35 }, (_, index) => conversation(35 - index))
    saveConversations(conversations)
    const saved = JSON.parse(fake.items.get(KEY)!) as Conversation[]
    expect(saved).toHaveLength(30)
    expect(saved[0].id).toBe('c35')
    expect(saved[29].id).toBe('c6')
    expect(fake.items.has(OLD_KEY)).toBe(false)
  })

  it('drops the oldest conversations until the rest fit', async () => {
    const conversations = [conversation(3), conversation(2), conversation(1)]
    const twoFit = KEY.length + JSON.stringify(conversations.slice(0, 2)).length
    const fake = new FakeStorage(twoFit)
    const { saveConversations } = await load(fake)
    saveConversations(conversations)
    expect((JSON.parse(fake.items.get(KEY)!) as Conversation[]).map((item) => item.id)).toEqual(['c3', 'c2'])
  })

  it('keeps the version 1 list and does not throw when not even an empty list fits', async () => {
    const fake = new FakeStorage(OLD_KEY.length + 2 + KEY.length + 1)
    fake.items.set(OLD_KEY, '[]')
    const { saveConversations } = await load(fake)
    expect(() => saveConversations([conversation(1)])).not.toThrow()
    expect(fake.items.has(KEY)).toBe(false)
    expect(fake.items.get(OLD_KEY)).toBe('[]')
  })
})

describe('groupByDate', () => {
  it('groups by the last question\'s day, newest groups first, leaving out empty ones', async () => {
    const { groupByDate } = await load()
    const now = new Date(2026, 10, 21, 15, 0).getTime()
    const startOfToday = new Date(2026, 10, 21).getTime()
    const at = (askedAt: number, id: number) => conversation(id, [turn(id, { askedAt })])
    const today = at(startOfToday, 1)
    const lastWeek = at(startOfToday - 6 * 86_400_000, 2)
    const older = at(startOfToday - 6 * 86_400_000 - 1, 3)
    // No turns yet: when it was made.
    const empty: Conversation = { id: 'c4', createdAt: now - 1000, turns: [] }
    // A follow-up today moves an old conversation to today.
    const followedUp = conversation(5, [turn(5, { askedAt: startOfToday - 30 * 86_400_000 }), turn(6, { askedAt: now })])
    expect(groupByDate([today, lastWeek, older, empty, followedUp], now)).toEqual([
      { label: '오늘', items: [today, empty, followedUp] },
      { label: '지난 7일', items: [lastWeek] },
      { label: '이전', items: [older] },
    ])
    expect(groupByDate([older], now)).toEqual([{ label: '이전', items: [older] }])
    expect(groupByDate([], now)).toEqual([])
  })
})

describe('home and saved items', () => {
  it('keeps the place set, and forgets it when cleared', async () => {
    const { loadHome, saveHome } = await load()
    expect(loadHome()).toBe('')
    saveHome('광주광역시 북구')
    expect(loadHome()).toBe('광주광역시 북구')
    saveHome('')
    expect(storage.items.size).toBe(0)
  })

  it('keeps saved items and says when the browser would not', async () => {
    const item: SavedItem = { id: 's1', kind: 'memo', title: '상담 준비 메모', body: '상담 준비 메모\n…', savedAt: 1 }
    const { loadSaved, saveSaved } = await load()
    expect(loadSaved()).toEqual([])
    expect(saveSaved([item])).toBe(true)
    expect(loadSaved()).toEqual([item])

    const full = await load(new FakeStorage(10))
    expect(full.saveSaved([item])).toBe(false)
  })

  it('falls back quietly when storage is blocked or the saved items are unreadable', async () => {
    const blocked = await load(new FakeStorage(Infinity, true))
    expect(blocked.loadHome()).toBe('')
    expect(() => blocked.saveHome('광주광역시 북구')).not.toThrow()
    expect(blocked.loadSaved()).toEqual([])
    expect(blocked.saveSaved([])).toBe(false)
    expect(() => blocked.clearConversations()).not.toThrow()

    const fake = new FakeStorage()
    fake.items.set('legal-rag:saved:v1', '{broken')
    const unreadable = await load(fake)
    expect(unreadable.loadSaved()).toEqual([])
  })
})

describe('another tab', () => {
  it('takes its saved list as it is, a turn still being answered there included', async () => {
    const storage = await load()
    const answering = turn(2)
    const list = [conversation(1, [answering])]
    expect(storage.conversationsFrom(JSON.stringify(list))).toEqual(list)
    expect(storage.conversationsFrom(null)).toEqual([])
    expect(storage.conversationsFrom('{broken')).toBeNull()
  })
})
