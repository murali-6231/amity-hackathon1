import React from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { Button } from "./ui/Button";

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
      <div
        role="alert"
        className="bg-surface border border-contradiction-border rounded-panel p-6 max-w-2xl mt-8 space-y-4"
      >
        <div className="flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-contradiction shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1">
            <h2 className="text-cw-16 font-semibold text-ink">
              {this.state.isChunkError
                ? "Application files updated"
                : "This view could not load"}
            </h2>
            <p className="text-cw-14 text-ink-secondary leading-relaxed">
              {this.state.isChunkError
                ? "A newer CaseWeave build is running on the server. Reload the page to continue. Saved case data is unaffected."
                : this.state.message}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 pl-8">
          <Button variant="primary" size="sm" onClick={() => window.location.reload()}>
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Reload application
          </Button>
          {!this.state.isChunkError && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => this.setState({ hasError: false, message: "", isChunkError: false })}
            >
              Try again
            </Button>
          )}
        </div>
      </div>
    );
  }
}
