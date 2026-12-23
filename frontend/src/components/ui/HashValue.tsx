import React, { useState } from "react";
import { Check, Copy } from "lucide-react";

export interface HashValueProps {
  hash: string;
  length?: number;
  label?: string;
  className?: string;
}

export const HashValue: React.FC<HashValueProps> = ({
  hash,
  length = 12,
  label = "SHA-256 hash",
  className = "",
}) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!hash) return;
    try {
      await navigator.clipboard.writeText(hash);
      setCopied(true);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = hash;
      ta.setAttribute("readonly", "");
      ta.style.position = "absolute";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        setCopied(true);
      } catch {
        setCopied(false);
      }
      ta.remove();
    }
    window.setTimeout(() => setCopied(false), 1800);
  };

  if (!hash) {
    return <span className="text-cw-13 text-ink-secondary">—</span>;
  }

  const shortened = hash.length > length ? `${hash.slice(0, length)}…` : hash;

  return (
    <span className={`inline-flex items-center gap-1.5 max-w-full ${className}`}>
      <span
        tabIndex={0}
        title={hash}
        aria-label={`${label}: ${hash}`}
        className="font-mono text-cw-13 text-ink truncate rounded px-0.5"
      >
        {shortened}
      </span>
      <button
        type="button"
        onClick={handleCopy}
        aria-label={copied ? `Copied ${label}` : `Copy ${label}`}
        title={copied ? "Copied" : `Copy full ${label}`}
        className="inline-flex items-center justify-center h-6 w-6 rounded-control text-ink-secondary hover:text-ink hover:bg-surface-alt shrink-0 transition-colors duration-150"
      >
        {copied ? (
          <Check className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
        ) : (
          <Copy className="w-3.5 h-3.5" aria-hidden="true" />
        )}
      </button>
    </span>
  );
};
