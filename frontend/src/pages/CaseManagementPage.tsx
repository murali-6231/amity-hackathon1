import React, { useMemo, useState } from "react";
import { Archive, ArchiveRestore, Edit3, FilePlus2, FolderKanban, FolderOpen, HardDrive, Lock, Search, Trash2, X } from "lucide-react";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { WorkspaceBanners } from "../components/InnovationPrimitives";
import { MetricCard } from "../components/MetricCard";
import { StatusPill } from "../components/StatusPill";
import type { CaseRecord, SectionId } from "../types";

interface Props {
  cases: CaseRecord[];
  activeCaseId: string | null;
  onOpenCase: (caseId: string, section?: SectionId) => void;
  onCreateOpen: () => void;
  onRefreshCases: () => Promise<void>;
  onDeleteCase: (caseId: string) => void;
  onSeedDemo: () => Promise<void>;
  seedingDemo: boolean;
}

export const CaseManagementPage: React.FC<Props> = ({
  cases,
  activeCaseId,
  onOpenCase,
  onCreateOpen,
  onRefreshCases,
  onDeleteCase,
  onSeedDemo,
  seedingDemo,
}) => {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "archived">("all");
  const [kindFilter, setKindFilter] = useState<"all" | "real" | "demo">("all");
  const [editing, setEditing] = useState<CaseRecord | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editRef, setEditRef] = useState("");
  const [editLead, setEditLead] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return cases.filter((c) => {
      if (statusFilter !== "all" && c.status !== statusFilter) return false;
      if (kindFilter === "real" && c.is_demo) return false;
      if (kindFilter === "demo" && !c.is_demo) return false;
      if (q && !`${c.case_id} ${c.title} ${c.case_reference} ${c.description} ${c.lead_investigator}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [cases, search, statusFilter, kindFilter]);

  const activeCount = cases.filter((c) => c.status === "active").length;
  const archivedCount = cases.filter((c) => c.status !== "active").length;
  const totalEvidence = cases.reduce((acc, c) => acc + c.evidence_count, 0);
  const pendingTotal = cases.reduce((acc, c) => acc + c.pending_analysis_count, 0);

  const openEdit = (c: CaseRecord) => {
    setEditing(c);
    setEditTitle(c.title);
    setEditRef(c.case_reference || "");
    setEditLead(c.lead_investigator || "");
    setEditDesc(c.description || "");
    setError(null);
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing || !editTitle.trim()) return;
    setBusyId(editing.case_id);
    setError(null);
    setSuccess(null);
    try {
      await api.updateCase(editing.case_id, {
        title: editTitle.trim(),
        case_reference: editRef.trim(),
        lead_investigator: editLead.trim() || undefined,
        description: editDesc.trim(),
      });
      await onRefreshCases();
      setSuccess(`Updated metadata for ${editing.case_id}. Evidence vault and hashes remain isolated and untouched.`);
      setEditing(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update investigation metadata.");
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleArchive = async (c: CaseRecord) => {
    const nextStatus = c.status === "active" ? "archived" : "active";
    if (
      nextStatus === "archived" &&
      !window.confirm(
        `Archive ${c.case_id}? Archived investigations remain readable and isolated, and feedback targeting them is automatically quarantined from policy learning.`
      )
    ) {
      return;
    }
    setBusyId(c.case_id);
    setError(null);
    setSuccess(null);
    try {
      await api.updateCase(c.case_id, { status: nextStatus });
      await onRefreshCases();
      setSuccess(`${c.case_id} marked as '${nextStatus}'.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to update status for ${c.case_id}.`);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="cw-panel p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 max-w-2xl">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">Command Workspace</div>
          <h1 className="text-xl font-bold text-slate-100">Case Management</h1>
          <p className="text-xs text-slate-400">
            Create, edit metadata, filter, archive, and open isolated local forensic investigations. Each case maintains separate vault storage, hashes, timelines, and feedback context boundaries.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void onSeedDemo()}
            disabled={seedingDemo}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-amber-200 disabled:opacity-50"
          >
            <FolderOpen className="w-3.5 h-3.5" />
            {seedingDemo ? "Seeding..." : "Seed Synthetic Demo"}
          </button>
          <button
            type="button"
            onClick={onCreateOpen}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
          >
            <FilePlus2 className="w-3.5 h-3.5" />
            Create New Investigation
          </button>
        </div>
      </div>

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricCard label="Total Investigations" value={cases.length} accent="cyan" icon={FolderKanban} />
        <MetricCard label="Active / Archived" value={`${activeCount} / ${archivedCount}`} subtitle="Archived cases block auto-learning" accent="teal" icon={Lock} />
        <MetricCard label="Total Evidence Items" value={totalEvidence} subtitle="Isolated per case vault" accent="blue" icon={HardDrive} />
        <MetricCard label="Pending Analysis" value={pendingTotal} subtitle="Files awaiting extraction" accent={pendingTotal > 0 ? "amber" : "neutral"} />
      </div>

      <div className="cw-panel p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search case ID, title, reference, lead investigator..."
              className="w-full pl-9 pr-3 py-2 text-xs cw-input-dark"
            />
          </div>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "archived")} className="px-3 py-2 cw-input-dark">
            <option value="all">All Statuses</option>
            <option value="active">Active Only</option>
            <option value="archived">Archived Only</option>
          </select>
          <select value={kindFilter} onChange={(e) => setKindFilter(e.target.value as "all" | "real" | "demo")} className="px-3 py-2 cw-input-dark">
            <option value="all">All Sources</option>
            <option value="real">Investigator Cases</option>
            <option value="demo">Synthetic Demos</option>
          </select>
        </div>

        <DataTable
          rows={filtered}
          rowKey={(r) => r.case_id}
          emptyTitle="No matching investigations"
          emptyMessage="Adjust filters, create a new investigation, or seed the synthetic demo case."
          columns={[
            {
              key: "case_id",
              header: "Case ID",
              render: (r) => (
                <div className="space-y-0.5">
                  <div className="font-mono text-cyan-300 font-semibold">{r.case_id}</div>
                  {r.is_demo && (
                    <span className="inline-block text-[9px] font-semibold uppercase px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-200 border border-amber-500/35">
                      Synthetic
                    </span>
                  )}
                </div>
              ),
            },
            {
              key: "title",
              header: "Investigation",
              render: (r) => (
                <div className="max-w-md space-y-0.5">
                  <div className="font-semibold text-slate-100">{r.title}</div>
                  <div className="text-[11px] text-slate-400 line-clamp-2">{r.description || "No description provided."}</div>
                  <div className="text-[10px] font-mono text-slate-500">
                    {r.case_reference ? `Ref: ${r.case_reference} · ` : ""}Lead: {r.lead_investigator || "Unassigned"}
                  </div>
                </div>
              ),
            },
            { key: "status", header: "Status", render: (r) => <StatusPill status={r.status} /> },
            {
              key: "metrics",
              header: "Evidence / Events / Anomalies",
              align: "right",
              render: (r) => (
                <div className="font-mono text-[11px] space-y-0.5 whitespace-nowrap">
                  <div className="text-slate-200">
                    {r.evidence_count} {r.evidence_count === 1 ? "file" : "files"} · {r.event_count} {r.event_count === 1 ? "event" : "events"}
                  </div>
                  <div className="text-slate-400">
                    {r.entity_count} {r.entity_count === 1 ? "entity" : "entities"} · {r.anomaly_count} {r.anomaly_count === 1 ? "anomaly" : "anomalies"}
                    {r.pending_analysis_count > 0 && <span className="text-amber-300"> ({r.pending_analysis_count} pending)</span>}
                  </div>
                </div>
              ),
            },
            {
              key: "actions",
              header: "Actions",
              align: "right",
              render: (r) => (
                <div className="inline-flex items-center gap-1.5 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => onOpenCase(r.case_id, "overview")}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold ${
                      r.case_id === activeCaseId
                        ? "bg-teal-500/20 text-teal-200 border border-teal-500/35"
                        : "bg-cyan-600 hover:bg-cyan-500 text-white"
                    }`}
                  >
                    {r.case_id === activeCaseId ? "Active" : "Open"}
                  </button>
                  <button
                    type="button"
                    onClick={() => openEdit(r)}
                    className="p-1.5 rounded-lg text-slate-300 hover:text-cyan-200 hover:bg-[#162236] border border-transparent hover:border-[#2d415f]"
                    title="Edit metadata"
                    aria-label={`Edit metadata for ${r.case_id}`}
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={busyId === r.case_id}
                    onClick={() => void handleToggleArchive(r)}
                    className="p-1.5 rounded-lg text-slate-300 hover:text-amber-200 hover:bg-amber-500/10 border border-transparent hover:border-amber-500/30 disabled:opacity-40"
                    title={r.status === "active" ? "Archive investigation" : "Reopen investigation"}
                    aria-label={r.status === "active" ? `Archive investigation ${r.case_id}` : `Reopen investigation ${r.case_id}`}
                  >
                    {r.status === "active" ? <Archive className="w-3.5 h-3.5" /> : <ArchiveRestore className="w-3.5 h-3.5" />}
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteCase(r.case_id)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-rose-500/15"
                    title={`Delete ${r.case_id}`}
                    aria-label={`Delete ${r.case_id}`}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ),
            },
          ]}
        />
      </div>

      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-xs p-4">
          <form onSubmit={handleSaveEdit} className="w-full max-w-lg bg-[#101929] border border-[#2d415f] rounded-2xl shadow-2xl overflow-hidden text-slate-200">
            <div className="px-5 py-3.5 bg-[#0c1320] border-b border-[#1f2f47] flex items-center justify-between">
              <div className="text-sm font-semibold text-slate-100">Edit Case Metadata · <span className="font-mono text-cyan-300">{editing.case_id}</span></div>
              <button type="button" onClick={() => setEditing(null)} className="p-1 rounded hover:bg-[#1f2f47] text-slate-400">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 space-y-3 text-xs">
              <div>
                <label className="block font-semibold text-slate-300 mb-1">Case Title *</label>
                <input required value={editTitle} onChange={(e) => setEditTitle(e.target.value)} className="w-full px-3 py-2 cw-input-dark" />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-slate-300 mb-1">Reference</label>
                  <input value={editRef} onChange={(e) => setEditRef(e.target.value)} className="w-full px-3 py-2 cw-input-dark" />
                </div>
                <div>
                  <label className="block font-semibold text-slate-300 mb-1">Lead Investigator</label>
                  <input value={editLead} onChange={(e) => setEditLead(e.target.value)} className="w-full px-3 py-2 cw-input-dark" />
                </div>
              </div>
              <div>
                <label className="block font-semibold text-slate-300 mb-1">Description</label>
                <textarea rows={3} value={editDesc} onChange={(e) => setEditDesc(e.target.value)} className="w-full px-3 py-2 cw-input-dark" />
              </div>
            </div>
            <div className="px-5 py-3 bg-[#0c1320] border-t border-[#1f2f47] flex justify-end gap-2">
              <button type="button" onClick={() => setEditing(null)} className="px-3.5 py-1.5 rounded-lg text-xs text-slate-300 hover:bg-[#1f2f47]">Cancel</button>
              <button type="submit" disabled={busyId === editing.case_id} className="px-4 py-1.5 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
                {busyId === editing.case_id ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
