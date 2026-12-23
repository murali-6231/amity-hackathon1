import React, { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { api } from "../api";
import {
  AIInterpretationReviewBar,
  EpistemicBadge,
  EvidenceChipList,
  WorkspaceBanners,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import { ForensicBarChart } from "../components/SvgCharts";
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  InlineAlert,
  Input,
  Panel,
  ProvenanceBlock,
} from "../components/ui";
import { formatBadgeLabel } from "../formatters";
import { TOKENS } from "../tokens";
import type { AssistantQueryResponse, CaseRecord, SearchResponse, SectionId } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
  onNavigate: (sec: SectionId) => void;
}

const PRESET_QUESTIONS = [
  "What happened in this investigation based strictly on extracted records?",
  "Are there conflicting timestamps or contradictions across files?",
  "Which findings have weak evidence or open gaps?",
  "Which events are corroborated by multiple independent evidence files?",
  "Who or what devices appear across multiple sources?",
];

export const AIInvestigationPage: React.FC<Props> = ({
  activeCase,
  onOpenEvidence,
  onNavigate,
}) => {
  const [question, setQuestion] = useState(PRESET_QUESTIONS[0]);
  const [persistDecision, setPersistDecision] = useState(false);
  const [answer, setAnswer] = useState<AssistantQueryResponse | null>(null);
  const [searchMatches, setSearchMatches] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    setAnswer(null);
    setSearchMatches(null);
    setError(null);
    setSuccess(null);
  }, [activeCase.case_id]);

  const handleSubmit = async (e?: React.FormEvent, overrideQ?: string) => {
    if (e) e.preventDefault();
    const q = (overrideQ ?? question).trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    setSuccess(null);
    try {
      const [qa, sr] = await Promise.all([
        api.queryAssistant(activeCase.case_id, q, persistDecision),
        api.searchCase(activeCase.case_id, q),
      ]);
      setAnswer(qa);
      setSearchMatches(sr);
      if (qa.approach3_justification?.persisted && qa.approach3_justification.decision_id) {
        setSuccess(
          `Saved ranking justification record ${qa.approach3_justification.decision_id}.`
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local AI query failed.");
    } finally {
      setLoading(false);
    }
  };

  const conf = answer?.confidence_assessment;
  const a3 = answer?.approach3_justification;
  const validCitations = answer?.citations || [];
  const isAbstained = Boolean(answer && (answer.abstained || conf?.abstained));

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="AI investigation"
        subtitle="Ask questions grounded in this case's extracted records and verify cited source files."
        rightSlot={
          <Button variant="secondary" size="sm" onClick={() => onNavigate("justification")}>
            Open justification
          </Button>
        }
      />

      <WorkspaceBanners
        error={error}
        success={success}
        onDismissError={() => setError(null)}
        onDismissSuccess={() => setSuccess(null)}
      />

      <section className="bg-surface border border-border rounded-panel p-5 space-y-4">
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[240px]">
              <label htmlFor="cw-ai-question" className="sr-only">
                Question about this case
              </label>
              <Search
                className="w-4 h-4 text-ink-secondary absolute left-3 top-3 pointer-events-none"
                aria-hidden="true"
              />
              <Input
                id="cw-ai-question"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question about evidence in this case…"
                className="pl-9"
              />
            </div>
            <Button
              type="submit"
              variant="primary"
              loading={loading}
              disabled={!question.trim()}
              disabledReason="Enter a question to query extracted case records."
            >
              {loading ? "Checking records…" : "Investigate"}
            </Button>
          </div>

          <Checkbox
            id="cw-ai-persist-decision"
            checked={persistDecision}
            onChange={(e) => setPersistDecision(e.target.checked)}
            label="Save linked ranking justification record"
          />
        </form>

        <div className="pt-3 border-t border-border space-y-2">
          <div className="text-cw-13 font-medium text-ink-secondary">Suggested questions</div>
          <div className="flex flex-col items-start gap-1.5">
            {PRESET_QUESTIONS.map((pq) => (
              <Button
                key={pq}
                variant="secondary"
                size="sm"
                disabled={loading}
                onClick={() => {
                  setQuestion(pq);
                  void handleSubmit(undefined, pq);
                }}
                className="h-auto py-1.5 whitespace-normal text-left justify-start"
              >
                {pq}
              </Button>
            ))}
          </div>
        </div>
      </section>

      {!answer && !loading && (
        <EmptyState
          title="Ask a question to inspect cited records"
          description="Run a question above or pick a suggested question to compare extracted facts, rule-based checks, and cited files."
        />
      )}

      {answer && (
        <div className="space-y-6">
          {isAbstained && (
            <InlineAlert tone="review" title="Abstained — insufficient supporting evidence">
              {answer.abstention_reason ||
                conf?.stance_label ||
                "Extracted records do not provide enough support to answer reliably."}
            </InlineAlert>
          )}

          {/* Clean single-line response summary strip replacing the 4 KPI boxes */}
          <div className="bg-surface border border-border rounded-panel px-5 py-3.5 flex flex-wrap items-center justify-between gap-4 text-cw-13">
            <div className="flex flex-wrap items-center gap-3">
              <StatusPill status={isAbstained ? "Abstained" : "Answered"} />
              {answer.citation_validation && (
                <Badge
                  tone={answer.citation_validation.cited_ids_valid ? "confirmed" : "contradiction"}
                >
                  {answer.citation_validation.cited_ids_valid
                    ? "Citations verified"
                    : "Citations adjusted"}{" "}
                  · {(answer.citation_validation.grounded_claim_ratio * 100).toFixed(0)}% grounded
                </Badge>
              )}
              {conf && (
                <span className="text-ink-secondary">
                  Support score:{" "}
                  <strong className="font-semibold text-ink tabular-nums">
                    {(conf.confidence_score * 100).toFixed(1)}%
                  </strong>
                  {conf.stance_label ? ` (${formatBadgeLabel(conf.stance_label)})` : ""}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3 text-ink-secondary">
              {a3 && (
                <span className="tabular-nums">
                  {a3.selected_evidence_ids?.length ?? 0} files selected,{" "}
                  {a3.total_rejected_count ?? 0} excluded
                </span>
              )}
              <span>Mode: {formatBadgeLabel(answer.mode)}</span>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
            <div className="lg:col-span-2 bg-surface border border-border rounded-panel p-5 space-y-4">
              <ProvenanceBlock
                kind="automated"
                sourceLabel="Local AI summary (read-only)"
                meta={
                  a3?.decision_id ? (
                    <span className="font-mono text-cw-13 text-ink-secondary">
                      {a3.decision_id}
                    </span>
                  ) : undefined
                }
              >
                <div className="space-y-3 pt-1">
                  <p className="text-cw-14 text-ink whitespace-pre-wrap leading-relaxed">
                    {answer.ai_interpretation}
                  </p>

                  {validCitations.length > 0 && (
                    <div className="flex flex-wrap items-center gap-2 text-cw-13">
                      <span className="text-ink-secondary">Cited files:</span>
                      <EvidenceChipList
                        ids={Array.from(new Set(validCitations.map((c) => c.evidence_id)))}
                        onOpenEvidence={(eid) => onOpenEvidence(eid)}
                      />
                    </div>
                  )}

                  {a3?.epistemic_note && (
                    <p className="text-cw-13 text-ink-secondary">{a3.epistemic_note}</p>
                  )}
                </div>
              </ProvenanceBlock>

              <AIInterpretationReviewBar
                caseId={activeCase.case_id}
                targetId={`assistant:${question.slice(0, 48)}`}
              />
            </div>

            <Panel title="Support score breakdown">
              <div className="space-y-4">
                <ForensicBarChart
                  data={Object.entries(conf?.factors || {}).map(([k, v]) => ({
                    label: formatBadgeLabel(k),
                    value: Math.round(v * 100),
                    color: k.includes("penalty") ? TOKENS.contradiction : TOKENS.accent,
                  }))}
                  unit="%"
                  emptyMessage="No factor breakdown recorded for this query."
                />
                {conf?.uncertainty_reasons && conf.uncertainty_reasons.length > 0 && (
                  <div className="pt-3 border-t border-border space-y-1.5 text-cw-13">
                    <div className="font-semibold text-review">Limitations noted</div>
                    <ul className="list-disc pl-4 space-y-1 text-ink-secondary">
                      {conf.uncertainty_reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </Panel>
          </div>

          {/* Grounded source breakdown on a single divided surface (no nested boxes inside boxes) */}
          <Panel
            title="Source records behind this response"
            description="Facts extracted directly from files are kept separate from rule-based checks and unverified hypotheses."
            padded={false}
          >
            <div className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-border text-cw-13">
              <div className="p-5 space-y-3">
                <EpistemicBadge value="EXTRACTED_FACT" />
                {(answer.directly_extracted_facts || []).length > 0 ? (
                  <ul className="divide-y divide-border">
                    {(answer.directly_extracted_facts || []).slice(0, 8).map((f, i) => (
                      <li key={i} className="py-2 first:pt-0 last:pb-0 text-ink leading-relaxed">
                        {f}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-ink-secondary">No extracted facts directly matched.</p>
                )}
              </div>

              <div className="p-5 space-y-3">
                <EpistemicBadge value="DETERMINISTIC_FINDING" />
                {(answer.deterministic_analytical_findings || []).length > 0 ? (
                  <ul className="divide-y divide-border">
                    {(answer.deterministic_analytical_findings || []).slice(0, 8).map((f, i) => (
                      <li key={i} className="py-2 first:pt-0 last:pb-0 text-ink leading-relaxed">
                        {f}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-ink-secondary">No linked rule-based findings.</p>
                )}
              </div>

              <div className="p-5 space-y-3">
                <EpistemicBadge value="UNVERIFIED_HYPOTHESIS" />
                {(answer.unverified_hypotheses || []).length > 0 ? (
                  <ul className="divide-y divide-border">
                    {(answer.unverified_hypotheses || []).slice(0, 8).map((h, i) => (
                      <li key={i} className="py-2 first:pt-0 last:pb-0 text-ink leading-relaxed">
                        {h}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-ink-secondary">No open hypotheses linked.</p>
                )}
              </div>
            </div>
          </Panel>

          {searchMatches && searchMatches.file_hits.length > 0 && (
            <Panel
              title={`Matching file excerpts (${searchMatches.file_hits.length})`}
              padded={false}
            >
              <div className="divide-y divide-border">
                {searchMatches.file_hits.slice(0, 6).map((m) => (
                  <button
                    key={m.evidence_id}
                    type="button"
                    onClick={() =>
                      onOpenEvidence(
                        m.evidence_id,
                        m.matches[0] ? `line ${m.matches[0].line}` : undefined
                      )
                    }
                    className="w-full px-5 py-3.5 hover:bg-canvas text-left space-y-1 transition-colors duration-150"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-cw-13">
                      <span className="font-medium text-ink">{m.filename}</span>
                      <span className="font-mono text-accent">{m.evidence_id}</span>
                    </div>
                    <p className="text-cw-13 text-ink-secondary line-clamp-2">
                      {m.matches[0]?.snippet || m.summary}
                    </p>
                  </button>
                ))}
              </div>
            </Panel>
          )}
        </div>
      )}
    </div>
  );
};
