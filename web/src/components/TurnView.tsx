import { Icon } from '../icons'
import type { CaseDocument, CaseState, Rating, Turn } from '../types'
import { plainLines, splitAnswer } from '../answerSections'
import { AnswerActions } from './AnswerActions'
import { AnswerDetails, AnswerOverview } from './AnswerOverview'
import { AnswerText } from './AnswerText'
import { ArticleView } from './ArticleView'
import { PrecedentView } from './PrecedentView'
import { ArticleWarning } from './ArticleWarning'
import { AskCard } from './AskCard'
import { CaseFacts } from './CaseFacts'
import { ConsultMemo } from './ConsultMemo'
import { CaseTimeline } from './CaseTimeline'
import { CrisisNotice } from './CrisisNotice'
import { DocumentCard } from './DocumentCard'
import { LowConfidence } from './LowConfidence'
import { PlanCard } from './PlanCard'
import { ScopeNotice } from './ScopeNotice'
import { SimilarCases } from './SimilarCases'
import { SourcesLink } from './SourcesLink'
import { StatusLine } from './StatusLine'
import { SummaryCard } from './SummaryCard'
import { TrustBand } from './TrustBand'

const SLOW_SECONDS = 15
// Shown after each step of the answer finishes (orchestrator.query_events).
const STEPS = [
  { label: '조문 찾기', doing: '조문을 찾는 중이에요', doneAfter: ['retrieve', 'assess', 'web_search', 'answer'] },
  { label: '근거 확인', doing: '근거를 확인하는 중이에요', doneAfter: ['assess', 'answer'] },
  { label: '답변 쓰고 점검하기', doing: '답변을 쓰고 점검하는 중이에요', doneAfter: ['answer'] },
]
const FINISHING = '마무리하는 중이에요'

interface Props {
  turn: Turn
  elapsed: number
  /** The citation number open in the sources panel, when it belongs to this turn. */
  selected: number | null
  /** The sources panel shows this turn's sources. */
  panelOpen: boolean
  onOpenSource: (number: number) => void
  onOpenPanel: () => void
  onAsk: (question: string) => void
  /** Open a precedent's view as the main screen (D-69). */
  onOpenPrecedent: (documentId: string, quote?: string) => void
  /** Send this turn's request again as it was. */
  onRetry: () => void
  /** The turn kept its request, so a failed one can be sent again from the error. */
  canRetryError: boolean
  /** Nothing can be sent now (an answer is being written, or offline): sending buttons are disabled. */
  blocked: boolean
  onRate: (rating: Rating) => Promise<void>
  /** Answers picked on this turn's question card; only the last turn's card takes them. */
  onReply: (answers: Record<string, string>, display: string) => void
  onSkip: () => void
  isLast: boolean
  /** Summarize this turn's answer in plain words; unset while another is being written. */
  onSummarize?: () => void
  /** Keep this turn's answer or summary in "보관함". */
  onSave: () => boolean
  onSaveDocument: (document: CaseDocument, text: string) => boolean
  /** Send the uploaded document to the contract check; unset once the document is taken off. */
  onCheckContract?: () => void
  /** Open the "문서 만들기" or "계약서 점검" screen, offered when the message asked for one. */
  onOpenScreen: (screen: 'documents' | 'contract') => void
  /** Tick or untick a step or a paper on the plan. */
  onToggleCheck: (key: string) => void
  /** The conversation's case, for the consult memo. */
  caseState?: CaseState | null
  onSaveMemo: (title: string, body: string) => boolean
  /** Keep a precedent's summary in 보관함. */
  onSavePrecedent: (title: string, body: string) => boolean
}

