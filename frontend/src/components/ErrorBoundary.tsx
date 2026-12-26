import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Icon } from '../workspace/Icon'

type Props = { children: ReactNode }
type State = { hasError: boolean }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false }

  static getDerivedStateFromError(): State {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Unhandled UI error:', error, info)
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return (
      <main className="grid min-h-dvh place-items-center px-6 py-12">
        <section className="card w-full max-w-md p-8 text-center" role="alert">
          <div className="mx-auto mb-4 grid size-12 place-items-center rounded-full bg-red-50 text-red-700">
            <Icon name="alert" size={24} />
          </div>
          <h1 className="text-xl font-semibold">Something went wrong</h1>
          <p className="mt-2 text-muted">
            We hit an unexpected issue while rendering this page. Reload to try again.
          </p>
          <button
            type="button"
            className="button mt-6 w-full"
            onClick={() => location.reload()}
          >
            Reload page
          </button>
        </section>
      </main>
    )
  }
}
