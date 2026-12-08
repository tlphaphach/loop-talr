import React from "react";

interface State {
  hasError: boolean;
  message: string;
  diagnosticId: string;
  copied: boolean;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = {
      hasError: false,
      message: "",
      diagnosticId: Math.random().toString(16).slice(2, 10),
      copied: false,
    };
  }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return {
      hasError: true,
      message: error.message || "Unexpected UI error",
      diagnosticId: Math.random().toString(16).slice(2, 10),
    };
  }

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <div className="min-h-screen bg-canvas text-ink flex items-center justify-center p-6">
        <div className="max-w-lg w-full bg-card border border-warm-border rounded-2xl p-8 shadow-soft space-y-5">
          <div className="flex items-center gap-3">
            <img src="/logo.png" alt="LoopTalr" className="w-12 h-12 rounded-xl object-contain" />
            <div>
              <h1 className="text-2xl font-bold text-ink">Something went wrong</h1>
              <p className="text-sm text-ink-muted">Đã xảy ra lỗi giao diện ngoài ý muốn</p>
            </div>
          </div>

          <p className="text-base text-ink bg-card-warm border border-warm-border rounded-xl p-4 break-words">
            {this.state.message}
          </p>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="min-h-[48px] px-5 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-semibold transition-colors"
            >
              Reload App
            </button>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard?.writeText(this.state.diagnosticId);
                this.setState({ copied: true });
              }}
              className="min-h-[48px] px-5 rounded-xl bg-card-warm border border-warm-border text-ink font-semibold hover:bg-sunny-soft/40 transition-colors"
            >
              {this.state.copied ? "Copied!" : `Copy Diagnostic ID (${this.state.diagnosticId})`}
            </button>
          </div>
        </div>
      </div>
    );
  }
}