/** One question and what came back: progress, an answer (with a warning when its sources are weak), an article or an error. */
export function TurnView({ turn, elapsed, selected, panelOpen, onOpenSource, onOpenPanel, onAsk, onOpenPrecedent, onRetry, canRetryError, blocked, onRate, onReply, onSkip, isLast, onSummarize, onSave, onSaveDocument, onCheckContract, onOpenScreen, onToggleCheck, caseState, onSaveMemo, onSavePrecedent }: Props) {
  const { result } = turn
  const pending = !result && !turn.article && !turn.precedentRef && !turn.questions && !turn.error && !turn.summary
  const answered = result?.status === 'ANSWERED' && !!result.answer
  const sections = answered ? splitAnswer(result.answer ?? '') : null
  // The conclusion is on the first screen, and the answer's own steps when the rules made none.
  const shown = new Set<string>(['conclusion', 'unknown', ...(turn.plan?.steps.length ? [] : ['todo'])])
  // Asked for a draft ("내용증명 써 줘"): the case's drafts come first, above the answer,
  // which still follows in case the message was a question after all (D-75).
  const draftsFirst = turn.wants === 'document' && !!turn.documents?.length

  return (
    <section className="turn">
      <p className="bubble">{turn.question}</p>

      <CrisisNotice notices={turn.crisis} />

      {pending && turn.lookup === 'precedent' && (
        <div className="progress-card" role="status">
          <div className="progress-card__head">
            <Icon name="loader" size={16} className="spin" />
            <strong>판례를 불러오고 있어요</strong>
          </div>
        </div>
      )}

      {pending && !turn.lookup && (
        <div className="progress-card" role="status">
          <div className="progress-card__head">
            <Icon name="loader" size={16} className="spin" />
            <strong>{turn.stage ? (STEPS.find((step) => !step.doneAfter.includes(turn.stage!))?.doing ?? FINISHING) : STEPS[0].doing}</strong>
            <span className="muted small">{elapsed}초</span>
          </div>
          <ol className="progress-steps">
            {STEPS.map((step) => (
              <li key={step.label} className={turn.stage && step.doneAfter.includes(turn.stage) ? 'progress-steps__done' : undefined}>
                {turn.stage && step.doneAfter.includes(turn.stage) && <Icon name="check" size={12} />} {step.label}
              </li>
            ))}
          </ol>
          {turn.plan && <p className="small">답을 쓰는 동안, 확인한 사실로 정리한 할 일을 아래에 먼저 보여 드려요.</p>}
          {elapsed >= SLOW_SECONDS && <p className="small">평소보다 조금 더 걸리고 있어요. 그대로 기다려 주세요.</p>}
          <div className="skeleton" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
        </div>
      )}

      {turn.error && (
        <div className="notice notice--error">
          {turn.error}
          {canRetryError && (
            <button type="button" className="button notice__retry" disabled={blocked} onClick={onRetry}>
              <Icon name="refresh" size={14} /> 다시 보내기
            </button>
          )}
        </div>
      )}

      {turn.summary && !turn.error && <SummaryCard summary={turn.summary} elapsed={elapsed} onSave={onSave} />}

      {turn.article && <ArticleView lookup={turn.article} onAsk={onAsk} onOpenPrecedent={onOpenPrecedent} blocked={blocked} />}

      {turn.precedentRef && (
        <PrecedentView target={turn.precedentRef} onOpen={onOpenPrecedent} onLookup={onAsk} onSave={onSavePrecedent} blocked={blocked} />
      )}

      {turn.questions && <AskCard questions={turn.questions} active={isLast} blocked={blocked} onReply={onReply} onSkip={onSkip} />}

      {draftsFirst && <DocumentCard documents={turn.documents} onSave={onSaveDocument} requested />}
      <WantsOffer turn={turn} onCheckContract={onCheckContract} onOpenScreen={onOpenScreen} />

      {answered && (
        <>
          <CaseFacts facts={turn.caseFacts} />
          <StatusLine result={result} />
          {/* Below the trust threshold the answer still comes, flagged first (d381fd8). */}
          <LowConfidence result={result} />
          {sections ? (
            <AnswerOverview
              sections={sections}
              citations={result.citations}
              selected={selected}
              onOpen={onOpenSource}
              plan={turn.plan}
            />
          ) : (
            <>
              {!panelOpen && <SourcesLink citations={result.citations} onOpen={onOpenPanel} />}
              <AnswerText text={result.answer ?? ''} citations={result.citations} selected={selected} onOpen={onOpenSource} />
            </>
          )}
          <ArticleWarning check={result.article_check} citations={result.citations} unverified={result.number_check?.unverified} />
          {/* Where the service stops and whom to ask, right under the conclusion. */}
          <ScopeNotice scope={turn.scope} />
        </>
      )}

      {/* The plan and drafts come with the "plan" event, before the answer. They are drawn
          here, in one place whatever the turn became, so a draft being edited or an amount
          just calculated is not thrown away when the answer arrives, and they stay on
          screen when the answer fails or is stopped. */}
      {!answered && <CaseFacts facts={turn.caseFacts} />}
      <PlanCard
        plan={turn.plan}
        contradicted={answered ? result.rule_check?.contradicted : undefined}
        gather={gatherList(turn.documents)}
        checked={turn.checked}
        onToggle={onToggleCheck}
      />
      <CaseTimeline facts={turn.caseFacts} plan={turn.plan} />
      {answered && sections && (
        <>
          <AnswerDetails sections={sections} citations={result.citations} selected={selected} onOpen={onOpenSource} shown={shown} />
          {!panelOpen && <SourcesLink citations={result.citations} onOpen={onOpenPanel} />}
        </>
      )}
      {/* What the answer was checked against and what to check yourself, before the
          similar cases and drafts rather than at the very end. */}
      {answered && (
        <TrustBand
          trust={result.trust}
          citations={result.citations}
          unknown={plainLines(sections?.find((section) => section.key === 'unknown')?.body ?? '')}
          hasFacts={!!turn.caseFacts?.length}
          planned={!!turn.plan?.steps.length}
        />
      )}
      {answered && <SimilarCases cases={result.similar_cases} onOpen={onOpenPrecedent} />}
      {!draftsFirst && <DocumentCard documents={turn.documents} onSave={onSaveDocument} />}

      {answered && (
        <>
          <AnswerActions
            result={result}
            rating={turn.rating}
            durationMs={turn.durationMs}
            // Only the last answer: a retry resends that turn's case as it was then, and an
            // older one would roll back every fact gathered after it.
            onRetry={blocked || !isLast ? undefined : onRetry}
            onRate={onRate}
            onSummarize={onSummarize}
            onSave={onSave}
          />
          {result.document && (
            <div className="document-note">
              <p>올려 주신 문서(글자 {result.document.chars.toLocaleString('ko-KR')}자)는 사실관계 자료로만 읽었어요. 법적 근거는 위에 보인 근거에서만 가져왔어요.</p>
              {result.document.lease && onCheckContract && (
                <button type="button" className="button" onClick={onCheckContract}>
                  <Icon name="file" size={14} /> 이 계약서 조항 점검하기
                </button>
              )}
            </div>
          )}
          <ConsultMemo turn={turn} caseState={caseState} gather={gatherList(turn.documents)} onSave={onSaveMemo} />
          {/* Suggested next questions belong to the newest answer only; on older ones they read as stale buttons. */}
          {isLast && (turn.guide?.follow_ups.length ?? 0) > 0 && (
            <div className="follow-ups">
              <h4 className="section-label">이어서 물어보기</h4>
              <div className="chips">
                {turn.guide!.follow_ups.map((question) => (
                  <button key={question} type="button" className="chip" disabled={blocked} onClick={() => onAsk(question)}>
                    {question} <Icon name="arrow-right" size={14} />
                  </button>
                ))}
              </div>
            </div>
          )}
          {isLast && result.suggested_questions.length > 0 && (
            <details className="follow-ups follow-ups--articles" open={!turn.guide?.follow_ups.length}>
              <summary className="section-label">관련 조문 더 보기</summary>
              <div className="chips">
                {result.suggested_questions.map((question) => (
                  <button key={question} type="button" className="chip" disabled={blocked} onClick={() => onAsk(question)}>
                    {question} <Icon name="arrow-right" size={14} />
                  </button>
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </section>
  )
}

/** The papers the drafts ask to attach, each once. */
function gatherList(documents?: CaseDocument[]): string[] {
  return [...new Set((documents ?? []).flatMap((document) => document.attachments))]
}

/** What the message asked to be made, when this answer has no draft for it: the screen
 * that makes it, offered beside the answer rather than opened in its place. */
function WantsOffer({ turn, onCheckContract, onOpenScreen }: Pick<Props, 'turn' | 'onCheckContract' | 'onOpenScreen'>) {
  if (turn.wants === 'contract_check') {
    return (
      <div className="document-note wants-offer">
        <p>{onCheckContract ? '올리신 계약서의 조항을 하나씩 점검할 수 있어요.' : '계약서 글을 붙여 넣으면 조항을 하나씩 점검해 드려요. 사진이나 PDF는 질문 입력창의 클립 버튼으로 올려 주세요.'}</p>
        <button type="button" className="button button--primary" onClick={onCheckContract ?? (() => onOpenScreen('contract'))}>
          <Icon name="file" size={14} /> {onCheckContract ? '이 계약서 조항 점검하기' : '계약서 점검 열기'}
        </button>
      </div>
    )
  }
  if (turn.wants === 'document' && !turn.documents?.length) {
    return (
      <div className="document-note wants-offer">
        <p>이 질문에 맞춰 채운 초안은 없어요. 문서 만들기에서 서식을 골라 빈칸을 채워 쓸 수 있어요.</p>
        <button type="button" className="button button--primary" onClick={() => onOpenScreen('documents')}>
          <Icon name="book" size={14} /> 문서 만들기 열기
        </button>
      </div>
    )
  }
  return null
}
