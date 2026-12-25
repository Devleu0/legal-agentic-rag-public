export type AuthorityType =
  | 'statute'
  | 'precedent'
  | 'ordinance'
  | 'administrative_rule'
  | 'web'

export interface Citation {
  number: number
  chunk_id: string
  /** article: named in the question; guessed: named by its legal rewording; scoped: the closest
   * article of a law the rewording named; web: named by a web search;
   * title: an ordinance of the place asked about whose title names the question's subject;
   * reworded: a precedent among the closest to the legal rewording. */
  found_by: 'article' | 'guessed' | 'scoped' | 'web' | 'title' | 'reworded' | 'vector' | 'graph'
  cited_in_answer: boolean
  /** A model read this source and judged it to answer the question. */
  verified: boolean
  document_title: string
  article_number: string
  /** "제3편 채권 › 제5장 불법행위"; empty when the law has no parts or chapters. */
  section_path: string
  effective_date: string
  /** effective_date is after today: the only version on hand is not yet in force. */
  scheduled: boolean
  source_path: string
  source_url: string
  text: string
  authority_type: AuthorityType
  /** Annexes (별표) the article refers to; their tables are not in the data. */
  annexes?: string[]
  court?: string
  decision_date?: string
  case_number?: string
  /** Opens the precedent view (precedents.py); precedents only. */
  document_id?: string
  /** Precedent documents citing this article; absent for precedents. */
  cited_by_precedents?: number
  /** The sentence a model quoted from this source as the answer (verify.py). */
  quote?: string
  /** For a precedent: later overruling and articles amended since (citation_status.py). */
  status?: CitationStatus
  /** For an ordinance: the government and department in charge, to ask about applying. */
  office?: { government: string; department: string }
}

export interface Trust {
  trust_score: number
  threshold: number
  label: 'sufficient' | 'moderate' | 'insufficient'
  relevance: number
  distinctiveness: number
  agreement: number
  authority: number
  exact_match: boolean
  /** Closeness of the best article named by the question's legal rewording. */
  guessed: number
  reasons: string[]
}

/** A page of a document as an image, for POST /document/read. */
export interface ImagePage {
  media_type: 'image/png' | 'image/jpeg' | 'image/webp'
  /** base64, without the data: prefix */
  data: string
}

/** The document the question was asked with (D-68): its length, its files, and whether it reads as a housing lease. */
export interface DocumentInfo {
  chars: number
  files: number
  lease: boolean
}

export interface QueryResult {
  /** Always ANSWERED since 2026-11-11: weak sources are flagged by low_confidence (docs/decisions.md D-26). */
  status: 'ANSWERED'
  answer: string | null
  /** Set when the question was asked with an uploaded document. */
  document?: DocumentInfo
  trust: Trust
  citations: Citation[]
  /** Precedents found for the situation, with code-made result labels (D-70). Absent in older saved answers. */
  similar_cases?: SimilarCase[]
  user_reasons: string[]
  /** The answer stands on weak sources: shown with a warning. */
  low_confidence?: boolean
  /** Why the answer has low confidence, in plain words. */
  warnings?: string[]
  /** What to try next ("겪은 일을 조금 더 자세히 적어 …"), for a low-confidence answer. */
  suggested_action?: string | null
  suggested_questions: string[]
  /** Id of this answer in the audit log, for POST /feedback. */
  audit_id: string
  trajectory: TrajectoryStep[]
  /** The question reworded in legal terms for search, with the articles it names. */
  interpretation: { query: string; articles: string[] } | null
  /** Chunk ids a model checked, and those it judged to answer the question. */
  verification: { supporting: string[]; checked: string[] } | null
  /** Articles the answer names; unsupported ones are in no source and no source cites them. */
  article_check?: ArticleCheck | null
  /** Rule findings (plan.py) the answer still goes against after its one rewrite. */
  rule_check?: { contradicted: string[] } | null
  /** Dates and amounts in the answer that no fact, computation or source backs. */
  number_check?: { unverified: string[] } | null
  /** Ordinance folders searched ("대구광역시/동구"); empty when all were, or none. */
  regions?: string[]
}

