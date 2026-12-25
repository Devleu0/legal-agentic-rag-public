import { useState, type ReactNode } from 'react'
import { Icon } from '../icons'
import { manCount } from '../format'
import { scopeLabels, useMeta } from '../meta'

// The seven cases the agent sees through (case.ISSUES), each said the way a person
// starts. Each sentence is recognized as its case by keywords alone
// (tests/test_case_routing.py::test_home_situations), so a click asks the facts first.
const SITUATIONS = [
  { label: '보증금을 못 돌려받고 있어요', message: '전세 계약이 끝났는데 집주인이 보증금을 안 돌려줘요' },
  { label: '집주인이 나가라고 해요', message: '집주인이 계약이 끝나면 나가라고 해요. 계약을 갱신할 수 있나요?' },
  { label: '갑자기 해고됐어요', message: '회사에서 갑자기 해고됐어요' },
  { label: '월급이 밀렸어요', message: '회사가 월급을 안 줘요' },
  { label: '퇴직금을 못 받았어요', message: '회사를 그만뒀는데 퇴직금을 안 줘요' },
  { label: '빌려준 돈을 못 받았어요', message: '빌려준 돈을 돌려받지 못하고 있어요' },
  { label: '과태료 고지서를 받았어요', message: '과태료 고지서를 받았는데 억울해요' },
]

// Other questions the search answers with the right source (evaluation set).
const EXAMPLES = ['상속인의 순위는 어떻게 정해지나요?', '불법행위로 인한 손해배상은 언제까지 청구해야 하나요?']

interface Props {
  composer: ReactNode
  onAsk: (question: string) => void
  /** Nothing can be sent now (offline): the cards are disabled. */
  blocked: boolean
  /** The place set for local questions ("광주광역시 북구"), '' when none. */
  home: string
  onHomeChange: (home: string) => void
}

/** First screen: write what happened (the box first), set where one lives, or start from
 * one of the seven situations. */
export function Home({ composer, onAsk, blocked, home, onHomeChange }: Props) {
  const meta = useMeta()
  return (
    <div className="home">
      <h1 className="home__title">
        법을 몰라도 괜찮아요.
        <span className="home__title-accent">지금 할 일부터 알려 드릴게요.</span>
      </h1>
      <p className="home__lead">
        겪고 있는 일을 평소 말로 적어 주세요. 몇 가지만 여쭙고, 내 경우의 결론과 기한, 도움받을 곳을 함께 알려 드려요.
      </p>
      {composer}
      <p className="home__note">
        {meta?.documents ? `${scopeLabels(meta)} ${manCount(meta.documents)} 건에서 근거를 찾아 답해요.` : '법령과 판례에서 근거를 찾아 답해요.'}
      </p>

      <HomePlace key={home} home={home} onChange={onHomeChange} />

      <h2 className="home__examples-title">이런 일이라면 눌러서 바로 시작하세요</h2>
      <div className="home__situations" role="list">
        {SITUATIONS.map((situation) => (
          <button
            key={situation.label}
            type="button"
            role="listitem"
            className="situation-card"
            disabled={blocked}
            onClick={() => onAsk(situation.message)}
          >
            {situation.label}
            <Icon name="arrow-right" size={16} />
          </button>
        ))}
      </div>

      <h2 className="home__examples-title">다른 질문 예시</h2>
      <div className="chips">
        {EXAMPLES.map((question) => (
          <button key={question} type="button" className="chip" disabled={blocked} onClick={() => onAsk(question)}>
            {question}
          </button>
        ))}
      </div>
      <p className="disclaimer">답변은 참고용이며 법률 자문이 아니에요. 중요한 결정 전에는 원문과 전문가 확인이 필요해요.</p>
    </div>
  )
}

/** "사는 곳": one line on the first screen, the same setting as the sidebar's. */
function HomePlace({ home, onChange }: { home: string; onChange: (home: string) => void }) {
  const [editing, setEditing] = useState(!home)
  const [place, setPlace] = useState(home)
  const save = () => {
    onChange(place.trim())
    setEditing(!place.trim())
  }
  if (!editing) {
    return (
      <p className="home-place">
        <Icon name="pin" size={16} /> 사는 곳: <strong>{home}</strong>
        <button type="button" className="link-button" onClick={() => setEditing(true)}>
          바꾸기
        </button>
      </p>
    )
  }
  return (
    <form
      className="home-place home-place--edit"
      onSubmit={(event) => {
        event.preventDefault()
        save()
      }}
    >
      <label htmlFor="home-place">
        <Icon name="pin" size={16} /> 사는 곳을 알려 주시면 지원금·조례처럼 지역마다 다른 내용을 그 지역에서 찾아요.
      </label>
      <span className="home-place__row">
        <input id="home-place" value={place} onChange={(event) => setPlace(event.target.value)} placeholder="예: 광주광역시 북구" maxLength={40} />
        <button type="submit" className="button" disabled={!place.trim()}>
          정하기
        </button>
      </span>
    </form>
  )
}
