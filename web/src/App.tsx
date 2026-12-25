import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { fetchPrecedentByCase, isAbort, lookupArticle, sendFeedback, streamCase, summarizeAnswer } from './api'
import { Composer } from './components/Composer'
import { ContractView } from './components/ContractView'
import { DocumentsView } from './components/DocumentsView'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Home } from './components/Home'
import { PrecedentView } from './components/PrecedentView'
import { SavedView } from './components/SavedView'
import { Sidebar } from './components/Sidebar'
import { SourcesPanel } from './components/SourcesPanel'
import { TextSize } from './components/TextSize'
import { TurnView } from './components/TurnView'
import { useDocument } from './useDocument'
import { Icon } from './icons'
import { caseNumberOf, isArticleQuery, isCaseNumberQuery, isSummaryRequest } from './routing'
import { clearConversations, conversationsFrom, KEY as CONVERSATIONS_KEY, loadConversations, loadHome, loadSaved, SAVED_KEY, saveConversations, saveHome, saveSaved } from './storage'
import type { CaseDocument, CaseState, Conversation, Rating, SavedItem, Turn, TurnRequest } from './types'

const TOP_K = 5
/** Wider than index.css's laptop breakpoint: the sources panel sits beside the sidebar. */
const WIDE_SCREEN = '(min-width: 1181px)'

function useOnline(): boolean {
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const update = () => setOnline(navigator.onLine)
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => {
      window.removeEventListener('online', update)
      window.removeEventListener('offline', update)
    }
  }, [])
  return online
}

interface Pending {
  conversationId: string
  turnId: number
  since: number
  controller: AbortController
}

