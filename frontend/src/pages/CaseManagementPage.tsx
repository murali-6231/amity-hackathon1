import React, { useMemo, useState } from "react";
import { Archive, ArchiveRestore, Edit3, Search, Trash2 } from "lucide-react";
import { api } from "../api";
import { WorkspaceBanners } from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import {
  Badge,
  Button,
  ConfirmDialog,
  DataTableView,
  Dialog,
  Field,
  Input,
  PageHeader,
  Select,
  Textarea,
  type TableColumn,
} from "../components/ui";
import { formatStructuredTimestamp } from "../formatters";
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
  const [archiveTarget, setArchiveTarget] = useState<CaseRecord | null>(null);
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
      if (
        q &&
        !`${c.case_id} ${c.title} ${c.case_reference} ${c.description} ${c.lead_investigator}`
          .toLowerCase()
          .includes(q)
      ) {
        return false;
      }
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
      setSuccess(`Updated details for ${editing.case_id}. Sealed vault files remain untouched.`);
      setEditing(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update case details.");
    } finally {
      setBusyId(null);
    }
  };

  const executeStatusUpdate = async (c: CaseRecord, nextStatus: "active" | "archived") => {
    setBusyId(c.case_id);
    setError(null);
    setSuccess(null);
    try {
      await api.updateCase(c.case_id, { status: nextStatus });
      await onRefreshCases();
      setArchiveTarget(null);
      setSuccess(`${c.case_id} marked as ${nextStatus}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to update status for ${c.case_id}.`);
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleArchive = (c: CaseRecord) => {
    if (c.status === "active") {
      setArchiveTarget(c);
    } else {
      void executeStatusUpdate(c, "active");
    }
  };

  const columns: Array<TableColumn<CaseRecord>> = [
    {
      key: "name",
      header: "Investigation",
      render: (r) => (
        <div className="max-w-md space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-ink">{r.title}</span>
            {r.is_demo && <Badge tone="review">Synthetic demo</Badge>}
          </div>
          <div className="text-cw-13 text-ink-secondary">
            <span className="font-mono">{r.case_id}</span>
            {r.case_reference ? ` · Ref ${r.case_reference}` : ""}
            {r.lead_investigator ? ` · ${r.lead_investigator}` : ""}
          </div>
          {r.description && (
            <p className="text-cw-13 text-ink-secondary line-clamp-1" title={r.description}>
              {r.description}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <StatusPill status={r.status} />,
    },
    {
      key: "evidence",
      header: "Files",
      align: "right",
      render: (r) => (
        <div className="tabular-nums">
          <span className="text-ink font-medium">{r.evidence_count}</span>
          {r.pending_analysis_count > 0 && (
            <span className="text-review block text-cw-13">
              {r.pending_analysis_count} pending
            </span>
          )}
        </div>
      ),
    },
    {
      key: "events",
      header: "Events",
      align: "right",
      render: (r) => <span className="tabular-nums text-ink-secondary">{r.event_count}</span>,
    },
    {
      key: "findings",
      header: "Findings",
      align: "right",
      render: (r) => <span className="tabular-nums text-ink-secondary">{r.anomaly_count}</span>,
    },
    {
      key: "updated",
      header: "Updated",
      align: "right",
      render: (r) => (
        <span className="font-mono text-ink-secondary whitespace-nowrap">
          {formatStructuredTimestamp(r.updated_at || r.created_at, null, { dateOnly: true })}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (r) => (
        <div className="inline-flex items-center justify-end gap-1 whitespace-nowrap">
          {r.case_id === activeCaseId ? (
            <Badge tone="accent">Selected</Badge>
          ) : (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onOpenCase(r.case_id, "overview")}
            >
              Open
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openEdit(r)}
            title="Edit case details"
            aria-label={`Edit details for ${r.case_id}`}
            className="px-2"
          >
            <Edit3 className="w-3.5 h-3.5" aria-hidden="true" />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={busyId === r.case_id}
            onClick={() => handleToggleArchive(r)}
            title={r.status === "active" ? "Archive investigation" : "Reopen investigation"}
            aria-label={
              r.status === "active"
                ? `Archive investigation ${r.case_id}`
                : `Reopen investigation ${r.case_id}`
            }
            className="px-2"
          >
            {r.status === "active" ? (
              <Archive className="w-3.5 h-3.5" aria-hidden="true" />
            ) : (
              <ArchiveRestore className="w-3.5 h-3.5" aria-hidden="true" />
            )}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onDeleteCase(r.case_id)}
            title={`Delete ${r.case_id}`}
            aria-label={`Delete ${r.case_id}`}
            className="px-2 text-contradiction hover:text-contradiction-hover"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Cases"
        description="Create, edit, archive, or open isolated local investigations stored on this computer."
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              loading={seedingDemo}
              onClick={() => void onSeedDemo()}
            >
              {seedingDemo ? "Opening demo…" : "Open demo case"}
            </Button>
            <Button variant="primary" size="sm" onClick={onCreateOpen}>
              Create investigation
            </Button>
          </>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      {cases.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="text-cw-14 text-ink">
            <strong className="font-semibold tabular-nums">{cases.length}</strong>{" "}
            {cases.length === 1 ? "investigation" : "investigations"}
            <span className="text-ink-secondary">
              {" · "}
              <span className="tabular-nums">{activeCount}</span> active,{" "}
              <span className="tabular-nums">{archivedCount}</span> archived
              {" · "}
              <span className="tabular-nums">{totalEvidence}</span> evidence{" "}
              {totalEvidence === 1 ? "file" : "files"}
              {pendingTotal > 0 ? (
                <>
                  {" ("}
                  <span className="text-review font-medium tabular-nums">
                    {pendingTotal} awaiting analysis
                  </span>
                  {")"}
                </>
              ) : null}
            </span>
          </p>
        </div>
      )}

      <section className="bg-surface border border-border rounded-panel overflow-hidden">
        <div className="p-4 border-b border-border flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <label htmlFor="cw-cases-search" className="sr-only">
              Search investigations
            </label>
            <Search
              className="w-4 h-4 text-ink-secondary absolute left-3 top-2.5 pointer-events-none"
              aria-hidden="true"
            />
            <Input
              id="cw-cases-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by case ID, title, reference, or lead investigator…"
              className="h-9 pl-9 text-cw-13"
            />
          </div>
          <div className="w-40">
            <label htmlFor="cw-cases-status" className="sr-only">
              Filter by status
            </label>
            <Select
              id="cw-cases-status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "archived")}
              className="h-9 text-cw-13"
            >
              <option value="all">All statuses</option>
              <option value="active">Active only</option>
              <option value="archived">Archived only</option>
            </Select>
          </div>
          <div className="w-44">
            <label htmlFor="cw-cases-kind" className="sr-only">
              Filter by source
            </label>
            <Select
              id="cw-cases-kind"
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value as "all" | "real" | "demo")}
              className="h-9 text-cw-13"
            >
              <option value="all">All sources</option>
              <option value="real">Investigator cases</option>
              <option value="demo">Synthetic demos</option>
            </Select>
          </div>
        </div>

        <DataTableView
          flush
          caption="Investigations"
          rows={filtered}
          rowKey={(r) => r.case_id}
          selectedKey={activeCaseId}
          columns={columns}
          emptyTitle={cases.length === 0 ? "No investigations created yet" : "No matching cases"}
          emptyMessage={
            cases.length === 0
              ? "Create an investigation or open the synthetic demo case to start examining evidence."
              : "Clear or adjust the filters above to display all investigations."
          }
        />
      </section>

      <Dialog
        open={Boolean(editing)}
        onClose={() => {
          if (!busyId) setEditing(null);
        }}
        title={
          editing ? (
            <>
              Edit case details · <span className="font-mono">{editing.case_id}</span>
            </>
          ) : (
            "Edit case details"
          )
        }
        titleId="cw-edit-case-title"
        footer={
          editing ? (
            <>
              <Button
                variant="secondary"
                onClick={() => setEditing(null)}
                disabled={busyId === editing.case_id}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                form="cw-edit-case-form"
                variant="primary"
                loading={busyId === editing.case_id}
                disabled={!editTitle.trim()}
              >
                Save changes
              </Button>
            </>
          ) : undefined
        }
      >
        {editing && (
          <form id="cw-edit-case-form" onSubmit={handleSaveEdit} className="space-y-4">
            <Field id="cw-edit-title" label="Case name" required>
              <Input
                id="cw-edit-title"
                data-autofocus
                required
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
              />
            </Field>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field id="cw-edit-ref" label="Case reference">
                <Input
                  id="cw-edit-ref"
                  value={editRef}
                  onChange={(e) => setEditRef(e.target.value)}
                />
              </Field>
              <Field id="cw-edit-lead" label="Lead investigator">
                <Input
                  id="cw-edit-lead"
                  value={editLead}
                  onChange={(e) => setEditLead(e.target.value)}
                />
              </Field>
            </div>
            <Field id="cw-edit-desc" label="Notes">
              <Textarea
                id="cw-edit-desc"
                rows={3}
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
              />
            </Field>
          </form>
        )}
      </Dialog>

      <ConfirmDialog
        open={Boolean(archiveTarget)}
        onClose={() => {
          if (!busyId) setArchiveTarget(null);
        }}
        onConfirm={() => {
          if (archiveTarget) return executeStatusUpdate(archiveTarget, "archived");
        }}
        title="Archive investigation"
        description={
          archiveTarget ? (
            <>
              Archive <span className="font-mono text-ink">{archiveTarget.case_id}</span>? Archived cases remain readable on this computer and can be reopened at any time.
            </>
          ) : null
        }
        confirmLabel="Archive investigation"
        busy={Boolean(archiveTarget && busyId === archiveTarget.case_id)}
      />
    </div>
  );
};
