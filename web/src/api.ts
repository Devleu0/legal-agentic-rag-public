import type { ArticleLookup, ImagePage, CaseAmount, CaseDocument, CaseState, CaseStreamEvent, ContractResult, DocumentTemplate, Meta, PlanCalculator, PrecedentDetail, QueryResult, Rating } from './types'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')

/** The message the screen shows; the technical detail goes to the console. */
const UNAVAILABLE = '잠시 답변을 만들 수 없어요. 조금 뒤에 다시 보내 주세요.'
/** QUERY_RATE_LIMIT_PER_MINUTE on the API: say when to try again. */
const RATE_LIMITED = '질문이 많이 몰렸어요. 1분쯤 뒤에 다시 보내 주세요.'
/** 422: the API would not take what was sent, so sending it again as it is will not help. */
export const INVALID = '입력한 내용을 처리할 수 없어요. 내용을 확인해 주세요.'
const INVALID_QUESTION = '보낸 내용을 처리할 수 없어요. 질문을 2자 이상 4,000자 이하로 적어 다시 보내 주세요.'
/** The answer stopped part-way: the connection dropped or what arrived could not be read. */
const INTERRUPTED = '답변을 받다가 연결이 끊겼어요. 다시 보내 주세요.'

/** The person pressed stop (or the page aborted the request): not a failure to report. */
export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

/** A request the API never answers gives up after this, instead of leaving the screen
 * busy until the browser does. Long enough for a contract check or a scanned page read. */
export const REQUEST_TIMEOUT_MS = 180_000

/** The caller's stop and the timeout together; the timeout alone when nothing is passed. */
export function withTimeout(signal: AbortSignal | null | undefined, ms = REQUEST_TIMEOUT_MS): AbortSignal {
  const timeout = AbortSignal.timeout(ms)
  return signal ? AbortSignal.any([signal, timeout]) : timeout
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, signal: withTimeout(init?.signal) })
  } catch (error) {
    if (isAbort(error)) throw error
    console.warn(`API ${path} unreachable`, error)
    throw new Error(navigator.onLine ? UNAVAILABLE : '인터넷 연결을 확인해 주세요.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    console.warn(`API ${path} failed: HTTP ${response.status}`, body?.detail)
    throw new Error(response.status === 429 ? RATE_LIMITED : response.status === 422 ? INVALID : UNAVAILABLE)
  }
  return response.json()
}

export function askQuestion(question: string, topK: number, signal?: AbortSignal): Promise<QueryResult> {
  return request('/query', {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, top_k: topK }),
  })
}

/** One turn of a conversation about the person's own case, as server-sent events: the
 * questions, or the plan at once, each step of the answer as it finishes, then the answer. */
