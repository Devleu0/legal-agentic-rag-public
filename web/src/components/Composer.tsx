import { forwardRef, useLayoutEffect, useRef } from 'react'
import { Icon } from '../icons'
import type { DocumentController } from '../useDocument'
import { AttachButton, AttachPanel, PRIVACY_NOTE } from './DocumentAttach'

interface Props {
  value: string
  onChange: (value: string) => void
  onSend: () => void
  onStop: () => void
  busy: boolean
  disabled: boolean
  placeholder: string
  /** "home" is the large card on the first screen; "dock" sits under the conversation. */
  variant: 'home' | 'dock'
  /** The documents attached to this question (D-68). */
  document?: DocumentController
}

const MAX_HEIGHT = 200
// CaseRequest.message on the API: a longer question is refused, so it cannot be typed.
const MAX_LENGTH = 4000
// The count shows once the limit is close enough to matter.
const COUNT_FROM = 3600

/** The question box: Enter sends, Shift+Enter breaks the line, the round button stops a pending answer. */
export const Composer = forwardRef<HTMLTextAreaElement, Props>(function Composer(
  { value, onChange, onSend, onStop, busy, disabled, placeholder, variant, document },
  ref,
) {
  const own = useRef<HTMLTextAreaElement | null>(null)

  // Grow with the text up to MAX_HEIGHT, then scroll.
  useLayoutEffect(() => {
    const box = own.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, MAX_HEIGHT)}px`
  }, [value])

  // A document still being read is not sent half-read.
  const canSend = !busy && !disabled && !document?.reading && value.trim().length >= 2

  return (
    <form
      className={`composer composer--${variant}`}
      onSubmit={(event) => {
        event.preventDefault()
        if (canSend) onSend()
      }}
    >
      {document && <AttachPanel document={document} />}
      <textarea
        ref={(element) => {
          own.current = element
          if (typeof ref === 'function') ref(element)
          else if (ref) ref.current = element
        }}
        value={value}
        rows={variant === 'home' ? 3 : 1}
        placeholder={busy ? '답변을 만드는 중이에요 · 멈추려면 오른쪽 버튼' : placeholder}
        aria-label="질문 (/ 키로 바로 입력)"
        disabled={busy}
        maxLength={MAX_LENGTH}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          // Phone keyboards have no Shift+Enter, so there Enter starts a new line and the button sends.
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && !touchKeyboard()) {
            event.preventDefault()
            if (canSend) onSend()
          } else if (event.key === 'Escape') {
            event.currentTarget.blur()
          }
        }}
      />
      <div className="composer__bar">
        {document && <AttachButton document={document} disabled={busy || disabled} />}
        {document && variant === 'home' && document.files.length === 0 && <span className="composer__hint composer__privacy">{PRIVACY_NOTE}</span>}
        {value.length >= COUNT_FROM && (
          <span className={`composer__count${value.length >= MAX_LENGTH ? ' composer__count--full' : ''}`} role="status">
            {value.length >= MAX_LENGTH
              ? `${MAX_LENGTH.toLocaleString('ko-KR')}자까지 보낼 수 있어요. 더 길면 나눠서 보내 주세요.`
              : `${value.length.toLocaleString('ko-KR')} / ${MAX_LENGTH.toLocaleString('ko-KR')}자`}
          </span>
        )}
        {variant === 'home' && <span className="composer__hint">Enter 보내기 · Shift+Enter 줄바꿈</span>}
        {busy ? (
          <button type="button" className="send-button send-button--stop" onClick={onStop} aria-label="답변 멈추기" title="답변 멈추기">
            <Icon name="stop" size={16} />
          </button>
        ) : (
          <button type="submit" className="send-button" disabled={!canSend} aria-label="질문 보내기" title="질문 보내기">
            <Icon name="arrow-up" size={18} />
          </button>
        )}
      </div>
    </form>
  )
})

/** A touch screen without a mouse, where the on-screen keyboard's Enter is the only way to start a new line. */
function touchKeyboard(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches && !window.matchMedia('(any-pointer: fine)').matches
}
