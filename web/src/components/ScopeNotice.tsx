import { Icon } from '../icons'
import type { CaseScope } from '../types'
import { HelpList } from './PlanCard'

/** Where the service stops, for a question outside the cases it sees through (scope.py):
 * shown with the answer. For a local question it
 * says whose ordinances were searched, or asks for the place. */
export function ScopeNotice({ scope }: { scope?: CaseScope | null }) {
  if (!scope) return null
  return (
    <section className={`scope-notice${scope.area === 'criminal' ? ' scope-notice--strong' : ''}`} aria-label="이 서비스가 돕는 범위">
      <p className="scope-notice__text">
        <Icon name="help" size={16} />
        <span>{scope.text}</span>
      </p>
      <HelpList agencies={scope.agencies} title="문의할 곳" />
    </section>
  )
}
