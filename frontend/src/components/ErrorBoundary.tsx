import { Component, type ErrorInfo, type ReactNode } from 'react'

interface Props {
  children: ReactNode
}

interface State {
  galat: Error | null
}

/** Penangkap galat global agar satu komponen bermasalah tidak membuat seluruh layar kosong. */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { galat: null }

  static getDerivedStateFromError(galat: Error): State {
    return { galat }
  }

  componentDidCatch(galat: Error, info: ErrorInfo) {
    console.error('[SIGAP ErrorBoundary]', galat.message, info.componentStack)
  }

  render() {
    if (this.state.galat) {
      return (
        <div className="min-h-[60vh] grid place-items-center p-6">
          <div className="kartu max-w-md w-full text-center space-y-3">
            <h2 className="text-base font-bold">Terjadi kendala saat menampilkan halaman</h2>
            <p className="text-xs teks-redup">
              {this.state.galat.message || 'Kesalahan antarmuka tak terduga.'}
            </p>
            <div className="flex justify-center gap-2 pt-1">
              <button
                type="button"
                className="btn btn-pri btn-sm"
                onClick={() => {
                  this.setState({ galat: null })
                  window.location.reload()
                }}
              >
                Muat ulang halaman
              </button>
            </div>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
