import React, { useCallback, useEffect, useState } from "react";
import { Check, Search, X } from "lucide-react";
import { api } from "../api";
import { EvidenceChipList, WorkspaceHeader } from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import {
  Badge,
  Button,
  DataTableView,
  InlineAlert,
  Input,
  Panel,
  ProvenanceBlock,
  Select,
  type ProvenanceKind,
  type TableColumn,
} from "../components/ui";
import { formatBadgeLabel } from "../formatters";
import type { CaseRecord, EntityItem, ResolutionProposal } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

function proposalProvenance(status: string): ProvenanceKind {
  const s = (status || "").toLowerCase();
  if (s === "confirmed_same") return "confirmed";
  if (s === "rejected_distinct") return "rejected";
  return "automated_review";
}

export const PeopleEntitiesPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [entities, setEntities] = useState<EntityItem[]>([]);
  const [proposals, setProposals] = useState<ResolutionProposal[]>([]);
  const [typeFilter, setTypeFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyProposalId, setBusyProposalId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getEntities(activeCase.case_id, typeFilter);
      setEntities(res.entities);
      setProposals(res.resolution_proposals);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load people and entities.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id, typeFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleReview = async (pid: string, decision: "confirmed_same" | "rejected_distinct") => {
    setBusyProposalId(pid);
    setError(null);
    try {
      await api.reviewProposal(activeCase.case_id, pid, decision);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save entity resolution decision.");
    } finally {
      setBusyProposalId(null);
    }
  };

  const filtered = entities.filter(
    (e) => !search.trim() || e.display_label.toLowerCase().includes(search.toLowerCase())
  );

  const columns: Array<TableColumn<EntityItem>> = [
    {
      key: "category",
      header: "Category",
      render: (e) => <Badge tone="neutral">{formatBadgeLabel(e.entity_type)}</Badge>,
    },
    {
      key: "label",
      header: "Name or identifier",
      render: (e) => <span className="font-medium text-ink">{e.display_label}</span>,
    },
    {
      key: "mentions",
      header: "Mentions",
      align: "right",
      render: (e) => <span className="tabular-nums font-medium text-ink">{e.mention_count}</span>,
    },
    {
      key: "files",
      header: "Found in files",
      render: (e) => (
        <EvidenceChipList ids={e.source_evidence_ids} onOpenEvidence={onOpenEvidence} />
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="People & entities"
        subtitle="Names, phone numbers, email addresses, vehicles, devices, and locations extracted from case files."
        onRefresh={() => void load()}
        loading={loading}
      />

      {error && (
        <InlineAlert tone="contradiction" onDismiss={() => setError(null)}>
          {error}
        </InlineAlert>
      )}

      {proposals.length > 0 && (
        <Panel
          title={`Possible duplicate identifiers (${proposals.length})`}
          description="Similar names or numbers are never merged automatically. Confirm whether each pair refers to the same person or device."
          padded={false}
        >
          <div className="divide-y divide-border">
            {proposals.map((p) => (
              <div
                key={p.proposal_id}
                className="p-4 flex flex-wrap items-start justify-between gap-4"
              >
                <ProvenanceBlock
                  kind={proposalProvenance(p.status)}
                  sourceLabel="Identifier similarity check"
                  meta={<StatusPill status={p.status} />}
                  className="flex-1 min-w-[260px]"
                >
                  <div className="flex flex-wrap items-center gap-2 text-cw-14">
                    <span className="font-semibold text-ink">{p.entity_a_label}</span>
                    <span className="text-ink-secondary">compared with</span>
                    <span className="font-semibold text-ink">{p.entity_b_label}</span>
                  </div>
                  <p className="text-cw-13 text-ink-secondary mt-0.5">{p.reason}</p>
                </ProvenanceBlock>

                <div className="flex items-center gap-2 shrink-0 self-center">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busyProposalId === p.proposal_id}
                    onClick={() => void handleReview(p.proposal_id, "confirmed_same")}
                  >
                    <Check className="w-3.5 h-3.5 text-confirmed" aria-hidden="true" />
                    Confirm same
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busyProposalId === p.proposal_id}
                    onClick={() => void handleReview(p.proposal_id, "rejected_distinct")}
                  >
                    <X className="w-3.5 h-3.5 text-contradiction" aria-hidden="true" />
                    Keep separate
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <section className="bg-surface border border-border rounded-panel overflow-hidden">
        <div className="p-4 border-b border-border flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <label htmlFor="cw-entities-search" className="sr-only">
              Search extracted identifiers
            </label>
            <Search
              className="w-4 h-4 text-ink-secondary absolute left-3 top-2.5 pointer-events-none"
              aria-hidden="true"
            />
            <Input
              id="cw-entities-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search people, phones, emails, plates, or locations…"
              className="h-9 pl-9 text-cw-13"
            />
          </div>
          <div className="w-52">
            <label htmlFor="cw-entities-category" className="sr-only">
              Filter by category
            </label>
            <Select
              id="cw-entities-category"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="h-9 text-cw-13"
            >
              <option value="all">All categories</option>
              <option value="person">People</option>
              <option value="phone">Phone numbers</option>
              <option value="email">Emails</option>
              <option value="device_id">Devices / IMEI / MAC</option>
              <option value="vehicle_reg">Vehicle plates</option>
              <option value="location">Locations</option>
              <option value="ip">IP addresses</option>
              <option value="url">Web links</option>
              <option value="account_id">Account / badge IDs</option>
            </Select>
          </div>
        </div>

        <DataTableView
          flush
          caption="Extracted people and entities"
          columns={columns}
          rows={filtered}
          rowKey={(e) => e.entity_id}
          loading={loading && entities.length === 0}
          emptyTitle="No people or entities found"
          emptyMessage={
            search || typeFilter !== "all"
              ? "Clear or adjust the filters above to view all extracted identifiers."
              : "Upload and analyse evidence files to extract people, phone numbers, vehicles, and locations."
          }
        />
      </section>
    </div>
  );
};
