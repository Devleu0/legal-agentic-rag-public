import type { Conversation, SavedItem, Turn } from './types'

export const KEY = 'legal-rag:conversations:v2'
// Version 1 kept a flat list of questions; each becomes its own conversation.
const OLD_KEY = 'legal-rag:turns:v1'
const MAX_CONVERSATIONS = 30
// A history that could not be read is moved here, not overwritten, when a new one is saved.
const UNREADABLE_KEY = 'legal-rag:conversations:unreadable'
/** What was in storage when loading it failed; null when it loaded or was empty. */
let unreadable: string | null = null

// A turn showing a question card is waiting on the person, not on an answer.
// A lookup that was running when the page closed is over, so `lookup` is dropped.
const interrupted = (saved: Turn): Turn => {
  const turn: Turn = { ...saved, lookup: undefined }
  return turn.result || turn.article || turn.precedentRef || turn.questions || turn.error || turn.summary?.text
    ? turn
    : { ...turn, error: '답변을 받기 전에 페이지를 닫았어요. 다시 물어봐 주세요.' }
}

/** Conversations from earlier visits; [] when storage is empty, blocked or unreadable. */
export function loadConversations(): Conversation[] {
  let saved: string | null = null
  try {
    saved = localStorage.getItem(KEY)
    if (saved) {
      return (JSON.parse(saved) as Conversation[]).map((conversation) => ({
        ...conversation,
        turns: conversation.turns.map(interrupted),
      }))
    }
    saved = localStorage.getItem(OLD_KEY)
    const old: Turn[] = JSON.parse(saved ?? '[]')
    return old.map((turn) => ({
      id: `c${turn.id}`,
      createdAt: turn.askedAt ?? Date.now(),
      turns: [interrupted({ ...turn, askedAt: turn.askedAt ?? Date.now() })],
    }))
  } catch {
    unreadable = saved
    return []
  }
}

/** What another tab of this site just saved (a `storage` event's new value), as it is: a
 * turn still being answered there is not marked closed. null when it cannot be read. */
export function conversationsFrom(value: string | null): Conversation[] | null {
  try {
    return value ? (JSON.parse(value) as Conversation[]) : []
  } catch {
    return null
  }
}

export function saveConversations(conversations: Conversation[]): void {
  if (unreadable !== null) {
    // The page starts empty after a failed load; saving that would erase the history.
    if (conversations.length === 0) return
    try {
      localStorage.setItem(UNREADABLE_KEY, unreadable)
    } catch {
      // No room for the copy: the new conversation is still worth keeping.
    }
    unreadable = null
  }
  // Drop the oldest conversations until the history fits the browser's quota.
  for (let count = Math.min(conversations.length, MAX_CONVERSATIONS); count >= 0; count--) {
    try {
      localStorage.setItem(KEY, JSON.stringify(conversations.slice(0, count)))
      localStorage.removeItem(OLD_KEY)
      return
    } catch {
      if (count === 0) return
    }
  }
}

export function clearConversations(): void {
  try {
    unreadable = null
    localStorage.removeItem(KEY)
    localStorage.removeItem(OLD_KEY)
    localStorage.removeItem(UNREADABLE_KEY)
  } catch {
    // Storage blocked: nothing was saved, so nothing to clear.
  }
}

/** "오늘", "지난 7일" and "이전" groups for the sidebar, newest first. */
export function groupByDate(conversations: Conversation[], now = Date.now()): { label: string; items: Conversation[] }[] {
  const startOfToday = new Date(now).setHours(0, 0, 0, 0)
  const weekAgo = startOfToday - 6 * 86_400_000
  const groups = [
    { label: '오늘', items: [] as Conversation[] },
    { label: '지난 7일', items: [] as Conversation[] },
    { label: '이전', items: [] as Conversation[] },
  ]
  for (const conversation of conversations) {
    const at = conversation.turns[conversation.turns.length - 1]?.askedAt ?? conversation.createdAt
    groups[at >= startOfToday ? 0 : at >= weekAgo ? 1 : 2].items.push(conversation)
  }
  return groups.filter((group) => group.items.length > 0)
}

const HOME_KEY = 'legal-rag:home:v1'

/** The place the person set ("광주광역시 북구"); a local question that names none is
 * searched in that government's ordinances. '' when unset or storage is blocked. */
export function loadHome(): string {
  try {
    return localStorage.getItem(HOME_KEY) ?? ''
  } catch {
    return ''
  }
}

export function saveHome(home: string): void {
  try {
    if (home) localStorage.setItem(HOME_KEY, home)
    else localStorage.removeItem(HOME_KEY)
  } catch {
    // Storage blocked: the place still applies until the page is closed.
  }
}

export const SAVED_KEY = 'legal-rag:saved:v1'

/** "보관함": drafts, summaries and answers the person kept, newest first. */
export function loadSaved(): SavedItem[] {
  try {
    return JSON.parse(localStorage.getItem(SAVED_KEY) ?? '[]') as SavedItem[]
  } catch {
    return []
  }
}

/** False when the browser would not keep it (storage full or blocked). */
export function saveSaved(items: SavedItem[]): boolean {
  try {
    localStorage.setItem(SAVED_KEY, JSON.stringify(items))
    return true
  } catch {
    return false
  }
}
