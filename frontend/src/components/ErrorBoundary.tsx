import React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

interface Props {
  resetKey?: string;
  children: React.ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
  isChunkError: boolean;
}

export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { hasError: false, message: "", isChunkError: false };

  static getDerivedStateFromError(error: Error): State {
    const msg = error?.message || "Unexpected interface error.";
    const isChunkError =
      /failed to fetch dynamically imported module|loading chunk|chunkloaderror|importing a module script failed/i.test(
        msg
      );
    return { hasError: true, message: msg, isChunkError };
  }

  componentDidUpdate(prevProps: Props): void {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false, message: "", isChunkError: false });
    }
  }

  render(): React.ReactNode {
    if (!this.state.hasError) return this.props.children;
    return (
      <div className="bg-[#101929] rounded-2xl border border-amber-500/40 p-8 max-w-2xl mx-auto mt-6 space-y-4 shadow-xl text-center">
        <div className="w-12 h-12 rounded-2xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center mx-auto">
          <AlertTriangle className="w-6 h-6 text-amber-300" />
        </div>
        <h2 className="text-lg font-bold text-slate-100">
          {this.state.isChunkError
            ? "Updated Workspace Module Detected"
            : "This Workspace Could Not Render"}
        </h2>
        <p className="text-xs text-slate-300 max-w-lg mx-auto">
          {this.state.isChunkError
            ? "A newer CASEWEAVE frontend build is active on the server, so this browser tab referenced an outdated module chunk. Reload to load the current workspace cleanly without losing any saved case data."
            : this.state.message}
        </p>
        <div className="flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Reload Application
          </button>
          {!this.state.isChunkError && (
            <button
              type="button"
              onClick={() => this.setState({ hasError: false, message: "", isChunkError: false })}
              className="px-4 py-2 rounded-xl text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1c2b44] text-slate-200"
            >
              Try Again
            </button>
          )}
        </div>
      </div>
    );
  }
}