export async function streamCase(
  message: string,
  caseState: CaseState | null | undefined,
  options: {
    answers?: Record<string, string>
    skip?: boolean
    topK: number
    home?: string
    /** The text of the attached documents and their number: facts for the answer, not kept (D-68). */
    document?: string
    documentFiles?: number
    signal?: AbortSignal
  },
  onEvent: (event: CaseStreamEvent) => void,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}/case/stream`, {
      method: 'POST',
      signal: options.signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message,
        case: caseState ?? null,
        answers: options.answers ?? null,
        skip: options.skip ?? false,
        top_k: options.topK,
        home: options.home || null,
        document: options.document || null,
        document_files: options.document ? (options.documentFiles ?? 1) : 0,
      }),
    })
  } catch (error) {
    if (isAbort(error)) throw error
    console.warn('API /case/stream unreachable', error)
    throw new Error(navigator.onLine ? UNAVAILABLE : '인터넷 연결을 확인해 주세요.')
  }
  if (!response.ok || !response.body) {
    console.warn(`API /case/stream failed: HTTP ${response.status}`)
    throw new Error(response.status === 429 ? RATE_LIMITED : response.status === 422 ? INVALID_QUESTION : UNAVAILABLE)
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  // "ask" and "result" end a turn; a stream that closes before either left the screen
  // waiting on an answer that was never coming.
  let finished = false
  for (;;) {
    let chunk: ReadableStreamReadResult<string>
    try {
      chunk = await reader.read()
    } catch (error) {
      if (isAbort(error) || options.signal?.aborted) throw new DOMException('Aborted', 'AbortError')
      console.warn('API /case/stream cut off', error)
      throw new Error(INTERRUPTED)
    }
    if (chunk.done) break
    buffer += chunk.value
    let end = buffer.indexOf('\n\n')
    while (end >= 0) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      const type = /^event: (.*)$/m.exec(block)?.[1]
      const data = /^data: (.*)$/m.exec(block)?.[1]
      if (type && data) {
        let event: CaseStreamEvent
        try {
          event = { type, data: JSON.parse(data) } as CaseStreamEvent
        } catch (error) {
          console.warn('API /case/stream sent unreadable data', error)
          throw new Error(INTERRUPTED)
        }
        if (event.type === 'error') {
          console.warn('API /case/stream error', event.data.detail)
          throw new Error(UNAVAILABLE)
        }
        if (event.type === 'ask' || event.type === 'result') finished = true
        onEvent(event)
      }
      end = buffer.indexOf('\n\n')
    }
  }
  if (!finished) {
    console.warn('API /case/stream ended without an answer')
    throw new Error(INTERRUPTED)
  }
}

/** What a calculator needs besides the step's own fields (calculators.calculate). */
export interface CalculatorInput {
  monthly_wage?: number
  claim_amount?: number
  procedure?: 'payment_order' | 'complaint'
  e_filing?: boolean
  principal?: number
  commercial?: boolean
  agreed_rate?: number
  service_date?: string
}

export function calculateAmount(input: PlanCalculator & CalculatorInput): Promise<{ amount: CaseAmount | null }> {
  return request('/calculate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function sendFeedback(auditId: string, rating: Rating): Promise<{ id: string }> {
  return request('/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ audit_id: auditId, rating }),
  })
}

export function fetchMeta(): Promise<Meta> {
  return request('/meta')
}

export function lookupArticle(query: string, signal?: AbortSignal): Promise<ArticleLookup> {
  return request(`/articles?q=${encodeURIComponent(query)}`, { signal })
}

// A precedent is about 30KB with its full text; the view and the turn that opened it share one fetch.
const precedents = new Map<string, Promise<PrecedentDetail>>()

function remember(documentId: string, detail: Promise<PrecedentDetail>): Promise<PrecedentDetail> {
  precedents.set(documentId, detail)
  // A failed fetch is not kept, so opening it again tries again.
  detail.catch(() => precedents.delete(documentId))
  return detail
}

export function fetchPrecedent(documentId: string): Promise<PrecedentDetail> {
  return precedents.get(documentId) ?? remember(documentId, request(`/precedents/${encodeURIComponent(documentId)}`))
}

/** The newest decision with this case number ("2019다12345"); 404 shows as an error. */
export async function fetchPrecedentByCase(caseNumber: string, signal?: AbortSignal): Promise<PrecedentDetail> {
  const detail = await request<PrecedentDetail>(`/precedents?case_number=${encodeURIComponent(caseNumber)}`, { signal })
  remember(detail.document_id, Promise.resolve(detail))
  return detail
}

/** A plain-language summary of an answer on screen; nothing is searched or added. */
export function summarizeAnswer(answer: string, question: string, signal?: AbortSignal): Promise<{ summary: string; dropped: number }> {
  return request('/summarize', {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ answer, question }),
  })
}

export function fetchTemplates(): Promise<{ templates: DocumentTemplate[] }> {
  return request('/documents/templates')
}

/** A draft filled in code from the form; 422 when a value is not of its kind. */
export async function draftDocument(template: string, fields: Record<string, string>): Promise<CaseDocument> {
  const { document } = await request<{ document: CaseDocument }>('/documents/draft', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ template, fields }),
  })
  return document
}

/** A housing lease contract read for the terms the API checks (contract.py). Not kept
 * on the server; 422 when no clause could be read from the text. */
export function checkContract(text: string, signal?: AbortSignal): Promise<ContractResult> {
  return request('/contract/check', {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  })
}

/** The text of photos or scanned pages of a document, read by Claude's vision on the API
 * and returned with personal numbers hidden. Neither the images nor the text are kept (D-68). */
export function readDocumentImages(images: ImagePage[], signal?: AbortSignal): Promise<{ text: string; truncated: boolean }> {
  return request('/document/read', {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ images }),
  })
}
