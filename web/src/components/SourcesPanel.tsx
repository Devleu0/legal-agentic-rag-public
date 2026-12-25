import { useEffect, useRef, useState } from 'react'
import { Icon } from '../icons'
import type { Citation } from '../types'
import { SourceCard } from './SourceCard'

interface Props {
  citations: Citation[]
  focused: { number: number; at: number } | null
  onClose: () => void
  onLookup: (query: string) => void
  onOpenPrecedent: (documentId: string, quote?: string) => void
  /** Nothing can be sent now: the lookup buttons are disabled. */
  blocked: boolean
}

type Tab = 'used' | 'others'

/** Right-hand panel (a bottom sheet on phones): the sources behind one answer. */
export function SourcesPanel({ citations, focused, onClose, onLookup, onOpenPrecedent, blocked }: Props) {
  const used = citations.filter((citation) => citation.cited_in_answer)
  const others = citations.filter((citation) => !used.includes(citation))
  const [tab, setTab] = useState<Tab>(used.length > 0 ? 'used' : 'others')
  const [open, setOpen] = useState<Set<number>>(new Set())
  const [full, setFull] = useState<Set<number>>(new Set())
  const cards = useRef(new Map<number, HTMLElement>())

  useEffect(() => {
    if (!focused) return
    setTab(used.some((citation) => citation.number === focused.number) ? 'used' : 'others')
    setOpen((current) => new Set(current).add(focused.number))
    // Wait a frame so the opened card has laid out before scrolling to it.
    requestAnimationFrame(() =>
      cards.current.get(focused.number)?.scrollIntoView({
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: 'nearest',
      }),
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focused])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const flip = (set: Set<number>, number: number) => {
    const next = new Set(set)
    if (next.has(number)) next.delete(number)
    else next.add(number)
    return next
  }

  const shown = tab === 'used' ? used : others

  return (
    <aside className="sources-panel" aria-label="근거">
      <span className="sheet-handle" aria-hidden="true" />
      <header className="sources-panel__head">
        <h2>
          근거 <span className="muted">{citations.length}</span>
        </h2>
        <button type="button" className="icon-button" onClick={onClose} aria-label="근거 닫기" title="근거 닫기 (Esc)">
          <Icon name="x" />
        </button>
      </header>

      {used.length > 0 && others.length > 0 && (
        <div className="tabs" role="tablist">
          <button type="button" role="tab" aria-selected={tab === 'used'} className="tabs__tab" onClick={() => setTab('used')}>
            답변에 쓴 근거 {used.length}
          </button>
          <button type="button" role="tab" aria-selected={tab === 'others'} className="tabs__tab" onClick={() => setTab('others')}>
            함께 찾은 자료 {others.length}
          </button>
        </div>
      )}

      <div className="sources-panel__list">
        {shown.length === 0 && <p className="muted">찾은 자료가 없어요.</p>}
        {shown.map((citation) => (
          <SourceCard
            key={citation.chunk_id}
            ref={(element) => {
              if (element) cards.current.set(citation.number, element)
              else cards.current.delete(citation.number)
            }}
            citation={citation}
            open={open.has(citation.number)}
            full={full.has(citation.number)}
            onToggle={() => setOpen((current) => flip(current, citation.number))}
            onToggleFull={() => setFull((current) => flip(current, citation.number))}
            onLookup={onLookup}
            onOpenPrecedent={onOpenPrecedent}
            blocked={blocked}
          />
        ))}
      </div>
    </aside>
  )
}
