import { useState } from 'react'
import { Icon } from '../icons'
import { consultMemo } from '../memo'
import type { CaseState, Turn } from '../types'

interface Props {
  turn: Turn
  caseState?: CaseState | null
  gather: string[]
  /** Keep the memo in "보관함"; false when the browser would not keep it. */
  onSave: (title: string, body: string) => boolean
}

/** "상담 준비 메모": a page to print or keep and take to free legal counsel. Made in
 * this browser from what is on screen (memo.ts); the person can add to it before printing. */
export function ConsultMemo({ turn, caseState, gather, onSave }: Props) {
  const [text, setText] = useState<string | null>(null)
  const [notice, setNotice] = useState('')

  if (text === null) {
    return (
      <button type="button" className="button consult-memo__open" onClick={() => setText(consultMemo(turn, caseState, gather))}>
        <Icon name="file" size={16} /> 상담 준비 메모 만들기
      </button>
    )
  }

  const print = () => {
    document.body.classList.add('printing-memo')
    const done = () => {
      document.body.classList.remove('printing-memo')
      window.removeEventListener('afterprint', done)
    }
    window.addEventListener('afterprint', done)
    window.print()
  }

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setNotice('복사했어요.')
    } catch {
      setNotice('복사하지 못했어요.')
    }
  }

  return (
    <section className="consult-memo" aria-label="상담 준비 메모">
      <h4 className="section-label">상담 준비 메모</h4>
      <p className="muted small">
        대한법률구조공단(132)이나 시·군·구청 무료 법률상담에 가져가세요. 화면에 나온 내용과 내가 알려 준 사실만 담았고, 서버로 보내지 않아요. 고치거나 메모를 더해도 돼요.
      </p>
      <textarea className="doc-card__text" aria-label="상담 준비 메모 내용" rows={18} value={text} onChange={(event) => setText(event.target.value)} />
      <pre className="consult-memo__sheet" aria-hidden="true">
        {text}
      </pre>
      <div className="answer-actions">
        <button type="button" className="button" onClick={print}>
          인쇄하기
        </button>
        <button type="button" className="button button--ghost" onClick={copy}>
          <Icon name="copy" size={14} /> 복사
        </button>
        <button
          type="button"
          className="button button--ghost"
          onClick={() => setNotice(onSave(`상담 메모: ${(caseState?.question || turn.question).slice(0, 60)}`, text) ? '보관함에 저장했어요.' : '이 브라우저에 저장하지 못했어요.')}
        >
          <Icon name="bookmark" size={14} /> 보관함에 저장
        </button>
        <button type="button" className="link-button" onClick={() => setText(null)}>
          닫기
        </button>
        <span className="answer-actions__notice" role="status">
          {notice}
        </span>
      </div>
    </section>
  )
}
