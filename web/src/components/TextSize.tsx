import { useEffect, useState } from 'react'

const KEY = 'legal-agent-text-size'
// Root font sizes: everything is set in rem, so the whole screen grows with it.
const SIZES = [
  { px: 16, label: '보통' },
  { px: 18, label: '크게' },
  { px: 20, label: '아주 크게' },
]

function load(): number {
  try {
    const index = Number(localStorage.getItem(KEY))
    return Number.isInteger(index) && index >= 0 && index < SIZES.length ? index : 0
  } catch {
    return 0
  }
}

/** "가가": the text size, in three steps, kept in this browser. Older readers asked
 * for larger text than the 12-14px of the notes and labels. */
export function TextSize() {
  const [index, setIndex] = useState(load)
  useEffect(() => {
    document.documentElement.style.fontSize = `${SIZES[index].px}px`
    try {
      localStorage.setItem(KEY, String(index))
    } catch {
      // Storage blocked: the size applies until the page is closed.
    }
  }, [index])
  const next = (index + 1) % SIZES.length
  return (
    <button
      type="button"
      className="text-size"
      onClick={() => setIndex(next)}
      aria-label={`글자 크기: ${SIZES[index].label}. 누르면 ${SIZES[next].label}`}
      title={`글자 크기: ${SIZES[index].label}`}
    >
      <span aria-hidden="true">가</span>
      <span aria-hidden="true" className="text-size__big">가</span>
      <span className="text-size__label">{SIZES[index].label}</span>
    </button>
  )
}