/** What a later decision or amendment did to a precedent (D-73). Empty lists say nothing:
 * not "unchanged". */
export interface CitationStatus {
  overruled_by: { document_id: string; case_number: string; court: string; decision_date: string; source: 'reference' | 'body' }[]
  /** Articles listed under 참조조문 whose amendment notes name a date after the decision. */
  changed_articles: { law: string; article: string; amended_on: string; scheduled: boolean; repealed: boolean }[]
}

export interface SimilarCase {
  document_id: string
  court: string
  decision_date: string
  case_number: string
  document_title: string
  result: { label: string | null; order: string }
  /** The court's own first 판시사항 item, cut short. */
  summary: string
  cited_in_answer: boolean
  /** The sentence the answer quoted from it, when one was confirmed. */
  quote?: string
  status?: CitationStatus
}

export interface ArticleMention {
  law: string
  article: string
  status: 'source' | 'mentioned' | 'unsupported'
}

export interface ArticleCheck {
  checked: number
  mentions: ArticleMention[]
  unsupported: ArticleMention[]
}

export interface TrajectoryStep {
  step: string
  article_result_count?: number
  guessed_result_count?: number
  scoped_result_count?: number
  vector_result_count?: number
  graph_result_count?: number
}

export type Rating = 'good' | 'bad'

/** One thread in the sidebar; follow-up questions are added to it. */
export interface Conversation {
  id: string
  createdAt: number
  turns: Turn[]
  /** The person's case as the server last returned it; sent back with each message. */
  case?: CaseState | null
}

export interface CaseFact {
  id: string
  label: string
  value: string
}

export interface CaseState {
  issue: string
  issue_label: string
  domain: 'lease' | 'labor'
  question: string
  facts: Record<string, string>
  fact_list: CaseFact[]
  asked: string[]
  rounds: number
  answered: boolean
  wants?: Wants
}

/** A fact the agent needs before it can answer, and why. */
export interface CaseQuestion {
  id: string
  label: string
  question: string
  why: string
  kind: 'date' | 'yes_no' | 'number' | 'choice'
  options: string[]
}

/** What the rules made of the facts, and what to do next (plan.py). */
export interface CaseAmount {
  label: string
  amount: number
  formula: string[]
  assumptions: string[]
  basis: string
}

export interface PlanCalculator {
  kind: 'notice_pay' | 'severance' | 'court_fee' | 'late_interest'
  start_date?: string
  end_date?: string
}

export interface PlanStep {
  text: string
  basis: string
  deadline: string
  /** A calculator the screen can run with the person's wage (calculators.py). */
  calculator?: PlanCalculator | null
  amount?: CaseAmount | null
  agencies?: string[]
}

/** "상대가 이렇게 말하면": a line the other side often says, and the answer (pushback.py). */
export interface Pushback {
  says: string
  reply: string
  basis: string
}

/** A public body a step sends the person to (agencies.py). */
export interface Agency {
  id: string
  name: string
  does: string
  phone: string
  url: string
  how: string
}

export interface CasePlan {
  diagnosis: string[]
  steps: PlanStep[]
  articles: string[]
  agencies?: Agency[]
  pushbacks?: Pushback[]
}

/** A draft filled in code with the confirmed facts (documents.py). */
export interface CaseDocument {
  id: string
  title: string
  purpose: string
  body: string
  blanks: string[]
  how_to_send: string[]
  attachments: string[]
}

/** Help beside a case's answer (guide.py). */
export interface CaseGuide {
  issue: string
  /** Questions a person goes on with, answered in the same case. */
  follow_ups: string[]
}

