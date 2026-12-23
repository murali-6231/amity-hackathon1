import React, { useCallback, useEffect, useState } from "react";
import { FlaskConical, Play, ShieldAlert } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  EpistemicBadge,
  LoadingCard,
  WorkspaceAIInsightPanel,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import type { CaseRecord, V1CaseOverview, V1SimulationRun, V1SimulationScenario } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string) => void;
}

export const CrashTestPage: React.FC<Props> = ({ activeCase, onOpenEvidence }) => {
  const [scenarios, setScenarios] = useState<V1SimulationScenario[]>([]);
  const [simulations, setSimulations] = useState<V1SimulationRun[]>([]);
  const [overview, setOverview] = useState<V1CaseOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [selectedEvidenceId, setSelectedEvidenceId] = useState("");
  const [selectedEventId, setSelectedEventId] = useState("");
  const [deltaMinutes, setDeltaMinutes] = useState(60);
  const [deltaError, setDeltaError] = useState<string | null>(null);
  const [selectedEntityId, setSelectedEntityId] = useState("");
  const [evidenceList, setEvidenceList] = useState<Array<{ evidence_id: string; original_filename: string }>>([]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [scens, sims, ov, evs] = await Promise.all([
        api.getV1SimulationScenarios(activeCase.case_id),
        api.getV1Simulations(activeCase.case_id),
        api.getV1Overview(activeCase.case_id),
        api.listEvidence(activeCase.case_id),
      ]);
      setScenarios(scens);
      setSimulations(sims);
      setOverview(ov);
      setEvidenceList(evs);
      if (evs.length > 0) setSelectedEvidenceId((prev) => (prev && evs.some((e) => e.evidence_id === prev) ? prev : evs[0].evidence_id));
      if (ov.timeline.length > 0) setSelectedEventId((prev) => (prev && ov.timeline.some((t) => t.eventId === prev) ? prev : ov.timeline[0].eventId));
      if (ov.entities.length > 0) setSelectedEntityId((prev) => (prev && ov.entities.some((en) => en.entityId === prev) ? prev : ov.entities[0].entityId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Crash Test workspace.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setSuccess(null);
    setDeltaError(null);
    load();
  }, [load]);

  const validateDelta = (val: number): string | null => {
    if (!Number.isFinite(val) || !Number.isInteger(val)) return "Delta must be a whole number of minutes.";
    if (val < -10080 || val > 10080) return "Timestamp shift must be between -10080 and +10080 minutes (±7 days).";
    return null;
  };

  const executeSimulation = async (simulationType: string, config: Record<string, unknown>, label: string) => {
    setRunning(true);
    setError(null);
    setSuccess(null);
    try {
      const sim = await api.runV1Simulation(activeCase.case_id, { simulationType, config });
      setSuccess(`Completed isolated '${label}' (${sim.simulationId}). Original evidence and database findings remain untouched.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Crash Test simulation failed.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-5">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Investigation Crash Test Lab"
        subtitle="Isolated counterfactual stress-testing across four modes using disposable in-memory SQLite snapshots."
        onRefresh={load}
        loading={loading}
      />

      <div className="p-4 rounded-xl bg-fuchsia-950/25 border border-fuchsia-500/40 text-xs text-fuchsia-100 flex items-start gap-2.5">
        <ShieldAlert className="w-5 h-5 shrink-0 text-fuchsia-300" />
        <div>
          <b>NON-EVIDENTIARY SIMULATION WARNING:</b> Outputs below are <code className="text-fuchsia-200">SIMULATED_OUTCOME</code> computed on disposable temporary copies. They are <b>NOT forensic evidence</b>, <b>never prove any hypothesis true</b>, and <b>never modify original evidence files or investigation findings</b>.
        </div>
      </div>

      <WorkspaceBanners error={error} success={success} onDismissError={() => setError(null)} onDismissSuccess={() => setSuccess(null)} />

      <WorkspaceAIInsightPanel caseId={activeCase.case_id} workspace="crash_test" simulationId={simulations[0]?.simulationId} title="Crash Test Lab — Non-Evidentiary AI Interpretation" onOpenEvidence={onOpenEvidence} />

      {loading && !overview ? (
        <LoadingCard message="Preparing isolated simulation environment..." />
      ) : (
        <>
          {scenarios.length > 0 && (
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
              <div className="text-sm font-semibold text-slate-100">Case-Derived Preset Stress Tests</div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {scenarios.map((s) => (
                  <button
                    key={s.scenarioId}
                    type="button"
                    disabled={running}
                    onClick={() => executeSimulation(s.simulationType, s.config, s.title)}
                    className="p-3 rounded-xl border border-[#1f2f47] bg-[#0c1320] hover:bg-[#162236] hover:border-cyan-500/40 text-left transition disabled:opacity-50"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-100">{s.title}</span>
                      <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-fuchsia-500/15 border border-fuchsia-500/35 text-fuchsia-200">{s.simulationType}</span>
                    </div>
                    <p className="text-[11px] text-slate-400 mt-1">{s.description}</p>
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-3">
              <div className="text-sm font-semibold text-slate-100">1. Source-Removal Simulation</div>
              <p className="text-xs text-slate-400">Temporarily drop an evidence file inside the snapshot to identify single-source dependencies.</p>
              <select aria-label="Select evidence to remove in simulation" value={selectedEvidenceId} onChange={(e) => setSelectedEvidenceId(e.target.value)} className="w-full px-3 py-2 text-xs cw-input-dark">
                {evidenceList.map((ef) => (
                  <option key={ef.evidence_id} value={ef.evidence_id}>{ef.evidence_id} — {ef.original_filename}</option>
                ))}
              </select>
              <div className="flex flex-wrap gap-2">
                <button type="button" disabled={running || !selectedEvidenceId} onClick={() => executeSimulation("SOURCE_REMOVAL", { removedEvidenceIds: [selectedEvidenceId] }, `Source Removal (${selectedEvidenceId})`)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
                  <Play className="w-3.5 h-3.5" /> Run Source Removal
                </button>
                {selectedEvidenceId && (
                  <button type="button" onClick={() => onOpenEvidence(selectedEvidenceId)} className="px-3 py-1.5 rounded-lg text-xs font-medium border border-[#2d415f] bg-[#162236] hover:bg-[#1e2f4b] text-slate-200">
                    Inspect Original
                  </button>
                )}
              </div>
            </div>

            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-3">
              <div className="text-sm font-semibold text-slate-100">2. Timestamp Uncertainty Simulation</div>
              <p className="text-xs text-slate-400">Apply a bounded clock shift (minutes) to an event inside the isolated snapshot.</p>
              <div className="grid grid-cols-3 gap-2">
                <select aria-label="Select timeline event for timestamp uncertainty" value={selectedEventId} onChange={(e) => setSelectedEventId(e.target.value)} className="col-span-2 px-3 py-2 text-xs cw-input-dark">
                  {(overview?.timeline || []).map((t) => (
                    <option key={t.eventId} value={t.eventId}>{t.eventId} — {t.title}</option>
                  ))}
                </select>
                <input
                  aria-label="Timestamp delta minutes"
                  type="number"
                  min={-10080}
                  max={10080}
                  step={1}
                  value={deltaMinutes}
                  onChange={(e) => {
                    const next = Number(e.target.value);
                    setDeltaMinutes(next);
                    setDeltaError(e.target.value.trim() === "" ? "Enter a value between -10080 and +10080." : validateDelta(next));
                  }}
                  className={`px-3 py-2 text-xs cw-input-dark ${deltaError ? "border-rose-500 text-rose-200" : ""}`}
                  placeholder="Min"
                />
              </div>
              <div className="text-[11px] text-slate-400">Allowed range: <code>-10080</code> to <code>+10080</code> minutes (±7 days).</div>
              {deltaError && <div className="text-[11px] font-medium text-rose-300">{deltaError}</div>}
              <button
                type="button"
                disabled={running || !selectedEventId || Boolean(deltaError)}
                onClick={() => {
                  const errMsg = validateDelta(deltaMinutes);
                  if (errMsg) { setDeltaError(errMsg); setError(errMsg); return; }
                  setDeltaError(null);
                  executeSimulation("TIMESTAMP_UNCERTAINTY", { eventAdjustments: [{ eventId: selectedEventId, deltaMinutes, boundNote: "UI bounded shift" }] }, `Timestamp Shift (${selectedEventId}: ${deltaMinutes}m)`);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" /> Run Timestamp Uncertainty
              </button>
            </div>

            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-3">
              <div className="text-sm font-semibold text-slate-100">3. Identity Uncertainty Simulation</div>
              <p className="text-xs text-slate-400">Sever/mark an entity link uncertain inside the snapshot to check graph &amp; finding resilience.</p>
              <select aria-label="Select entity for identity uncertainty" value={selectedEntityId} onChange={(e) => setSelectedEntityId(e.target.value)} className="w-full px-3 py-2 text-xs cw-input-dark">
                {(overview?.entities || []).map((ent) => (
                  <option key={ent.entityId} value={ent.entityId}>{ent.entityId} — {ent.label}</option>
                ))}
              </select>
              <button type="button" disabled={running || !selectedEntityId} onClick={() => executeSimulation("IDENTITY_UNCERTAINTY", { unknownEntityIds: [selectedEntityId] }, `Identity Uncertainty (${selectedEntityId})`)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
                <Play className="w-3.5 h-3.5" /> Run Identity Uncertainty
              </button>
            </div>

            <div className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-4 space-y-3 flex flex-col justify-between">
              <div className="space-y-1">
                <div className="text-sm font-semibold text-slate-100">4. Alternative Hypothesis Comparison</div>
                <p className="text-xs text-slate-400">Stress-test marginal evidence reliance across all competing hypotheses simultaneously without declaring a winner.</p>
              </div>
              <div>
                <button type="button" disabled={running} onClick={() => executeSimulation("ALTERNATIVE_HYPOTHESIS_COMPARISON", {}, "Alternative Hypothesis Comparison")} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
                  <FlaskConical className="w-3.5 h-3.5" /> Run Hypothesis Comparison
                </button>
              </div>
            </div>
          </div>

          <div className="space-y-3">
            <h2 className="text-sm font-bold text-slate-100">Simulation History ({simulations.length})</h2>
            {simulations.length === 0 ? (
              <EmptyCard title="No Simulations Executed Yet" detail="Run a preset or custom Crash Test mode above to inspect finding sensitivity inside an isolated snapshot." />
            ) : (
              simulations.map((sim) => (
                <div key={sim.simulationId} className="bg-[#101929] rounded-2xl border border-[#1f2f47] p-5 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <EpistemicBadge value={sim.epistemicClass} />
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-[#090f1a] border border-[#2d415f] text-slate-300">{sim.simulationType}</span>
                        <span className="font-mono text-[11px] text-slate-400">{sim.reproducibilityHash}</span>
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-teal-500/15 text-teal-200 border border-teal-500/35">
                          Isolated: {String(sim.isIsolated)} · Original Modified: {String(sim.originalStateModified)}
                        </span>
                      </div>
                      <h3 className="text-sm font-bold text-slate-100">{sim.title}</h3>
                    </div>
                    <span className="text-[11px] text-slate-400">{sim.createdAt}</span>
                  </div>

                  <p className="text-xs text-fuchsia-200 bg-fuchsia-950/30 border border-fuchsia-500/35 rounded-lg p-2.5">{sim.disclaimer}</p>

                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                    <div className="p-2.5 rounded-lg bg-[#0c1320] border border-[#1f2f47]">
                      <div className="text-slate-400">Findings Disappeared</div>
                      <div className="text-lg font-bold font-mono text-rose-300">{sim.results.disappearedFindings.length}</div>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#0c1320] border border-[#1f2f47]">
                      <div className="text-slate-400">Findings Surviving</div>
                      <div className="text-lg font-bold font-mono text-teal-300">{sim.results.survivingFindings.length}</div>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#0c1320] border border-[#1f2f47]">
                      <div className="text-slate-400">Hypotheses Weakened</div>
                      <div className="text-lg font-bold font-mono text-amber-300">{sim.results.robustnessMetrics.hypotheses_weakened_count ?? 0}</div>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#0c1320] border border-[#1f2f47]">
                      <div className="text-slate-400">Source Change Rate</div>
                      <div className="text-lg font-bold font-mono text-slate-100">{sim.results.robustnessMetrics.source_removal_change_rate ?? 0}</div>
                    </div>
                  </div>

                  {sim.results.disappearedFindings.length > 0 && (
                    <div className="text-xs">
                      <div className="font-semibold text-rose-300 mb-1">Disappeared Findings in Snapshot:</div>
                      <ul className="list-disc pl-4 text-slate-300 space-y-0.5">
                        {sim.results.disappearedFindings.slice(0, 8).map((df, i) => <li key={i}>{df.statement}</li>)}
                      </ul>
                    </div>
                  )}

                  {sim.results.affectedHypotheses.length > 0 && (
                    <div className="text-xs">
                      <div className="font-semibold text-slate-300 mb-1">Hypothesis Sensitivity (Simulation Only):</div>
                      <div className="space-y-1">
                        {sim.results.affectedHypotheses.map((hi) => (
                          <div key={hi.hypothesis_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 rounded-lg bg-[#0c1320] border border-[#1f2f47]">
                            <span className="font-medium text-slate-100">{hi.hypothesis_id}: {hi.title}</span>
                            <span className="font-mono text-[11px] text-slate-300">
                              {hi.baseline_confidence.toFixed(2)} → {hi.simulated_confidence.toFixed(2)} ({hi.delta >= 0 ? "+" : ""}{hi.delta.toFixed(2)}) · {hi.impact_label}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {sim.results.reorderedEvents && sim.results.reorderedEvents.length > 0 && (
                    <div className="text-xs">
                      <div className="font-semibold text-slate-300 mb-1">Timeline Rank Shifts ({sim.results.reorderedEvents.length} reordered):</div>
                      <div className="space-y-1">
                        {sim.results.reorderedEvents.slice(0, 6).map((re) => (
                          <div key={re.eventId} className="px-3 py-1.5 rounded-lg bg-amber-950/25 border border-amber-500/35 flex items-center justify-between gap-2 text-amber-100">
                            <span><code>{re.eventId}</code> {re.title}</span>
                            <span className="font-mono text-[11px]">Rank #{re.originalRank} → #{re.simulatedRank}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );
};
