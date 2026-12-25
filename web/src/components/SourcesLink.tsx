import { Icon } from '../icons'
import { answerSources } from '../format'
import type { Citation } from '../types'

/** "근거 2건 보기": the way to the sources panel while it is closed. The sources
 * themselves are listed only there, so the answer reads as a reply. */
export function SourcesLink({ citations, onOpen }: { citations: Citation[]; onOpen: () => void }) {
  if (citations.length === 0) return null
  return (
    <button type="button" className="link-button sources-link" onClick={onOpen}>
      <Icon name="book" size={14} /> 근거 {answerSources(citations).length}건 보기 <Icon name="chevron-right" size={14} />
    </button>
  )
}
