import { describe, expect, it } from 'vitest'
import { withTimeout } from './api'

describe('withTimeout', () => {
  it('gives up after the timeout when nothing else stops the request', async () => {
    const signal = withTimeout(undefined, 5)
    await new Promise((resolve) => setTimeout(resolve, 30))
    expect(signal.aborted).toBe(true)
    expect((signal.reason as DOMException).name).toBe('TimeoutError')
  })

  it('still stops when the person presses stop', () => {
    const controller = new AbortController()
    const signal = withTimeout(controller.signal, 60_000)
    controller.abort()
    expect(signal.aborted).toBe(true)
    expect((signal.reason as DOMException).name).toBe('AbortError')
  })
})
