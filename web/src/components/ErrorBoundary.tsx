import { Component, type ErrorInfo, type ReactNode } from 'react'

/** Shows a message in place of what failed to draw. Answers are kept in the browser as
 * the server sent them at the time, so one saved before a field existed can fail on
 * screen; without this the whole page went blank. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Screen failed to draw', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="thread">
        <div className="notice notice--error" role="alert">
          <p>이 화면을 보여 주지 못했어요. 저장된 기록은 지우지 않았어요.</p>
          <p>
            <button type="button" className="button" onClick={() => window.location.reload()}>
              다시 불러오기
            </button>
          </p>
        </div>
      </div>
    )
  }
}
