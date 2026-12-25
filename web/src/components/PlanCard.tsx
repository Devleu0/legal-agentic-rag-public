import { useState } from 'react'
import { calculateAmount } from '../api'
import { Icon } from '../icons'
import { calendarDay, calendarFile, parseWon } from '../plan'
import type { Agency, CaseAmount, CasePlan, PlanStep, Pushback } from '../types'

/** "내 경우에는" and "할 일": what the rules made of the confirmed facts, and the steps
 * with their deadlines and legal basis. Written by code (plan.py), not the answer model,
 * so it shows even when the answer fails or is stopped. */
interface Props {
  plan?: CasePlan | null
  contradicted?: string[]
  /** Papers worth keeping ready: the attachments the drafts list (documents.py). */
  gather?: string[]
  /** What the person ticked: "step:<text>" and "item:<paper>", kept with the conversation. */
  checked?: string[]
  /** Unset where nothing can be kept (a saved copy). */
  onToggle?: (key: string) => void
}

export function PlanCard({ plan, contradicted, gather = [], checked = [], onToggle }: Props) {
  if (!plan || (plan.diagnosis.length === 0 && plan.steps.length === 0)) return null
  const ticked = new Set(checked)
  const done = plan.steps.filter((step) => ticked.has(`step:${step.text}`)).length
  // The step whose deadline comes soonest, when it is not the first step.
  const soonest = plan.steps
    .map((step, index) => ({ step, index, day: calendarDay(step.deadline) }))
    .filter((item) => item.day)
    .sort((a, b) => a.day.localeCompare(b.day))[0]
  // The first step, marked where the list has more than one.
  const first = plan.steps.length > 1 ? <span className="plan-card__first">가장 먼저</span> : null
  const gathered = gather.filter((item) => ticked.has(`item:${item}`)).length
  return (
    <section className="plan-card" aria-label="할 일">
      {contradicted && contradicted.length > 0 && (
        <p className="article-warning" role="note">
          <Icon name="alert" size={16} />
          <span>위 답변 일부가 아래 판단과 다르게 쓰였어요. 아래 내용을 기준으로 보세요.</span>
        </p>
      )}
      {plan.diagnosis.length > 0 && (
        <>
          <h4 className="section-label">내 경우에는</h4>
          <ul className="plan-card__diagnosis">
            {plan.diagnosis.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </>
      )}
      {plan.steps.length > 0 && (
        <>
          <h4 className="section-label">
            <Icon name="check" size={14} /> 할 일
            {onToggle && (
              <span className="plan-card__progress" aria-live="polite">
                {plan.steps.length}개 중 {done}개 했어요
              </span>
            )}
          </h4>
          {soonest && soonest.index !== 0 && (
            <p className="plan-card__soonest">
              <span className="plan-card__soonest-label">기한이 가장 가까운 일 ({soonest.index + 1}번)</span> {soonest.step.text.split('.')[0]}.{' '}
              <strong className="plan-card__deadline">{soonest.step.deadline}</strong>
            </p>
          )}
          <ol className="plan-card__steps">
            {plan.steps.map((step, index) => (
              <li key={step.text} className={ticked.has(`step:${step.text}`) ? 'plan-card__done' : undefined}>
                {onToggle ? (
                  <label className="plan-card__check">
                    <input type="checkbox" checked={ticked.has(`step:${step.text}`)} onChange={() => onToggle(`step:${step.text}`)} />
                    <span>
                      {index === 0 && first}
                      {step.text}
                    </span>
                  </label>
                ) : (
                  <span>
                    {index === 0 && first}
                    {step.text}
                  </span>
                )}
                {(step.deadline || step.basis) && (
                  <span className="plan-card__meta">
                    {step.deadline && <strong className="plan-card__deadline">{step.deadline}</strong>}
                    {step.basis && <span>근거: {step.basis}</span>}
                    {calendarDay(step.deadline) && (
                      <a
                        className="plan-card__calendar"
                        href={calendarFile(step)}
                        download={`기한-${calendarDay(step.deadline)}.ics`}
                        title="휴대폰이나 컴퓨터 달력에 이 기한을 넣어요. 사흘 전과 당일에 알림이 와요."
                      >
                        <Icon name="calendar" size={14} /> 달력에 넣기
                      </a>
                    )}
                  </span>
                )}
                {step.amount ? <AmountView amount={step.amount} /> : step.calculator && <Calculator step={step} />}
              </li>
            ))}
          </ol>
        </>
      )}
      {/* Folded: a list of papers to tick, opened when the person starts gathering them. */}
      {gather.length > 0 && (
        <details className="plan-card__gather-box">
          <summary className="section-label">
            <Icon name="chevron-down" size={14} /> 챙겨 둘 자료 {gather.length}가지
            {onToggle && gathered > 0 && <span className="plan-card__progress">{gathered}가지 챙겼어요</span>}
          </summary>
          <p className="muted small">아래 서류 초안에 붙이거나 상담 때 보여 줄 자료예요. 있는 것부터 모아 두세요.</p>
          <ul className="plan-card__gather">
            {gather.map((item) => (
              <li key={item}>
                {onToggle ? (
                  <label className="plan-card__check">
                    <input type="checkbox" checked={ticked.has(`item:${item}`)} onChange={() => onToggle(`item:${item}`)} />
                    <span>{item}</span>
                  </label>
                ) : (
                  item
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
      {plan.pushbacks && plan.pushbacks.length > 0 && <PushbackList pushbacks={plan.pushbacks} />}
      {plan.agencies && plan.agencies.length > 0 && <HelpList agencies={plan.agencies} />}
      <p className="muted small">법 조문 요건에 확인한 사실을 대입해 정리한 일반 안내예요. 중요한 결정 전에는 상담 기관에 확인해 주세요.</p>
    </section>
  )
}

/** "상대가 이렇게 말하면": what the landlord or the boss often says, each opening to a
 * short answer with its basis (pushback.py). Closed at first, so the steps stay on top. */
function PushbackList({ pushbacks }: { pushbacks: Pushback[] }) {
  return (
    <>
      <h4 className="section-label">
        <Icon name="shield" size={14} /> 상대가 이렇게 말하면
      </h4>
      <ul className="plan-card__pushbacks">
        {pushbacks.map((card) => (
          <li key={card.says}>
            <details>
              <summary>“{card.says}”</summary>
              <p>{card.reply}</p>
              {card.basis && <p className="muted small">근거: {card.basis}</p>}
            </details>
          </li>
        ))}
      </ul>
    </>
  )
}

/** "도움받을 곳": the free public bodies the steps name, with phone and site. */
export function HelpList({ agencies, title = '도움받을 곳 (모두 무료)' }: { agencies: Agency[]; title?: string }) {
  return (
    <>
      <h4 className="section-label">{title}</h4>
      <ul className="plan-card__help">
        {agencies.map((agency) => (
          <li key={agency.id}>
            <strong>{agency.name}</strong>
            <span>{agency.does}</span>
            {agency.how && <span className="muted small">{agency.how}</span>}
            <span className="plan-card__contact">
              {agency.phone && <a href={`tel:${agency.phone}`}>전화 {agency.phone}</a>}
              {agency.url && (
                <a href={agency.url} target="_blank" rel="noreferrer">
                  누리집 <Icon name="external" size={12} />
                </a>
              )}
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

/** The box for a step whose amount was not known when the answer was written: a wage
 * (notice pay, severance), a claim amount (court fee) or a principal and dates (interest). */
function Calculator({ step }: { step: PlanStep }) {
  const kind = step.calculator?.kind
  const [text, setText] = useState({ wage: '', claim: '', rate: '' })
  const [days, setDays] = useState({ start: '', end: '', service: '' })
  const [procedure, setProcedure] = useState<'payment_order' | 'complaint'>('payment_order')
  const [eFiling, setEFiling] = useState(false)
  const [commercial, setCommercial] = useState(false)
  const [amount, setAmount] = useState<CaseAmount | null>(null)
  const [error, setError] = useState('')
  const won = parseWon(kind === 'court_fee' || kind === 'late_interest' ? text.claim : text.wage)
  const rate = text.rate.trim() ? Number(text.rate.replace('%', '')) : undefined
  const ready = kind === 'late_interest' ? Boolean(won && days.start && days.end) : Boolean(won)
  const set = (key: 'wage' | 'claim' | 'rate', value: string) => setText((current) => ({ ...current, [key]: value }))

  const run = async () => {
    if (!won || !step.calculator || !ready) return
    setError('')
    try {
      const input =
        kind === 'court_fee'
          ? { claim_amount: won, procedure, e_filing: eFiling }
          : kind === 'late_interest'
            ? {
                principal: won,
                start_date: days.start,
                end_date: days.end,
                commercial,
                agreed_rate: rate && rate > 0 ? rate : undefined,
                service_date: days.service || undefined,
              }
            : { monthly_wage: won }
      const response = await calculateAmount({ ...step.calculator, ...input })
      setAmount(response.amount)
      if (!response.amount) setError('이 경우에는 계산할 금액이 없어요. 입력한 날짜와 금액을 확인해 주세요.')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure))
    }
  }

  if (amount) return <AmountView amount={amount} />
  // The field's name stays visible above it, not only as a placeholder that typing hides.
  const money = (label: string, placeholder: string, key: 'wage' | 'claim') => (
    <label className="plan-card__field">
      <span className="muted small">{label}</span>
      <span className="ask-card__money">
        <input
          className="ask-card__input"
          placeholder={placeholder}
          value={text[key]}
          onChange={(event) => set(key, event.target.value)}
          onKeyDown={(event) => event.key === 'Enter' && run()}
        />
        <span>원</span>
      </span>
    </label>
  )
  const day = (label: string, key: 'start' | 'end' | 'service') => (
    <label className="plan-card__field">
      <span className="muted small">{label}</span>
      <input className="ask-card__input" type="date" value={days[key]} onChange={(event) => setDays((current) => ({ ...current, [key]: event.target.value }))} />
    </label>
  )
  return (
    <span className="plan-card__calc">
      {kind === 'court_fee' ? (
        <>
          {money('청구금액(원금)', '예: 500만', 'claim')}
          <select className="ask-card__input" aria-label="낼 서류" value={procedure} onChange={(event) => setProcedure(event.target.value as 'payment_order' | 'complaint')}>
            <option value="payment_order">지급명령 신청서</option>
            <option value="complaint">소장(소액사건 포함)</option>
          </select>
          <label className="plan-card__check">
            <input type="checkbox" checked={eFiling} onChange={(event) => setEFiling(event.target.checked)} />
            <span>전자소송으로 내요</span>
          </label>
        </>
      ) : kind === 'late_interest' ? (
        <>
          {money('받을 원금', '예: 500만', 'claim')}
          {day('이자 시작일(갚기로 한 날의 다음 날)', 'start')}
          {day('계산할 마지막 날(갚은 날 또는 오늘)', 'end')}
          {day('소장을 상대가 받은 날(모르면 비움)', 'service')}
          <label className="plan-card__check">
            <input type="checkbox" checked={commercial} onChange={(event) => setCommercial(event.target.checked)} />
            <span>장사·영업으로 생긴 빚이에요</span>
          </label>
          <label className="ask-card__money">
            <input
              className="ask-card__input"
              inputMode="decimal"
              placeholder="약정이율이 있으면 예: 15"
              aria-label="약정이율(연 %)"
              value={text.rate}
              onChange={(event) => set('rate', event.target.value)}
            />
            <span>%</span>
          </label>
        </>
      ) : (
        money('월급(세전)', '예: 250만', 'wage')
      )}
      <button type="button" className="button" disabled={!ready} onClick={run}>
        금액 계산
      </button>
      {error && (
        <span className="small plan-card__error" role="alert">
          {error}
        </span>
      )}
    </span>
  )
}

function AmountView({ amount }: { amount: CaseAmount }) {
  return (
    <details className="plan-card__amount">
      <summary>
        {amount.label} 약 <strong>{amount.amount.toLocaleString('ko-KR')}원</strong>
        <span className="muted small"> · 계산 보기</span>
      </summary>
      <ul>
        {amount.formula.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <ul className="muted small">
        {amount.assumptions.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </details>
  )
}