/** Where the service stops, for a question outside its cases (scope.py). */
export interface CaseScope {
  area: 'criminal' | 'commercial_lease' | 'local' | 'other'
  text: string
  /** For a local question: the ordinance folders searched; empty when no place was known. */
  regions?: string[]
  agencies: Agency[]
}

/** Emergency contacts for a message that shows danger to life or body (crisis.py). */
export interface CrisisNotice {
  id: string
  label: string
  contacts: Agency[]
}

/** What POST /case/stream sends, in order. */
export type CaseStreamEvent =
  | { type: 'ask'; data: { action: 'ask'; case: CaseState; questions: CaseQuestion[]; crisis?: CrisisNotice[] } }
  | { type: 'plan'; data: { case: CaseState | null; plan?: CasePlan | null; documents?: CaseDocument[]; scope?: CaseScope | null; guide?: CaseGuide | null; wants?: Wants; crisis?: CrisisNotice[] } }
  | { type: 'stage'; data: { step: string } }
  | { type: 'result'; data: QueryResult }
  | { type: 'error'; data: { detail: string } }

export type CaseResponse =
  | { action: 'ask'; case: CaseState; questions: CaseQuestion[] }
  | { action: 'answer'; case: CaseState | null; result: QueryResult; plan?: CasePlan | null; documents?: CaseDocument[] }

export interface ArticleVersion {
  /** "불법행위의 내용" from "제750조 (불법행위의 내용)". */
  heading: string
  chunk_id: string
  document_title: string
  authority_type: AuthorityType
  source_path: string
  source_url: string
  effective_date: string
  scheduled?: boolean
  section_path: string
  text: string
}

export interface CitingPrecedent {
  chunk_id: string
  /** Opens the precedent view. */
  document_id: string
  document_title: string
  source_url: string
  court: string
  decision_date: string
  case_number: string
}

export interface ArticleMatch {
  title: string
  article_number: string
  versions: ArticleVersion[]
  cited_by: {
    precedent_documents: number
    other_documents: number
    recent_precedents: CitingPrecedent[]
  }
  same_chapter: { title: string; article_number: string; heading: string }[]
}

export interface ArticleLookup {
  query: string
  articles: ArticleMatch[]
  unknown_laws: string[]
}

/** What a turn sent to POST /case/stream, kept so it can be sent again as it was. */
export interface TurnRequest {
  /** '' when the person only picked answers on a question card or skipped it. */
  message: string
  answers?: Record<string, string>
  skip?: boolean
  /** The conversation's case when this was sent. */
  case?: CaseState | null
}

/** "document": a letter or form drafted; "contract_check": a lease looked over. */
export type Wants = 'document' | 'contract_check' | null

export interface Turn {
  id: number
  /** What the bubble shows: the message, or a label for answers picked on a card. */
  question: string
  askedAt: number
  /** Unset for a summary turn and for turns saved before this was kept. */
  request?: TurnRequest
  /** How long the answer took, shown as "답변 4.2초". */
  durationMs?: number
  result?: QueryResult
  /** Set instead of result when the question was just an article, e.g. "민법 750조". */
  article?: ArticleLookup
  /** Set instead of result when the question was just a case number, e.g. "2019다12345". */
  precedentRef?: { documentId: string }
  /** Set while a case number is being looked up, so the turn shows a lookup status, not answer progress. */
  lookup?: 'precedent'
  /** Set instead of result when the agent needs facts first. */
  questions?: CaseQuestion[]
  /** Facts known when this answer was written, shown above it. */
  caseFacts?: CaseFact[]
  /** The diagnosis and steps shown with this answer. */
  plan?: CasePlan | null
  /** Drafts shown with this answer. */
  documents?: CaseDocument[]
  /** Shown for a question outside the cases the agent sees through. */
  scope?: CaseScope | null
  /** Follow-up questions for a case. */
  guide?: CaseGuide | null
  /** What the first message asked to be made, read by the model with the case (D-75). */
  wants?: Wants
  /** Steps done and papers gathered, ticked on the plan ("step:…", "item:…"). */
  checked?: string[]
  /** Emergency contacts, shown above everything else in the turn. */
  crisis?: CrisisNotice[]
  /** The last step of the answer that finished, while it is being written. */
  stage?: string
  error?: string
  rating?: Rating
  /** A plain-language summary of an earlier answer ("쉽게 요약"), set instead of result. */
  summary?: AnswerSummary
}

