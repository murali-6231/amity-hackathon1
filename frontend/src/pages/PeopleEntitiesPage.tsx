import React, { useEffect, useState } from "react";
import { Check, GitMerge, X } from "lucide-react";
import { api } from "../api";
import { StatusPill } from "../components/StatusPill";
import type { CaseRecord, EntityItem, ResolutionProposal } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

export const PeopleEntitiesPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [entities, setEntities] = useState<EntityItem[]>([]);
  const [proposals, setProposals] = useState<ResolutionProposal[]>([]);
  const [typeFilter, setTypeFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    const res = await api.getEntities(activeCase.case_id, typeFilter);
    setEntities(res.entities);
    setProposals(res.resolution_proposals);
  };

  useEffect(() => {
    setError(null);
    load().catch((err) => {
      setError(err instanceof Error ? err.message : "Failed to load people and entities.");
    });
  }, [activeCase.case_id, typeFilter]);

  const handleReview = async (pid: string, decision: "confirmed_same" | "rejected_distinct") => {
    setError(null);
    try {
      await api.reviewProposal(activeCase.case_id, pid, decision);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save entity resolution review.");
    }
  };

  const filtered = entities.filter((e) => !search.trim() || e.display_label.toLowerCase().includes(search.toLowerCase()));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-100">People and Entities</h1>
        <p className="text-xs text-slate-400">
          Names, phone numbers, email addresses, vehicles, devices, and locations extracted from your case files.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200">{error}</div>
      )}

      {proposals.length > 0 && (
        <div className="bg-amber-950/25 rounded-2xl border border-amber-500/35 p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-200">
            <GitMerge className="w-4 h-4 text-amber-300" />
            Possible Duplicate Identifiers — Confirm or Reject ({proposals.length})
          </div>
          <p className="text-xs text-amber-100/80">
            Similar names or phone numbers are never merged automatically. Review and decide if these refer to the same person or device.
          </p>
          <div className="space-y-2">
            {proposals.map((p) => (
              <div key={p.proposal_id} className="bg-[#0c1320] rounded-xl border border-amber-500/30 p-3 flex flex-wrap items-center justify-between gap-3">
                <div className="text-xs space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-100">{p.entity_a_label}</span>
                    <span className="text-slate-500">↔</span>
                    <span className="font-semibold text-slate-100">{p.entity_b_label}</span>
                    <StatusPill status={p.status} />
                  </div>
                  <div className="text-slate-400">{p.reason}</div>
                </div>
                <div className="flex gap-1.5">
                  <button
                    onClick={() => handleReview(p.proposal_id, "confirmed_same")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white"
                  >
                    <Check className="w-3.5 h-3.5" /> Same
                  </button>
                  <button
                    onClick={() => handleReview(p.proposal_id, "rejected_distinct")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#162236] border border-[#2d415f] hover:bg-[#1e2f4b] text-slate-200"
                  >
                    <X className="w-3.5 h-3.5" /> Different
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-3 text-xs">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search people, phones, emails, plates..."
          className="flex-1 min-w-[220px] px-3 py-2 text-xs cw-input-dark"
        />
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="px-3 py-2 text-xs cw-input-dark"
        >
          <option value="all">All Categories</option>
          <option value="person">People</option>
          <option value="phone">Phone Numbers</option>
          <option value="email">Emails</option>
          <option value="device_id">Devices / IMEI / MAC</option>
          <option value="vehicle_reg">Vehicle Plates</option>
          <option value="location">Locations</option>
          <option value="ip">IP Addresses</option>
          <option value="url">Web Links</option>
          <option value="account_id">Account / Badge IDs</option>
        </select>
      </div>

      <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] overflow-hidden">
        <table className="w-full text-left text-xs">
          <thead className="bg-[#142034] text-slate-400 uppercase text-[10px] border-b border-[#1f2f47]">
            <tr>
              <th className="px-4 py-3">Category</th>
              <th className="px-4 py-3">Name / Identifier</th>
              <th className="px-4 py-3">Mentions</th>
              <th className="px-4 py-3">Found In Files</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a273d]">
            {filtered.map((e) => (
              <tr key={e.entity_id} className="hover:bg-[#121d30]">
                <td className="px-4 py-3 font-medium text-cyan-300 capitalize">{e.entity_type.replace("_", " ")}</td>
                <td className="px-4 py-3 font-semibold text-slate-100">{e.display_label}</td>
                <td className="px-4 py-3 font-mono text-slate-300">{e.mention_count}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-1">
                    {e.source_evidence_ids.map((eid) => (
                      <button
                        key={eid}
                        onClick={() => onOpenEvidence(eid)}
                        className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#090f1a] hover:bg-cyan-500/20 text-cyan-200 border border-[#2d415f]"
                      >
                        {eid}
                      </button>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <div className="p-8 text-center text-xs text-slate-500">No people or entities extracted yet.</div>
        )}
      </div>
    </div>
  );
};