export default function App() {
  const [conversations, setConversations] = useState<Conversation[]>(loadConversations)
  // Where the person lives: local questions that name no place are searched there.
  const [home, setHome] = useState(loadHome)
  const [activeId, setActiveId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [panel, setPanel] = useState<{ turnId: number; focused: { number: number; at: number } | null } | null>(null)
  const [sidebarHidden, setSidebarHidden] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  // The main area: a conversation (null), the "문서 만들기" or "계약서 점검" screen, a kept item or a precedent (D-69).
  const [screen, setScreen] = useState<'documents' | 'contract' | { saved: string } | { precedent: string; quote?: string } | null>(null)
  const [saved, setSaved] = useState<SavedItem[]>(loadSaved)
  // The documents attached to the next question and the text a lease is checked from: in
  // state only, never in storage or on the server (D-68).
  const attached = useDocument()
  const [contractText, setContractText] = useState('')
  const nextTurnId = useRef(Math.max(0, ...conversations.flatMap((c) => c.turns.map((turn) => turn.id))) + 1)
  const input = useRef<HTMLTextAreaElement>(null)
  const threadEnd = useRef<HTMLDivElement>(null)
  const threadBox = useRef<HTMLDivElement>(null)
  const threadScroll = useRef(0)
  const online = useOnline()

  const active = conversations.find((conversation) => conversation.id === activeId) ?? null
  const busy = pending !== null

  useEffect(() => saveConversations(conversations), [conversations])
  // Another tab saved: take its lists, or this tab's next save would drop what was asked,
  // kept or deleted there. Each tab saves on every change, so the other's list holds this
  // tab's turns too.
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === CONVERSATIONS_KEY) {
        const next = conversationsFrom(event.newValue)
        if (next) setConversations(next)
      } else if (event.key === SAVED_KEY) {
        setSaved(loadSaved())
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  useEffect(() => {
    if (!pending) return
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - pending.since) / 1000)), 500)
    return () => clearInterval(timer)
  }, [pending])

  // A hidden conversation loses its scroll position, so it is put back where the person left it.
  const screenOpen = screen !== null
  useLayoutEffect(() => {
    if (!screenOpen && threadBox.current) threadBox.current.scrollTop = threadScroll.current
  }, [screenOpen])

  // The drawer takes focus while open, closes on Esc and gives focus back to the menu button.
  const menuButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!drawerOpen) return
    document.querySelector<HTMLElement>('.sidebar button')?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      // Caught before the sources panel's own Esc, so one press closes only the drawer on top.
      event.stopPropagation()
      setDrawerOpen(false)
      menuButton.current?.focus()
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [drawerOpen])

  // A new question keeps itself in view at the bottom; a conversation opened again shows
  // the start of its last answer, where the conclusion is, not the buttons at its very end.
  const shownId = useRef<string | null>(null)
  useEffect(() => {
    const reopened = shownId.current !== activeId
    shownId.current = activeId
    const turns = threadBox.current?.querySelectorAll<HTMLElement>(':scope > .turn')
    const last = turns?.[turns.length - 1]
    if (reopened && last) last.scrollIntoView({ block: 'start' })
    else threadEnd.current?.scrollIntoView({ block: 'end' })
  }, [active?.turns.length, activeId])

  // "/" jumps to the question box from anywhere but another text field.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.key === '/' && !target.closest('input, textarea, [contenteditable="true"]')) {
        event.preventDefault()
        input.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const updateTurn = (conversationId: string, turnId: number, change: Partial<Turn>) =>
    setConversations((current) =>
      current.map((conversation) =>
        conversation.id === conversationId
          ? { ...conversation, turns: conversation.turns.map((turn) => (turn.id === turnId ? { ...turn, ...change } : turn)) }
          : conversation,
      ),
    )

  const setCase = (conversationId: string, caseState: CaseState | null) =>
    setConversations((current) =>
      current.map((conversation) => (conversation.id === conversationId ? { ...conversation, case: caseState } : conversation)),
    )

  /** Keep something in "보관함", newest first; false when the browser would not keep it. */
  const keep = (item: Omit<SavedItem, 'id' | 'savedAt'>): boolean => {
    const next = [{ ...item, id: `s${Date.now()}`, savedAt: Date.now() }, ...saved]
    if (!saveSaved(next)) return false
    setSaved(next)
    return true
  }

  const keepDocument = (document: CaseDocument, text: string) =>
    keep({ kind: 'document', title: document.title, body: text, how_to_send: document.how_to_send, attachments: document.attachments, blanks: document.blanks })

  const changeSaved = (id: string, body: string): boolean => {
    const next = saved.map((item) => (item.id === id ? { ...item, body, savedAt: Date.now() } : item))
    if (!saveSaved(next)) return false
    setSaved(next)
    return true
  }

  const deleteSaved = (id: string): boolean => {
    const next = saved.filter((item) => item.id !== id)
    if (!saveSaved(next)) return false
    setSaved(next)
    setScreen(null)
    return true
  }

  /** The answer of `source` in plain words, as a new turn asked as `display`. */
  async function summarize(source: Turn, display: string) {
    const answer = source.result?.answer
    if (busy || !online || !active || !answer) return
    const conversationId = active.id
    const turn: Turn = { id: nextTurnId.current++, question: display, askedAt: Date.now(), summary: { ofTurn: source.id } }
    setConversations((current) =>
      current.map((conversation) => (conversation.id === conversationId ? { ...conversation, turns: [...conversation.turns, turn] } : conversation)),
    )
    setDraft('')
    setElapsed(0)
    const controller = new AbortController()
    setPending({ conversationId, turnId: turn.id, since: turn.askedAt, controller })
    try {
      const { summary, dropped } = await summarizeAnswer(answer, source.question, controller.signal)
      updateTurn(conversationId, turn.id, { summary: { ofTurn: source.id, text: summary, dropped }, durationMs: Date.now() - turn.askedAt })
    } catch (error) {
      updateTurn(conversationId, turn.id, { error: isAbort(error) ? '요약을 멈췄어요.' : error instanceof Error ? error.message : String(error) })
    } finally {
      setPending(null)
    }
  }

  const keepTurn = (turn: Turn): boolean => {
    if (turn.summary?.text) {
      const source = active?.turns.find((other) => other.id === turn.summary!.ofTurn)
      const question = source?.question ?? turn.question
      return keep({ kind: 'summary', title: question.slice(0, 80), body: turn.summary.text, question })
    }
    return keep({ kind: 'answer', title: turn.question.slice(0, 80), body: turn.result?.answer ?? '', question: turn.question })
  }

  /** Send a message, or answers picked on a question card (shown as `display`), or a skip. */
  async function ask(question: string, reply?: { answers?: Record<string, string>; skip?: boolean; display: string }) {
    const trimmed = question.trim()
    if ((!reply && trimmed.length < 2) || busy || !online) return
    const lastAnswer = [...(active?.turns ?? [])].reverse().find((turn) => turn.result?.status === 'ANSWERED' && turn.result.answer)
    // "요약해 줘", "쉽게 설명해 주세요": the last answer in plain words. Sent as a new
    // question it found no sources.
    if (!reply && lastAnswer && isSummaryRequest(trimmed)) {
      await summarize(lastAnswer, trimmed)
      return
    }
    await send(
      { message: reply ? '' : trimmed, answers: reply?.answers, skip: reply?.skip, case: active?.case ?? null },
      reply ? reply.display : trimmed,
    )
  }

  /** One turn of the conversation on screen: `request` as it is, shown as `display`.
   * "다시 답하기" and an error's "다시 보내기" come here with the turn's own request, so
   * answers picked on a card are sent again rather than the label that stood for them. */
  async function send(request: TurnRequest, display: string) {
    if (busy || !online) return
    // Typed in the question box, as opposed to picked on a question card.
    const typed = !request.answers && !request.skip
    const turn: Turn = { id: nextTurnId.current++, question: display, askedAt: Date.now(), request }
    const conversationId = active?.id ?? `c${Date.now()}`
    setConversations((current) => {
      const existing = current.find((conversation) => conversation.id === conversationId)
      const updated = existing
        ? { ...existing, turns: [...existing.turns, turn] }
        : { id: conversationId, createdAt: turn.askedAt, turns: [turn] }
      // The conversation asked in last goes to the top of the sidebar.
      return [updated, ...current.filter((conversation) => conversation.id !== conversationId)]
    })
    setActiveId(conversationId)
    setDraft('')
    setElapsed(0)
    setDrawerOpen(false)
    const controller = new AbortController()
    setPending({ conversationId, turnId: turn.id, since: turn.askedAt, controller })
    try {
      // Just a case number ("2019다12345"): show that precedent, no AI answer.
      if (typed && isCaseNumberQuery(request.message)) {
        updateTurn(conversationId, turn.id, { lookup: 'precedent' })
        try {
          const precedent = await fetchPrecedentByCase(caseNumberOf(request.message), controller.signal)
          updateTurn(conversationId, turn.id, { precedentRef: { documentId: precedent.document_id }, lookup: undefined, durationMs: Date.now() - turn.askedAt })
          return
        } catch (error) {
          // Not in our data, or the lookup failed: the question is still answered.
          updateTurn(conversationId, turn.id, { lookup: undefined })
          if (isAbort(error)) throw error
        }
      }
      // Just a law name and an article number ("민법 750", "근로기준법 제26조"): show the
      // article itself instead of an AI answer.
      if (typed && isArticleQuery(request.message)) {
        try {
          const article = await lookupArticle(request.message, controller.signal)
          if (article.articles.length > 0) {
            updateTurn(conversationId, turn.id, { article, durationMs: Date.now() - turn.askedAt })
            return
          }
        } catch (error) {
          // The lookup is a shortcut: when it fails the question is still answered.
          if (isAbort(error)) throw error
        }
      }
      const options = {
        answers: request.answers,
        skip: request.skip,
        topK: TOP_K,
        home,
        document: attached.reading ? undefined : attached.text.trim(),
        documentFiles: attached.count,
        signal: controller.signal,
      }
      await streamCase(request.message, request.case, options, (event) => {
        if (event.type === 'ask') {
          setCase(conversationId, event.data.case)
          updateTurn(conversationId, turn.id, {
            questions: event.data.questions,
            crisis: event.data.crisis,
            durationMs: Date.now() - turn.askedAt,
          })
        } else if (event.type === 'plan') {
          // Computed in code, so it is on screen while the answer is still being written.
          setCase(conversationId, event.data.case)
          updateTurn(conversationId, turn.id, {
            caseFacts: event.data.case?.fact_list,
            plan: event.data.plan,
            documents: event.data.documents,
            scope: event.data.scope,
            guide: event.data.guide,
            wants: event.data.wants,
            crisis: event.data.crisis,
          })
        } else if (event.type === 'stage') {
          updateTurn(conversationId, turn.id, { stage: event.data.step })
        } else if (event.type === 'result') {
          updateTurn(conversationId, turn.id, { result: event.data, durationMs: Date.now() - turn.askedAt })
          // Where the sources fit beside the sidebar, show them without a click.
          if (event.data.status === 'ANSWERED' && matchMedia(WIDE_SCREEN).matches) {
            setPanel({ turnId: turn.id, focused: null })
          }
        }
      })
    } catch (error) {
      updateTurn(conversationId, turn.id, {
        error: isAbort(error) ? '답변을 멈췄어요.' : error instanceof Error ? error.message : String(error),
      })
      // Keep the question so the person can change it; "다시 보내기" on the turn sends
      // it, or the answers picked on a card, again as they were.
      if (typed) setDraft((current) => current || request.message)
    } finally {
      setPending(null)
    }
  }

  async function rate(conversationId: string, turn: Turn, rating: Rating) {
    if (!turn.result?.audit_id) return
    await sendFeedback(turn.result.audit_id, rating)
    updateTurn(conversationId, turn.id, { rating })
  }

  const closePanel = useCallback(() => setPanel(null), [])
  const startNew = () => {
    attached.clear()
    setActiveId(null)
    setScreen(null)
    setPanel(null)
    setDrawerOpen(false)
    input.current?.focus()
  }

  const savedItem = screen && typeof screen === 'object' && 'saved' in screen ? saved.find((item) => item.id === screen.saved) : undefined
  const openPrecedent = (documentId: string, quote?: string) => {
    setScreen({ precedent: documentId, quote })
    setPanel(null)
    setDrawerOpen(false)
  }
  const panelTurn = active?.turns.find((turn) => turn.id === panel?.turnId)
  const lastTurn = active?.turns[active.turns.length - 1]
  const dockPlaceholder = lastTurn?.article ? '이 조문에 대해 이어서 질문하기' : '이어서 질문하기'

  // Nothing can be sent while an answer is being written or the connection is down:
  // the buttons that would send are disabled rather than left to do nothing.
  const blocked = busy || !online

  const composer = (variant: 'home' | 'dock') => (
    <Composer
      ref={input}
      variant={variant}
      value={draft}
      onChange={setDraft}
      onSend={() => ask(draft)}
      onStop={() => pending?.controller.abort()}
      busy={busy}
      disabled={!online}
      document={attached}
      placeholder={variant === 'home' ? '겪고 있는 일을 평소 말로 적어 보세요.' : dockPlaceholder}
    />
  )

  return (
    <div className={`shell${sidebarHidden ? ' shell--sidebar-hidden' : ''}${drawerOpen ? ' shell--drawer' : ''}${panelTurn?.result ? ' shell--panel' : ''}`}>
      {drawerOpen && <div className="backdrop backdrop--drawer" onClick={() => setDrawerOpen(false)} aria-hidden="true" />}
      <Sidebar
        conversations={conversations}
        activeId={activeId}
        busy={busy}
        home={home}
        onHomeChange={(place) => {
          setHome(place)
          saveHome(place)
        }}
        onSelect={(id) => {
          attached.clear()
          setActiveId(id)
          setScreen(null)
          setPanel(null)
          setDrawerOpen(false)
        }}
        onNew={startNew}
        onClear={() => {
          // Nothing else holds this history, so the person confirms before it is gone.
          const count = conversations.length
          if (!window.confirm(`대화 기록 ${count}개를 모두 지울까요? 체크한 할 일과 확인한 사실도 함께 지워지고, 되돌릴 수 없어요.`)) return
          setConversations([])
          setActiveId(null)
          setPanel(null)
          clearConversations()
        }}
        onDelete={(id) => {
          const conversation = conversations.find((item) => item.id === id)
          if (!conversation || !window.confirm(`"${conversation.turns[0]?.question ?? ''}" 대화를 지울까요? 체크한 할 일과 확인한 사실도 함께 지워지고, 되돌릴 수 없어요.`)) return
          setConversations((current) => current.filter((item) => item.id !== id))
          if (activeId === id) {
            setActiveId(null)
            setPanel(null)
          }
        }}
        onCollapse={() => {
          setSidebarHidden(true)
          setDrawerOpen(false)
        }}
        saved={saved}
        screen={screen}
        onOpenDocuments={() => {
          setScreen('documents')
          setPanel(null)
          setDrawerOpen(false)
        }}
        onOpenContract={() => {
          setContractText('')
          setScreen('contract')
          setPanel(null)
          setDrawerOpen(false)
        }}
        onOpenSaved={(id) => {
          setScreen({ saved: id })
          setPanel(null)
          setDrawerOpen(false)
        }}
      />

      <main className="main">
        <header className="topbar">
          <button ref={menuButton} type="button" className="icon-button topbar__menu" aria-expanded={drawerOpen} onClick={() => setDrawerOpen(true)} aria-label="대화 기록 열기">
            <Icon name="menu" />
          </button>
          {sidebarHidden && (
            <button type="button" className="icon-button topbar__reopen" onClick={() => setSidebarHidden(false)} aria-label="사이드바 열기" title="사이드바 열기">
              <Icon name="panel" />
            </button>
          )}
          {/* The home screen and the other screens have their own heading; an empty one is not left for screen readers. */}
          {!screen && active?.turns[0]?.question ? <h1 className="topbar__title">{active.turns[0].question}</h1> : <span className="topbar__title" />}
          <TextSize />
          {(active || screen) && (
            <button type="button" className="icon-button topbar__new" onClick={startNew} disabled={busy} aria-label="새 질문" title="새 질문">
              <Icon name="plus" />
            </button>
          )}
        </header>

        {!online && (
          <div className="offline" role="alert">
            인터넷 연결을 확인해 주세요. 연결되면 바로 질문할 수 있어요.
          </div>
        )}

        {/* A stored answer the screen cannot draw fails here, leaving the sidebar to move on with. */}
        {/* Another screen is drawn beside the conversation, which stays mounted but hidden underneath:
            blanks filled in a draft, a calculation or an edited memo are still there when the person comes back. */}
        {screen && (
        <ErrorBoundary key={typeof screen === 'string' ? screen : 'saved' in screen ? screen.saved : screen.precedent}>
        {screen === 'documents' ? (
          <div className="thread">
            <DocumentsView onSave={keepDocument} />
          </div>
        ) : screen === 'contract' ? (
          <div className="thread">
            <ContractView key={contractText} initialText={contractText} />
          </div>
        ) : screen && 'precedent' in screen ? (
          <div className="thread">
            <PrecedentView
              key={screen.precedent}
              target={{ documentId: screen.precedent }}
              quote={screen.quote}
              onOpen={openPrecedent}
              onLookup={(query) => {
                setScreen(null)
                ask(query)
              }}
              onSave={(title, body) => keep({ kind: 'precedent', title, body })}
              onBack={() => setScreen(null)}
              blocked={blocked}
            />
          </div>
        ) : (
          <div className="thread">
            {savedItem ? (
              <SavedView key={savedItem.id} item={savedItem} onChange={(body) => changeSaved(savedItem.id, body)} onDelete={() => deleteSaved(savedItem.id)} />
            ) : (
              <p className="muted">보관함에 없는 항목이에요.</p>
            )}
          </div>
        )}
        </ErrorBoundary>
        )}

        {/* A stored answer the screen cannot draw fails here, leaving the sidebar to move on with. */}
        <ErrorBoundary key={activeId ?? 'home'}>
        {active ? (
          <div className="conversation" hidden={screen !== null}>
            {/* One short line for screen readers instead of the whole thread read aloud as it changes. */}
            <p className="sr-only" role="status">
              {announcement(active.turns[active.turns.length - 1], busy)}
            </p>
            <div
              className="thread"
              ref={threadBox}
              onScroll={(event) => {
                if (!screenOpen) threadScroll.current = event.currentTarget.scrollTop
              }}
            >
              {active.turns.map((turn) => (
                <TurnView
                  key={turn.id}
                  turn={turn}
                  elapsed={pending?.turnId === turn.id ? elapsed : 0}
                  selected={panel?.turnId === turn.id ? (panel.focused?.number ?? null) : null}
                  panelOpen={panel?.turnId === turn.id}
                  onOpenSource={(number) => setPanel({ turnId: turn.id, focused: { number, at: Date.now() } })}
                  onOpenPanel={() => setPanel({ turnId: turn.id, focused: null })}
                  onAsk={ask}
                  onOpenPrecedent={openPrecedent}
                  // Turns saved before the request was kept only have the text shown.
                  onRetry={() => (turn.request ? send(turn.request, turn.question) : ask(turn.question))}
                  // An older turn's request holds the case as it was then (see onRetry above).
                  canRetryError={!!turn.request && turn.id === active.turns[active.turns.length - 1]?.id}
                  blocked={blocked}
                  onRate={(rating) => rate(active.id, turn, rating)}
                  onReply={(answers, display) => ask('', { answers, display })}
                  onSkip={() => ask('', { skip: true, display: '건너뛰고 지금 답 받기' })}
                  isLast={turn.id === active.turns[active.turns.length - 1]?.id && !busy}
                  onSummarize={blocked ? undefined : () => summarize(turn, '이 답변을 쉽게 요약해 주세요')}
                  onSave={() => keepTurn(turn)}
                  onSaveDocument={keepDocument}
                  onOpenScreen={(target) => {
                    setScreen(target)
                    setPanel(null)
                  }}
                  onCheckContract={
                    attached.text.trim()
                      ? () => {
                          setContractText(attached.text)
                          setScreen('contract')
                          setPanel(null)
                        }
                      : undefined
                  }
                  onSavePrecedent={(title, body) => keep({ kind: 'precedent', title, body })}
                  caseState={active.case}
                  onSaveMemo={(title, body) => keep({ kind: 'memo', title, body, question: turn.question })}
                  onToggleCheck={(key) => {
                    const checked = turn.checked ?? []
                    updateTurn(active.id, turn.id, { checked: checked.includes(key) ? checked.filter((item) => item !== key) : [...checked, key] })
                  }}
                />
              ))}
              <div ref={threadEnd} />
            </div>
            <div className="dock">
              {composer('dock')}
              <p className="disclaimer">답변은 참고용이며 법률 자문이 아니에요. 원문을 꼭 확인하세요.</p>
            </div>
          </div>
        ) : screen ? null : (
          <Home
            composer={composer('home')}
            onAsk={ask}
            blocked={blocked}
            home={home}
            onHomeChange={(place) => {
              setHome(place)
              saveHome(place)
            }}
          />
        )}
        </ErrorBoundary>
      </main>

      {panelTurn?.result && panel && (
        <>
          <div className="backdrop backdrop--sheet" onClick={closePanel} aria-hidden="true" />
          <SourcesPanel
            key={panelTurn.id}
            citations={panelTurn.result.citations}
            focused={panel.focused}
            onClose={closePanel}
            blocked={blocked}
            onOpenPrecedent={openPrecedent}
            onLookup={(query) => {
              closePanel()
              ask(query)
            }}
          />
        </>
      )}
    </div>
  )
}

/** What changed in the last turn, said once. */
function announcement(turn: Turn | undefined, busy: boolean): string {
  if (!turn) return ''
  if (busy) return '답변을 찾고 있어요.'
  if (turn.error) return '답변을 만들지 못했어요. 다시 보내기 버튼이 있어요.'
  if (turn.result?.status === 'ANSWERED') return '답변이 도착했어요. 결론, 가장 먼저 할 일, 도움받을 곳 순서로 보여 드려요.'
  if (turn.questions) return '정확히 답하려고 몇 가지를 여쭤봐요.'
  if (turn.summary?.text) return '쉬운 요약이 나왔어요.'
  return ''
}