export interface AnswerSummary {
  /** The answer it summarizes, as shown in that turn. */
  ofTurn: number
  /** Unset while it is being written. */
  text?: string
  /** Sentences cut for a number the answer does not have. */
  dropped?: number
}

/** A field on a "문서 만들기" form (forms.py). */
export interface DocumentField {
  id: string
  label: string
  kind: 'date' | 'yes_no' | 'number' | 'choice' | 'text' | 'long_text'
  hint: string
  options: string[]
}

export interface DocumentTemplate {
  id: string
  title: string
  summary: string
  group: string
  fields: DocumentField[]
}

/** Something kept in "보관함" in this browser: a draft as edited, a summary or an answer. */
export interface SavedItem {
  id: string
  kind: 'document' | 'summary' | 'answer' | 'memo' | 'precedent'
  title: string
  body: string
  savedAt: number
  /** The question it answered, for a summary or an answer. */
  question?: string
  how_to_send?: string[]
  attachments?: string[]
  blanks?: string[]
}

export interface SourceStats {
  authority_type: AuthorityType
  documents: number
  chunks: number
  latest_effective_date: string | null
}

export interface Meta {
  documents: number | null
  latest_effective_date: string | null
  built_at: string | null
  sources: SourceStats[]
}

/** An article a contract finding rests on, as stored (contract.py). */
export interface ContractBasis {
  law: string
  article: string
  /** Empty when the article is not in the data; the name is still shown. */
  text: string
  source_url: string
  effective_date: string
  /** Sentences of the article to mark. */
  quotes: string[]
}

export type ContractSeverity = 'invalid' | 'caution' | 'check'

/** A clause a rule applies to: the model picked it, the words are the clause's own,
 * and what it says is the rule's, written by hand. */
export interface ContractFinding {
  clause: number
  rule: string
  quote: string
  label: string
  severity: ContractSeverity
  severity_label: string
  explanation: string
  action: string
  basis: ContractBasis[]
}

export interface ContractResult {
  clauses: { number: number; text: string }[]
  findings: ContractFinding[]
  /** Every rule checked, found or not. */
  rules: { id: string; label: string; severity: ContractSeverity }[]
  /** The contract was longer than the check reads. */
  truncated: boolean
}

/** A precedent in a list on the precedent view (precedents.py). */
export interface PrecedentCard {
  document_id: string
  document_title: string
  court: string
  decision_date: string
  case_number: string
  source_url: string
}

/** One precedent as GET /precedents/{id} returns it (D-69). */
export interface PrecedentDetail extends PrecedentCard {
  case_type: string
  source_path: string
  result: {
    /** A rule over the 주문 text; null when the order is not clearly one of the known results. */
    label: string | null
    unclear_text: string
    /** The 주문 as written, always shown beside the label. */
    order: string
  }
  /** The court's own 판시사항 and 판결요지. */
  highlights: { heading: string; text: string }[]
  sections: { key: 'summary' | 'holding' | 'articles' | 'cases' | 'order' | 'full'; heading: string; text: string }[]
  referenced_articles: { text: string; lookups: string[] }[]
  status?: CitationStatus
  /** Counted from the 참조판례 of the precedents in our collection only. */
  cited_by: { available: boolean; count: number; precedents: PrecedentCard[] }
  cites: { case_number: string; court: string; decision_date: string; document_id: string | null; document_title: string }[]
  similar: { available: boolean; precedents: PrecedentCard[] }
  /** Other files carrying the same case number, when it was looked up by number. */
  other_matches?: PrecedentCard[]
}
