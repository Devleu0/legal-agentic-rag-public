import { Icon } from '../icons'
import type { CrisisNotice as Notice } from '../types'
import { HelpList } from './PlanCard'

/** Emergency contacts for a message that shows danger to life or body (crisis.py):
 * shown first, above any question card or answer, whatever happens to the answer. */
export function CrisisNotice({ notices }: { notices?: Notice[] }) {
  if (!notices || notices.length === 0) return null
  // One list even when two kinds of danger name the same number.
  const contacts = [...new Map(notices.flatMap((notice) => notice.contacts).map((contact) => [contact.id, contact])).values()]
  return (
    <section className="crisis-notice" role="alert" aria-label="긴급 연락처">
      <p className="crisis-notice__text">
        <Icon name="alert" size={16} />
        <span>
          {notices.map((notice) => notice.label).join(', ')}에 대한 이야기가 있어요. 위험하다면 법률 답변보다 먼저 아래로
          연락하세요. 모두 24시간 받아요.
        </span>
      </p>
      <HelpList agencies={contacts} title="지금 연락할 곳" />
    </section>
  )
}
