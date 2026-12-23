import React, { useCallback, useEffect, useState } from "react";
import { Play } from "lucide-react";
import { api } from "../api";
import {
  EmptyCard,
  LoadingCard,
  WorkspaceAIInsightPanel,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import {
  Badge,
  Button,
  Field,
  InlineAlert,
  Input,
  Panel,
  ProvenanceBlock,
  Select,
} from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type {
  CaseRecord,
  V1CaseOverview,
  V1SimulationRun,
  V1SimulationScenario,
} from "../types";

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
  const [evidenceList, setEvidenceList] = useState<
    Array<{ evidence_id: string; original_filename: string }>
  >([]);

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
      if (evs.length > 0) {
        setSelectedEvidenceId((prev) =>
          prev && evs.some((e) => e.evidence_id === prev) ? prev : evs[0].evidence_id
        );
      }
      if (ov.timeline.length > 0) {
        setSelectedEventId((prev) =>
          prev && ov.timeline.some((t) => t.eventId === prev) ? prev : ov.timeline[0].eventId
        );
      }
      if (ov.entities.length > 0) {
        setSelectedEntityId((prev) =>
          prev && ov.entities.some((en) => en.entityId === prev) ? prev : ov.entities[0].entityId
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load simulations.");
    } finally {
      setLoading(false);
    }
  }, [activeCase.case_id]);

  useEffect(() => {
    setSuccess(null);
    setDeltaError(null);
    void load();
  }, [load]);

  const validateDelta = (val: number): string | null => {
    if (!Number.isFinite(val) || !Number.isInteger(val)) {
      return "Enter a whole number of minutes.";
    }
    if (val < -10080 || val > 10080) {
      return "Shift must be between -10080 and +10080 minutes (±7 days).";
    }
    return null;
  };

  const executeSimulation = async (
    simulationType: string,
    config: Record<string, unknown>,
    label: string
  ) => {
    setRunning(true);
    setError(null);
    setSuccess(null);
    try {
      const sim = await api.runV1Simulation(activeCase.case_id, { simulationType, config });
      setSuccess(
        `Completed isolated check "${label}" (${sim.simulationId}). Sealed files and case records were not modified.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Simulation check failed.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Simulations"
        subtitle="Run isolated what-if checks on temporary snapshots without changing case files or saved findings."
        onRefresh={() => void load()}
        loading={loading}
      />

      <InlineAlert tone="review" title="Simulations are not forensic evidence">
        All checks run on disposable temporary snapshots. Results test how findings depend on individual sources or timestamps and never prove a hypothesis or alter case records.
      </InlineAlert>

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      <WorkspaceAIInsightPanel
        caseId={activeCase.case_id}
        workspace="crash_test"
        simulationId={simulations[0]?.simulationId}
        title="Simulation summary"
        onOpenEvidence={onOpenEvidence}
      />

      {loading && !overview ? (
        <LoadingCard message="Preparing isolated simulation controls…" />
      ) : (
        <div className="space-y-6">
          {scenarios.length > 0 && (
            <Panel
              title="Suggested what-if checks"
              description="Generated from this case's current files, events, and findings."
              padded={false}
            >
              <div className="divide-y divide-border">
                {scenarios.map((s) => (
                  <div
                    key={s.scenarioId}
                    className="p-4 flex flex-wrap items-center justify-between gap-4"
                  >
                    <div className="space-y-1 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-ink">{s.title}</span>
                        <Badge tone="review" dashed>
                          {formatBadgeLabel(s.simulationType)}
                        </Badge>
                      </div>
                      <p className="text-cw-13 text-ink-secondary">{s.description}</p>
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={running}
                      onClick={() => void executeSimulation(s.simulationType, s.config, s.title)}
                    >
                      <Play className="w-3.5 h-3.5" aria-hidden="true" />
                      Run check
                    </Button>
                  </div>
                ))}
              </div>
            </Panel>
          )}

          <Panel
            title="Custom what-if checks"
            description="Test one variable at a time inside an isolated snapshot."
            padded={false}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-x divide-border">
              <div className="p-5 space-y-3">
                <div className="space-y-0.5">
                  <h3 className="text-cw-14 font-semibold text-ink">Withhold one source file</h3>
                  <p className="text-cw-13 text-ink-secondary">
                    Check which findings disappear when a single file is excluded.
                  </p>
                </div>
                <Field id="cw-sim-source" label="Source file">
                  <Select
                    id="cw-sim-source"
                    value={selectedEvidenceId}
                    onChange={(e) => setSelectedEvidenceId(e.target.value)}
                    className="h-9 text-cw-13"
                  >
                    {evidenceList.map((ef) => (
                      <option key={ef.evidence_id} value={ef.evidence_id}>
                        {ef.evidence_id} — {ef.original_filename}
                      </option>
                    ))}
                  </Select>
                </Field>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={running || !selectedEvidenceId}
                    onClick={() =>
                      void executeSimulation(
                        "SOURCE_REMOVAL",
                        { removedEvidenceIds: [selectedEvidenceId] },
                        `Source removal (${selectedEvidenceId})`
                      )
                    }
                  >
                    <Play className="w-3.5 h-3.5" aria-hidden="true" />
                    Run source check
                  </Button>
                  {selectedEvidenceId && (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => onOpenEvidence(selectedEvidenceId)}
                    >
                      Inspect file
                    </Button>
                  )}
                </div>
              </div>

              <div className="p-5 space-y-3">
                <div className="space-y-0.5">
                  <h3 className="text-cw-14 font-semibold text-ink">Shift one event timestamp</h3>
                  <p className="text-cw-13 text-ink-secondary">
                    Test clock drift between -10080 and +10080 minutes (±7 days).
                  </p>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <Field
                    id="cw-sim-event"
                    label="Timeline event"
                    className="sm:col-span-2"
                  >
                    <Select
                      id="cw-sim-event"
                      value={selectedEventId}
                      onChange={(e) => setSelectedEventId(e.target.value)}
                      className="h-9 text-cw-13"
                    >
                      {(overview?.timeline || []).map((t) => (
                        <option key={t.eventId} value={t.eventId}>
                          {t.eventId} — {t.title}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field id="cw-sim-delta" label="Minutes" error={deltaError}>
                    <Input
                      id="cw-sim-delta"
                      type="number"
                      min={-10080}
                      max={10080}
                      step={1}
                      invalid={Boolean(deltaError)}
                      value={deltaMinutes}
                      onChange={(e) => {
                        const next = Number(e.target.value);
                        setDeltaMinutes(next);
                        setDeltaError(
                          e.target.value.trim() === ""
                            ? "Enter a value between -10080 and +10080."
                            : validateDelta(next)
                        );
                      }}
                      className="h-9 text-cw-13"
                    />
                  </Field>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={running || !selectedEventId || Boolean(deltaError)}
                  onClick={() => {
                    const errMsg = validateDelta(deltaMinutes);
                    if (errMsg) {
                      setDeltaError(errMsg);
                      setError(errMsg);
                      return;
                    }
                    setDeltaError(null);
                    void executeSimulation(
                      "TIMESTAMP_UNCERTAINTY",
                      {
                        eventAdjustments: [
                          {
                            eventId: selectedEventId,
                            deltaMinutes,
                            boundNote: "UI bounded shift",
                          },
                        ],
                      },
                      `Timestamp shift (${selectedEventId}: ${deltaMinutes}m)`
                    );
                  }}
                >
                  <Play className="w-3.5 h-3.5" aria-hidden="true" />
                  Run timestamp shift
                </Button>
              </div>

              <div className="p-5 space-y-3">
                <div className="space-y-0.5">
                  <h3 className="text-cw-14 font-semibold text-ink">Mark one identifier uncertain</h3>
                  <p className="text-cw-13 text-ink-secondary">
                    Test how links and findings behave if an entity attribution does not hold.
                  </p>
                </div>
                <Field id="cw-sim-entity" label="Entity or identifier">
                  <Select
                    id="cw-sim-entity"
                    value={selectedEntityId}
                    onChange={(e) => setSelectedEntityId(e.target.value)}
                    className="h-9 text-cw-13"
                  >
                    {(overview?.entities || []).map((ent) => (
                      <option key={ent.entityId} value={ent.entityId}>
                        {ent.entityId} — {ent.label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={running || !selectedEntityId}
                  onClick={() =>
                    void executeSimulation(
                      "IDENTITY_UNCERTAINTY",
                      { unknownEntityIds: [selectedEntityId] },
                      `Identity uncertainty (${selectedEntityId})`
                    )
                  }
                >
                  <Play className="w-3.5 h-3.5" aria-hidden="true" />
                  Run identity check
                </Button>
              </div>

              <div className="p-5 space-y-3 flex flex-col justify-between">
                <div className="space-y-0.5">
                  <h3 className="text-cw-14 font-semibold text-ink">
                    Compare marginal hypothesis reliance
                  </h3>
                  <p className="text-cw-13 text-ink-secondary">
                    Evaluate how sensitive all competing hypotheses are to marginal files without picking a winner.
                  </p>
                </div>
                <div>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={running}
                    onClick={() =>
                      void executeSimulation(
                        "ALTERNATIVE_HYPOTHESIS_COMPARISON",
                        {},
                        "Alternative hypothesis comparison"
                      )
                    }
                  >
                    <Play className="w-3.5 h-3.5" aria-hidden="true" />
                    Run hypothesis sensitivity
                  </Button>
                </div>
              </div>
            </div>
          </Panel>

          <section className="space-y-3">
            <h2 className="text-cw-16 font-semibold text-ink">
              Simulation runs ({simulations.length})
            </h2>

            {simulations.length === 0 ? (
              <EmptyCard
                title="No simulations run yet"
                detail="Run one of the suggested or custom checks above to see how findings and hypotheses respond inside a temporary snapshot."
              />
            ) : (
              <div className="space-y-4">
                {simulations.map((sim) => (
                  <article
                    key={sim.simulationId}
                    className="bg-surface rounded-panel border border-border p-5 space-y-4"
                  >
                    <ProvenanceBlock
                      kind="simulated"
                      meta={
                        <span className="font-mono text-cw-13 text-ink-secondary">
                          {sim.simulationId} · {formatStructuredTimestamp(sim.createdAt)}
                        </span>
                      }
                    >
                      <div className="space-y-2.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone="review" dashed>
                            {formatBadgeLabel(sim.simulationType)}
                          </Badge>
                          <Badge tone="confirmed">
                            Case records unchanged
                          </Badge>
                        </div>

                        <h3 className="text-cw-16 font-semibold text-ink">{sim.title}</h3>
                        <p className="text-cw-13 text-ink-secondary">{sim.disclaimer}</p>

                        <p className="text-cw-13 text-ink pt-1">
                          <strong className="font-semibold text-contradiction tabular-nums">
                            {sim.results.disappearedFindings.length}
                          </strong>{" "}
                          findings dropped ·{" "}
                          <strong className="font-semibold text-confirmed tabular-nums">
                            {sim.results.survivingFindings.length}
                          </strong>{" "}
                          findings unchanged ·{" "}
                          <strong className="font-semibold text-review tabular-nums">
                            {sim.results.robustnessMetrics.hypotheses_weakened_count ?? 0}
                          </strong>{" "}
                          hypotheses weakened
                        </p>
                      </div>
                    </ProvenanceBlock>

                    {sim.results.disappearedFindings.length > 0 && (
                      <div className="pt-3 border-t border-border space-y-1.5 text-cw-13">
                        <div className="font-semibold text-ink">
                          Findings dropped in this snapshot
                        </div>
                        <ul className="list-disc pl-4 space-y-0.5 text-ink-secondary">
                          {sim.results.disappearedFindings.slice(0, 8).map((df, i) => (
                            <li key={i}>{df.statement}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {sim.results.affectedHypotheses.length > 0 && (
                      <div className="pt-3 border-t border-border space-y-2 text-cw-13">
                        <div className="font-semibold text-ink">Hypothesis coverage shifts</div>
                        <div className="divide-y divide-border border border-border rounded-panel bg-canvas">
                          {sim.results.affectedHypotheses.map((hi) => (
                            <div
                              key={hi.hypothesis_id}
                              className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2"
                            >
                              <span className="font-medium text-ink">
                                <span className="font-mono text-ink-secondary mr-1.5">
                                  {hi.hypothesis_id}
                                </span>
                                {hi.title}
                              </span>
                              <span className="text-ink-secondary tabular-nums">
                                {hi.baseline_confidence.toFixed(2)} →{" "}
                                {hi.simulated_confidence.toFixed(2)} ({hi.delta >= 0 ? "+" : ""}
                                {hi.delta.toFixed(2)}) · {formatBadgeLabel(hi.impact_label)}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {sim.results.reorderedEvents && sim.results.reorderedEvents.length > 0 && (
                      <div className="pt-3 border-t border-border space-y-2 text-cw-13">
                        <div className="font-semibold text-ink">
                          Timeline order shifts ({sim.results.reorderedEvents.length})
                        </div>
                        <div className="divide-y divide-border border border-border rounded-panel bg-canvas">
                          {sim.results.reorderedEvents.slice(0, 6).map((re) => (
                            <div
                              key={re.eventId}
                              className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2"
                            >
                              <span className="text-ink">
                                <span className="font-mono text-ink-secondary mr-1.5">
                                  {re.eventId}
                                </span>
                                {re.title}
                              </span>
                              <span className="font-mono text-ink-secondary tabular-nums">
                                Position #{re.originalRank} → #{re.simulatedRank}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </article>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
};
