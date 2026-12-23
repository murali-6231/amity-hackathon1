import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileSearch, GitCompare, MessageSquarePlus, PlusCircle, RefreshCw, Scale, XCircle } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  EpistemicBadge,
  EvidenceChipList,
  HumanReviewHistoryList,
  InlineReasonBox,
  LoadingCard,
  WorkspaceAIInsightPanel,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import type { CaseRecord, CaseReviewRecord, EvidenceItem, V1HypothesisArenaResponse } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

type ActivePrompt = {
  hypothesisId: string;
  action: "REJECT" | "REQUEST_EVIDENCE" | "COMMENT";
} | null;

export const HypothesisArenaPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [arena, setArena] = useState<V1HypothesisArenaResponse | null>(null);
  const [evidenceItems, setEvidenceItems] = useState<EvidenceItem[]>([]);
  const [reviews, setReviews] = useState<CaseReviewRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [recomputing, setRecomputing] = useState(false);
  const [confirmRecompute, setConfirmRecompute] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newSupportIds, setNewSupportIds] = useState<string[]>([]);
  const [newContraIds, setNewContraIds] = useState<string[]>([]);
  const [newAssumptions, setNewAssumptions] = useState("");
  const [newMissing, setNewMissing] = useState("");
  const [newQuestions, setNewQuestions] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [promptState, setPromptState] = useState<ActivePrompt>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, evList, revList] = await Promise.all([
        api.getV1HypothesisArena(activeCase.case_id),
        api.listEvidence(activeCase.case_id).catch(() => []),
        api.listCaseReviews(activeCase.case_id, "hypothesis").catch(() => []),
      ]);
      setArena(data);
      setEvidenceItems(evList);
      setReviews(revList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load hypotheses.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setPromptState(null);
    setSuccess(null);
    setConfirmRecompute(false);
    setShowCreateForm(false);
    setNewTitle("");
    setNewDescription("");
    setNewSupportIds([]);
    setNewContraIds([]);
    setNewAssumptions("");
    setNewMissing("");
    setNewQuestions("");
    load();
  }, [load]);

  const toggleId = (list: string[], id: string, setter: (next: string[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  };

  const splitLines = (text: string) => text.split("\n").map((s) => s.trim()).filter(Boolean);

  const handleCreateHypothesis = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = newTitle.trim();
    const description = newDescription.trim();
    if (title.length < 3) { setError("Hypothesis title must be at least 3 characters."); return; }
    if (description.length < 5) { setError("Hypothesis description must be at least 5 characters."); return; }
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await api.createHypothesis(activeCase.case_id, {
        title,
        description,
        supporting_evidence: newSupportIds.map((eid) => ({ evidence_id: eid, source_location: "investigator_citation" })),
        contradicting_evidence: newContraIds.map((eid) => ({ evidence_id: eid, source_location: "investigator_citation" })),
        assumptions: splitLines(newAssumptions),
        missing_evidence: splitLines(newMissing),
        unresolved_questions: splitLines(newQuestions),
      });
      setShowCreateForm(false);
      setNewTitle("");
      setNewDescription("");
      setNewSupportIds([]);
      setNewContraIds([]);
      setNewAssumptions("");
      setNewMissing("");
      setNewQuestions("");
      setSuccess(`Created manual hypothesis ${String(created.hypothesis_id || "")}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create manual hypothesis.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRecomputeIntelligence = async () => {
    setRecomputing(true);
    setError(null);
    setSuccess(null);
    try {
      await api.recomputeIntelligence(activeCase.case_id);
      setConfirmRecompute(false);
      setSuccess("Intelligence recomputed (graph, anomalies, contradictions, evidence gaps, machine hypotheses, and challenges refreshed). Manual hypotheses and review states were preserved.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to recompute intelligence.");
    } finally {
      setRecomputing(false);
    }
  };

  const handleReviewAction = async (
    hypothesisId: string,
    payload: { action: "RETAIN" | "REJECT" | "REQUEST_EVIDENCE" | "COMMENT"; comment?: string; reason?: string; requestedEvidence?: string }
  ) => {
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.reviewV1Hypothesis(activeCase.case_id, hypothesisId, payload);
      setPromptState(null);
      setSuccess(`Recorded investigator action '${payload.action}' on ${hypothesisId} (v${res.hypothesis.version}).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit hypothesis review.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Hypothesis Arena"
        subtitle="Side-by-side evaluation of competing forensic explanations. Multiple plausible hypotheses are preserved without forcing a single winner or implying legal proof."
        onRefresh={load}
        loading={loading}
        rightSlot={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setShowCreateForm((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
            >
              <PlusCircle className="w-3.5 h-3.5" />
              {showCreateForm ? "Close Form" : "New Hypothesis"}
            </button>
            <button
              type="button"
              disabled={recomputing || evidenceItems.length === 0}
              onClick={() => setConfirmRecompute((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-amber-500/40 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${recomputing ? "animate-spin" : ""}`} />
              Recompute Intelligence
            </button>
          </div>
        }
      />

      {confirmRecompute && (
        <div className="p-4 rounded-xl bg-amber-950/30 border border-amber-500/40 text-xs text-amber-100 flex flex-wrap items-center justify-between gap-3">
          <span>
            <b>Confirm Intelligence Recompute:</b> Refreshes deterministic graph edges, anomalies, contradictions, evidence gaps, machine-generated hypotheses, and Devil&apos;s Advocate challenges for <code>{activeCase.case_id}</code>. Manual hypotheses and prior review statuses are preserved.
          </span>
          <div className="flex gap-2">
            <button type="button" disabled={recomputing} onClick={handleRecomputeIntelligence} className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-50">
              {recomputing ? "Recomputing..." : "Confirm Recompute"}
            </button>
            <button type="button" onClick={() => setConfirmRecompute(false)} className="px-3 py-1.5 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200">
              Cancel
            </button>
          </div>
        </div>
      )}

      {showCreateForm && (
        <form onSubmit={handleCreateHypothesis} className="bg-[#101929] rounded-2xl border border-cyan-500/35 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-100">Create Investigator-Authored Hypothesis</h2>
            <span className="text-[11px] text-slate-400">Preserved across automated intelligence recomputes</span>
          </div>
          <div className="grid grid-cols-1 gap-3 text-xs">
            <div>
              <label className="block font-semibold text-slate-300 mb-1">Hypothesis Title *</label>
              <input type="text" required minLength={3} maxLength={240} value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="e.g., Delayed sync caused apparent timestamp gap" className="w-full px-3 py-2 text-xs cw-input-dark" />
            </div>
            <div>
              <label className="block font-semibold text-slate-300 mb-1">Narrative / Description *</label>
              <textarea rows={3} required minLength={5} maxLength={4000} value={newDescription} onChange={(e) => setNewDescription(e.target.value)} placeholder="Explain the competing theory clearly and objectively..." className="w-full px-3 py-2 text-xs cw-input-dark" />
            </div>
            {evidenceItems.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="p-3 rounded-xl bg-teal-950/20 border border-teal-500/30 space-y-2">
                  <div className="font-semibold text-teal-200">Supporting Evidence ({newSupportIds.length})</div>
                  <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
                    {evidenceItems.map((ev) => (
                      <button key={ev.evidence_id} type="button" onClick={() => toggleId(newSupportIds, ev.evidence_id, setNewSupportIds)} className={`font-mono text-[10px] px-2 py-0.5 rounded border ${newSupportIds.includes(ev.evidence_id) ? "bg-teal-600 text-white border-teal-500" : "bg-[#090f1a] text-slate-300 border-[#2d415f] hover:border-teal-500/50"}`} title={ev.original_filename}>
                        {ev.evidence_id}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-rose-950/20 border border-rose-500/30 space-y-2">
                  <div className="font-semibold text-rose-200">Contradicting Evidence ({newContraIds.length})</div>
                  <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto">
                    {evidenceItems.map((ev) => (
                      <button key={ev.evidence_id} type="button" onClick={() => toggleId(newContraIds, ev.evidence_id, setNewContraIds)} className={`font-mono text-[10px] px-2 py-0.5 rounded border ${newContraIds.includes(ev.evidence_id) ? "bg-rose-600 text-white border-rose-500" : "bg-[#090f1a] text-slate-300 border-[#2d415f] hover:border-rose-500/50"}`} title={ev.original_filename}>
                        {ev.evidence_id}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold text-slate-300 mb-1">Assumptions (one per line)</label>
                <textarea rows={2} value={newAssumptions} onChange={(e) => setNewAssumptions(e.target.value)} className="w-full px-3 py-2 text-xs cw-input-dark" />
              </div>
              <div>
                <label className="block font-semibold text-slate-300 mb-1">Missing Evidence (one per line)</label>
                <textarea rows={2} value={newMissing} onChange={(e) => setNewMissing(e.target.value)} className="w-full px-3 py-2 text-xs cw-input-dark" />
              </div>
              <div>
                <label className="block font-semibold text-slate-300 mb-1">Unresolved Questions (one per line)</label>
                <textarea rows={2} value={newQuestions} onChange={(e) => setNewQuestions(e.target.value)} className="w-full px-3 py-2 text-xs cw-input-dark" />
              </div>
            </div>
          </div>
          <div className="flex gap-2">
            <button type="submit" disabled={submitting} className="px-4 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
              {submitting ? "Creating..." : "Create Hypothesis"}
            </button>
            <button type="button" onClick={() => setShowCreateForm(false)} className="px-4 py-2 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200">
              Cancel
            </button>
          </div>
        </form>
      )}

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <div className="p-3.5 rounded-xl bg-amber-950/25 border border-amber-500/35 text-xs text-amber-200 flex items-start gap-2">
        <Scale className="w-4 h-4 shrink-0 mt-0.5 text-amber-300" />
        <span>
          <b>Epistemic Notice:</b> Machine-generated hypotheses remain <b>UNVERIFIED HYPOTHESIS</b> until reviewed by a human investigator. Deterministic overlap scores reflect local evidence coverage—never statistically calibrated probability or proof of guilt.
        </span>
      </div>

      <WorkspaceAIInsightPanel caseId={activeCase.case_id} workspace="hypothesis_arena" title="Hypothesis Arena — Local AI Comparison" onOpenEvidence={onOpenEvidence} />

      {loading && !arena ? (
        <LoadingCard message="Loading competing hypotheses..." />
      ) : !arena || arena.hypotheses.length === 0 ? (
        <EmptyCard title="No Competing Hypotheses Available" detail="Upload and analyse case evidence first so CASEWEAVE can generate competing hypotheses with evidence traceability." />
      ) : (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-2.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <GitCompare className="w-4 h-4 text-cyan-400" />
                Shared Evidence Across Hypotheses ({arena.sharedEvidence.length})
              </div>
              {arena.sharedEvidence.length === 0 ? (
                <p className="text-xs text-slate-500">No shared supporting evidence items detected across multiple hypotheses.</p>
              ) : (
                <ul className="space-y-2 text-xs text-slate-300">
                  {arena.sharedEvidence.map((item) => (
                    <li key={item.evidenceId} className="flex flex-wrap items-center gap-2">
                      <EvidenceChipList ids={[item.evidenceId]} onOpenEvidence={onOpenEvidence} />
                      <span className="font-medium text-slate-100">{item.title}</span>
                      <span className="text-[11px] text-slate-400">({item.sharedByHypotheses.join(", ")})</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-2.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <FileSearch className="w-4 h-4 text-amber-400" />
                Conflicting / Ambiguous Evidence ({arena.conflictingEvidence.length})
              </div>
              {arena.conflictingEvidence.length === 0 ? (
                <p className="text-xs text-slate-500">No single evidence item currently both supports one hypothesis and contradicts another.</p>
              ) : (
                <ul className="space-y-2 text-xs text-slate-300">
                  {arena.conflictingEvidence.map((item) => (
                    <li key={item.evidenceId} className="flex flex-wrap items-center gap-2">
                      <EvidenceChipList ids={[item.evidenceId]} onOpenEvidence={onOpenEvidence} />
                      <span>Supports: <b className="text-teal-300">{item.supports.join(", ")}</b></span>
                      <span>| Contradicts: <b className="text-rose-300">{item.contradicts.join(", ")}</b></span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {arena.hypotheses.map((h) => {
              const isPromptOpen = promptState?.hypothesisId === h.hypothesisId;
              return (
                <div key={h.hypothesisId} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3.5 flex flex-col justify-between">
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs text-slate-400">{h.hypothesisId}</span>
                          <StatusPill status={h.status} />
                          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300">v{h.version}</span>
                          <EpistemicBadge value={h.epistemicClass} />
                        </div>
                        <h2 className="text-base font-bold text-slate-100">{h.title}</h2>
                      </div>
                      <div className="text-right">
                        <div className="text-xs font-semibold font-mono text-cyan-300">Coverage Score: {(h.confidence * 100).toFixed(0)}%</div>
                        <div className="text-[10px] text-slate-500">Heuristic (not probability)</div>
                      </div>
                    </div>

                    <p className="text-xs text-slate-300 leading-relaxed">{h.narrative}</p>

                    {h.assessmentMethodology && (
                      <div className="p-2.5 rounded-lg bg-[#0c1320] border border-[#1f2f47] text-[11px] text-slate-400">
                        <b className="text-slate-200">Assessment Method:</b> {h.assessmentMethodology}
                      </div>
                    )}

                    {h.rejectionReason && (
                      <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-500/35 text-xs text-rose-200">
                        <b>Investigator Rejection Reason:</b> {h.rejectionReason}
                      </div>
                    )}

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                      <div className="p-3 rounded-xl bg-teal-950/20 border border-teal-500/30 space-y-1">
                        <div className="font-semibold text-teal-200">Supporting Evidence ({h.supportingEvidenceIds.length})</div>
                        <EvidenceChipList ids={h.supportingEvidenceIds} onOpenEvidence={onOpenEvidence} />
                      </div>
                      <div className="p-3 rounded-xl bg-rose-950/20 border border-rose-500/30 space-y-1">
                        <div className="font-semibold text-rose-200">Contradicting Evidence ({h.contradictingEvidenceIds.length})</div>
                        <EvidenceChipList ids={h.contradictingEvidenceIds} onOpenEvidence={onOpenEvidence} />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                      <div>
                        <div className="font-semibold text-slate-300 mb-1">Assumptions ({h.assumptions.length})</div>
                        <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                          {h.assumptions.length ? h.assumptions.map((a, idx) => <li key={idx}>{a}</li>) : <li>None listed</li>}
                        </ul>
                      </div>
                      <div>
                        <div className="font-semibold text-slate-300 mb-1">Missing / Distinguishing Evidence ({h.missingEvidence.length})</div>
                        <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                          {h.missingEvidence.length ? h.missingEvidence.map((m, idx) => <li key={idx}>{m}</li>) : <li>None listed</li>}
                        </ul>
                      </div>
                    </div>
                  </div>

                  <div className="pt-3 border-t border-[#1f2f47] space-y-2">
                    <div className="text-[11px] text-slate-400">
                      {h.reviewedBy ? `Last reviewed by ${h.reviewedBy}${h.reviewedAt ? ` · ${new Date(h.reviewedAt).toLocaleString()}` : ""}` : "Awaiting investigator decision"}
                    </div>

                    <div className="flex flex-wrap gap-2">
                      <button type="button" disabled={submitting} onClick={() => handleReviewAction(h.hypothesisId, { action: "RETAIN", comment: "Retained for continued evaluation." })} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Retain
                      </button>
                      <button type="button" disabled={submitting} onClick={() => setPromptState({ hypothesisId: h.hypothesisId, action: "REJECT" })} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-50">
                        <XCircle className="w-3.5 h-3.5" /> Reject (Reason Required)
                      </button>
                      <button type="button" disabled={submitting} onClick={() => setPromptState({ hypothesisId: h.hypothesisId, action: "REQUEST_EVIDENCE" })} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#162236] border border-[#2d415f] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-50">
                        <FileSearch className="w-3.5 h-3.5" /> + Request Evidence
                      </button>
                      <button type="button" disabled={submitting} onClick={() => setPromptState({ hypothesisId: h.hypothesisId, action: "COMMENT" })} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#162236] border border-[#2d415f] hover:bg-[#1e2f4b] text-slate-200 disabled:opacity-50">
                        <MessageSquarePlus className="w-3.5 h-3.5" /> + Comment
                      </button>
                    </div>

                    {isPromptOpen && promptState?.action === "REJECT" && (
                      <InlineReasonBox title="Mandatory Justification for Rejecting Hypothesis" placeholder="State specific contradictory evidence or why this explanation fails..." submitLabel="Confirm Reject" danger submitting={submitting} onCancel={() => setPromptState(null)} onSubmit={(val) => handleReviewAction(h.hypothesisId, { action: "REJECT", reason: val })} />
                    )}
                    {isPromptOpen && promptState?.action === "REQUEST_EVIDENCE" && (
                      <InlineReasonBox title="Request Distinguishing / Missing Evidence" placeholder="Describe exact record needed (e.g., carrier tower dump, unedited log)..." submitLabel="Add Evidence Request" submitting={submitting} onCancel={() => setPromptState(null)} onSubmit={(val) => handleReviewAction(h.hypothesisId, { action: "REQUEST_EVIDENCE", requestedEvidence: val })} />
                    )}
                    {isPromptOpen && promptState?.action === "COMMENT" && (
                      <InlineReasonBox title="Add Investigator Note" placeholder="Enter audit note or verification observation..." submitLabel="Save Comment" submitting={submitting} onCancel={() => setPromptState(null)} onSubmit={(val) => handleReviewAction(h.hypothesisId, { action: "COMMENT", comment: val })} />
                    )}
                    <HumanReviewHistoryList reviews={reviews.filter((r) => r.target_id === h.hypothesisId)} label="Hypothesis Review History" />
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
};
