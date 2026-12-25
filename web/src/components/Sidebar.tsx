import { useState } from 'react'
import { Icon } from '../icons'
import { groupByDate } from '../storage'
import type { Conversation, SavedItem } from '../types'
import { SAVED_KIND } from '../format'
import { ScopeCard } from './ScopeCard'

interface Props {
  conversations: Conversation[]
  activeId: string | null
  busy: boolean
  /** The place the person set ("광주광역시 북구"), for local questions that name none. */
  home: string
  onHomeChange: (home: string) => void
  onSelect: (id: string) => void
  onNew: () => void
  onClear: () => void
  /** Delete one conversation (asks first). */
  onDelete: (id: string) => void
  onCollapse: () => void
  /** "보관함": drafts, summaries and answers kept in this browser. */
  saved: SavedItem[]
  /** What the main area shows when it is not a conversation. */
  screen: 'documents' | 'contract' | { saved: string } | { precedent: string; quote?: string } | null
  onOpenDocuments: () => void
  onOpenContract: () => void
  onOpenSaved: (id: string) => void
}

export function Sidebar({ conversations, activeId, busy, home, onHomeChange, onSelect, onNew, onClear, onDelete, onCollapse, saved, screen, onOpenDocuments, onOpenContract, onOpenSaved }: Props) {
  const [savedOpen, setSavedOpen] = useState(true)
  const savedId = screen && typeof screen === 'object' && 'saved' in screen ? screen.saved : null
  const [query, setQuery] = useState('')
  const [place, setPlace] = useState(home)
  // Set on the first screen too: follow it (React's pattern for state from a changed prop).
  const [seenHome, setSeenHome] = useState(home)
  if (home !== seenHome) {
    setSeenHome(home)
    setPlace(home)
  }
  const savePlace = () => {
    const trimmed = place.trim()
    if (trimmed !== home) onHomeChange(trimmed)
  }
  const needle = query.trim()
  const shown = needle
    ? conversations.filter((conversation) => conversation.turns.some((turn) => turn.question.includes(needle)))
    : conversations
  // The same first question asked twice reads as one line twice: those get the time they were asked.
  const titles = new Map<string, number>()
  for (const conversation of conversations) {
    const title = conversation.turns[0]?.question ?? ''
    titles.set(title, (titles.get(title) ?? 0) + 1)
  }
  // The first screen has its own "사는 곳" box; the sidebar's shows everywhere else.
  const onHome = !activeId && !screen

  return (
    <aside className="sidebar" aria-label="대화 기록">
      <div className="sidebar__brand">
        <span className="brand-mark" aria-hidden="true">§</span>
        <div>
          <p className="brand-name">진흥 법률 에이전트</p>
          <p className="brand-tagline">근거로 답하는 법률 도우미</p>
        </div>
        <button type="button" className="icon-button" onClick={onCollapse} aria-label="사이드바 닫기" title="사이드바 닫기">
          <Icon name="panel" />
        </button>
      </div>

      <button type="button" className="new-chat" onClick={onNew} disabled={busy}>
        <Icon name="plus" size={16} /> 새 질문
      </button>
      <button
        type="button"
        className={`sidebar__item sidebar__tool${screen === 'documents' ? ' sidebar__item--active' : ''}`}
        aria-current={screen === 'documents' ? 'page' : undefined}
        onClick={onOpenDocuments}
      >
        <Icon name="file" size={16} /> 문서 만들기 <span className="muted small">고소장·내용증명 등</span>
      </button>
      <button
        type="button"
        className={`sidebar__item sidebar__tool${screen === 'contract' ? ' sidebar__item--active' : ''}`}
        aria-current={screen === 'contract' ? 'page' : undefined}
        onClick={onOpenContract}
      >
        <Icon name="check" size={16} /> 계약서 점검 <span className="muted small">전세·월세 계약서</span>
      </button>

      <label className="sidebar__search">
        <Icon name="search" size={16} />
        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="대화 검색" aria-label="대화 검색" />
      </label>

      {!onHome && (
      <label className="sidebar__search sidebar__home" title="지원금·시설·조례처럼 지역마다 다른 질문은 이 지역 조례에서 찾아요">
        <Icon name="pin" size={16} />
        <input
          value={place}
          onChange={(event) => setPlace(event.target.value)}
          onBlur={savePlace}
          onKeyDown={(event) => event.key === 'Enter' && savePlace()}
          placeholder="사는 곳 (예: 광주광역시 북구)"
          aria-label="사는 곳"
          maxLength={40}
        />
      </label>
      )}

      <nav className="sidebar__list">
        {saved.length > 0 && (
          <section>
            <h2 className="sidebar__group">
              <button type="button" className="sidebar__fold" aria-expanded={savedOpen} onClick={() => setSavedOpen(!savedOpen)}>
                <Icon name={savedOpen ? 'chevron-down' : 'chevron-right'} size={12} /> 보관함 {saved.length}
              </button>
            </h2>
            {savedOpen && (
              <ul>
                {saved.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className={`sidebar__item${item.id === savedId ? ' sidebar__item--active' : ''}`}
                      aria-current={item.id === savedId ? 'page' : undefined}
                      onClick={() => onOpenSaved(item.id)}
                    >
                      <span className="sidebar__kind">{SAVED_KIND[item.kind]}</span> {item.title}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
        {conversations.length === 0 && <p className="sidebar__empty">질문한 내용이 이 브라우저에 저장돼요.</p>}
        {needle && shown.length === 0 && <p className="sidebar__empty">"{needle}"이(가) 들어간 대화가 없어요.</p>}
        {groupByDate(shown).map((group) => (
          <section key={group.label}>
            <h2 className="sidebar__group">{group.label}</h2>
            <ul>
              {group.items.map((conversation) => (
                <li key={conversation.id} className="sidebar__row">
                  <button
                    type="button"
                    className={`sidebar__item${conversation.id === activeId && !screen ? ' sidebar__item--active' : ''}`}
                    aria-current={conversation.id === activeId && !screen ? 'page' : undefined}
                    onClick={() => onSelect(conversation.id)}
                  >
                    {conversation.turns[0]?.question}
                    {(titles.get(conversation.turns[0]?.question ?? '') ?? 0) > 1 && (
                      <span className="sidebar__when">{askedAt(conversation.createdAt)}</span>
                    )}
                  </button>
                  {!busy && (
                    <button
                      type="button"
                      className="icon-button sidebar__delete"
                      onClick={() => onDelete(conversation.id)}
                      aria-label={`"${conversation.turns[0]?.question ?? ''}" 대화 지우기`}
                      title="이 대화 지우기"
                    >
                      <Icon name="trash" size={16} />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        ))}
        {conversations.length > 0 && !busy && (
          <button type="button" className="button sidebar__clear" onClick={onClear}>
            <Icon name="trash" size={14} /> 대화 기록 모두 지우기
          </button>
        )}
      </nav>

      <ScopeCard />
    </aside>
  )
}

/** "12월 6일 오후 2:32": when a conversation was started, for two with the same first question. */
function askedAt(time: number): string {
  return new Date(time).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}
