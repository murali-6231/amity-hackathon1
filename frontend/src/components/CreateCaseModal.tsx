import React, { useState } from "react";
import { FolderPlus, X } from "lucide-react";
import { api } from "../api";
import type { CaseRecord } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated: (created: CaseRecord) => void;
}

export const CreateCaseModal: React.FC<Props> = ({ open, onClose, onCreated }) => {
  const [title, setTitle] = useState("");
  const [caseRef, setCaseRef] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.createCase({
        title: title.trim(),
        case_reference: caseRef.trim(),
        description: description.trim(),
      });
      setTitle("");
      setCaseRef("");
      setDescription("");
      onCreated(created);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not create investigation");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-xs p-4">
      <form onSubmit={handleSubmit} className="w-full max-w-lg bg-[#101929] rounded-2xl border border-[#2d415f] shadow-2xl overflow-hidden text-slate-200">
        <div className="px-6 py-4 border-b border-[#1f2f47] flex items-center justify-between bg-[#0c1320]">
          <div className="flex items-center gap-2 font-semibold text-slate-100">
            <FolderPlus className="w-5 h-5 text-cyan-400" />
            Create New Investigation
          </div>
          <button type="button" onClick={onClose} className="p-1 rounded hover:bg-[#1f2f47] text-slate-400 hover:text-slate-100">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-4 text-sm">
          <p className="text-xs text-slate-400">
            Each investigation keeps its uploaded files, hashes, timeline, and reports strictly isolated on your computer.
          </p>
          {error && <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/35 text-xs text-rose-200">{error}</div>}
          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">Case Name *</label>
            <input
              required
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Storefront Break-In Investigation"
              className="w-full px-3 py-2 text-sm cw-input-dark"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">Case Reference (Optional)</label>
            <input
              value={caseRef}
              onChange={(e) => setCaseRef(e.target.value)}
              placeholder="e.g. FIR-2026-4412 or Incident #18"
              className="w-full px-3 py-2 text-sm cw-input-dark"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">Short Notes (Optional)</label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Brief context about what is being investigated..."
              className="w-full px-3 py-2 text-sm cw-input-dark"
            />
          </div>
        </div>

        <div className="px-6 py-3.5 border-t border-[#1f2f47] bg-[#0c1320] flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-lg text-xs font-medium text-slate-300 hover:bg-[#1f2f47]">
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy || !title.trim()}
            className="px-5 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
          >
            {busy ? "Creating..." : "Create Investigation"}
          </button>
        </div>
      </form>
    </div>
  );
};
