import React, { useEffect, useState } from "react";
import { ExternalLink, Search } from "lucide-react";
import { api } from "../api";
import {
  AIInterpretationReviewBar,
  EpistemicBadge,
  WorkspaceHeader,
} from "../components/InnovationPrimitives";
import { StatusPill } from "../components/StatusPill";
import {
  Badge,
  Button,
  EmptyState,
  InlineAlert,
  Input,
  Panel,
  ProvenanceBlock,
} from "../components/ui";
import { formatBadgeLabel, formatStructuredTimestamp } from "../formatters";
import type { AssistantQueryResponse, CaseRecord, SearchResponse } from "../types";

interface Props {
  activeCase: CaseRecord;
  onOpenEvidence: (eid: string, sourceLoc?: string) => void;
  onOpenJustification?: () => void;
}

const SAMPLE_QUESTIONS = [
  "What happened in this investigation?",
  "Which people or accounts are connected?",
  "Which events are supported by multiple evidence files?",
  "Are there conflicting timestamps?",
  "Which findings have weak evidence?",
];

export const SearchPage: React.FC<Props> = ({
  activeCase,
  onOpenEvidence,
  onOpenJustification,
}) => {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [qaAnswer, setQaAnswer] = useState<AssistantQueryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setQuery("");
    setResults(null);
    setQaAnswer(null);
    setError(null);
  }, [activeCase.case_id]);

  const runSearch = async (textToSearch: string) => {
    const q = textToSearch.trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    try {
      const [sr, qa] = await Promise.all([
        api.searchCase(activeCase.case_id, q),
        q.split(/\s+/).length >= 3
          ? api.queryAssistant(activeCase.case_id, q)
          : Promise.resolve(null),
      ]);
      setResults(sr);
      setQaAnswer(qa);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search request failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <WorkspaceHeader
        activeCase={activeCase}
        title="Search"
        subtitle="Search filenames, extracted text, timeline events, and identifiers across this case, or ask a plain question."
        rightSlot={
          onOpenJustification ? (
            <Button variant="secondary" size="sm" onClick={onOpenJustification}>
              Open justification
            </Button>
          ) : undefined
        }
      />

      {error && (
        <InlineAlert tone="contradiction" onDismiss={() => setError(null)}>
          {error}
        </InlineAlert>
      )}

      <section className="bg-surface border border-border rounded-panel p-5 space-y-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runSearch(query);
          }}
          className="flex flex-wrap items-center gap-2.5"
        >
          <div className="relative flex-1 min-w-[240px]">
            <label htmlFor="cw-case-search-input" className="sr-only">
              Search case evidence
            </label>
            <Search
              className="w-4 h-4 text-ink-secondary absolute left-3 top-3 pointer-events-none"
              aria-hidden="true"
            />
            <Input
              id="cw-case-search-input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search a phone number, name, vehicle plate, location, or question…"
              className="pl-9"
            />
          </div>
          <Button
            type="submit"
            variant="primary"
            loading={loading}
            disabled={!query.trim()}
            disabledReason="Enter a keyword or question to search."
          >
            {loading ? "Searching…" : "Search"}
          </Button>
        </form>

        <div className="flex flex-wrap items-center gap-2">
          {SAMPLE_QUESTIONS.map((sq) => (
            <Button
              key={sq}
              variant="secondary"
              size="sm"
              disabled={loading}
              onClick={() => {
                setQuery(sq);
                void runSearch(sq);
              }}
            >
              {sq}
            </Button>
          ))}
        </div>
      </section>

      {qaAnswer && (
        <section className="bg-surface border border-border rounded-panel p-5 space-y-4">
          {qaAnswer.abstained && (
            <InlineAlert tone="review" title="Abstained — insufficient supporting evidence">
              {qaAnswer.abstention_reason ||
                "Extracted records in this case do not provide enough support to answer reliably."}
            </InlineAlert>
          )}

          <ProvenanceBlock
            kind="automated"
            sourceLabel={`Local AI summary (${formatBadgeLabel(qaAnswer.mode)})`}
            meta={
              <>
                <StatusPill status={qaAnswer.abstained ? "Abstained" : "Answered"} />
                {qaAnswer.citation_validation && (
                  <Badge
                    tone={
                      qaAnswer.citation_validation.cited_ids_valid &&
                      qaAnswer.citation_validation.unsupported_claims.length === 0
                        ? "confirmed"
                        : "contradiction"
                    }
                  >
                    {qaAnswer.citation_validation.cited_ids_valid
                      ? "Citations verified"
                      : "Citation check needed"}{" "}
                    · {(qaAnswer.citation_validation.grounded_claim_ratio * 100).toFixed(0)}% grounded
                  </Badge>
                )}
              </>
            }
          >
            <div className="space-y-4 pt-1">
              <p className="text-cw-14 text-ink whitespace-pre-wrap leading-relaxed">
                {qaAnswer.ai_interpretation || qaAnswer.interpretation}
              </p>

              {qaAnswer.citation_validation &&
                qaAnswer.citation_validation.rejected_references.length > 0 && (
                  <InlineAlert tone="contradiction" title="Excluded invalid references">
                    {qaAnswer.citation_validation.rejected_references.join(", ")}
                  </InlineAlert>
                )}

              {qaAnswer.citation_validation &&
                qaAnswer.citation_validation.unsupported_claims.length > 0 && (
                  <InlineAlert tone="review" title="Claims needing verification">
                    <ul className="list-disc pl-4 space-y-0.5">
                      {qaAnswer.citation_validation.unsupported_claims
                        .slice(0, 4)
                        .map((uc, idx) => (
                          <li key={idx}>{uc}</li>
                        ))}
                    </ul>
                  </InlineAlert>
                )}

              {((qaAnswer.directly_extracted_facts?.length ?? 0) > 0 ||
                (qaAnswer.deterministic_analytical_findings?.length ?? 0) > 0 ||
                (qaAnswer.unverified_hypotheses?.length ?? 0) > 0) && (
                <div className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-border border-t border-border pt-4 text-cw-13">
                  <div className="pb-3 md:pb-0 md:pr-4 space-y-2">
                    <EpistemicBadge value="EXTRACTED_FACT" />
                    {(qaAnswer.directly_extracted_facts?.length ?? 0) > 0 ? (
                      <ul className="divide-y divide-border">
                        {qaAnswer.directly_extracted_facts!.slice(0, 6).map((f, i) => (
                          <li key={i} className="py-1.5 first:pt-0 last:pb-0 text-ink">
                            {f}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-ink-secondary">No extracted facts matched.</p>
                    )}
                  </div>

                  <div className="py-3 md:py-0 md:px-4 space-y-2">
                    <EpistemicBadge value="DETERMINISTIC_FINDING" />
                    {(qaAnswer.deterministic_analytical_findings?.length ?? 0) > 0 ? (
                      <ul className="divide-y divide-border">
                        {qaAnswer.deterministic_analytical_findings!.slice(0, 6).map((f, i) => (
                          <li key={i} className="py-1.5 first:pt-0 last:pb-0 text-ink">
                            {f}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-ink-secondary">No linked rule-based findings.</p>
                    )}
                  </div>

                  <div className="pt-3 md:pt-0 md:pl-4 space-y-2">
                    <EpistemicBadge value="UNVERIFIED_HYPOTHESIS" />
                    {(qaAnswer.unverified_hypotheses?.length ?? 0) > 0 ? (
                      <ul className="divide-y divide-border">
                        {qaAnswer.unverified_hypotheses!.slice(0, 5).map((h, i) => (
                          <li key={i} className="py-1.5 first:pt-0 last:pb-0 text-ink">
                            {h}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-ink-secondary">No open hypotheses linked.</p>
                    )}
                  </div>
                </div>
              )}

              {(qaAnswer.uncertainty_notes?.length ?? 0) > 0 && (
                <p className="text-cw-13 text-review">
                  <strong className="font-medium">Limitations:</strong>{" "}
                  {qaAnswer.uncertainty_notes!.join(" · ")}
                </p>
              )}

              {qaAnswer.citations.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-cw-13">
                  <span className="text-ink-secondary">Cited locations:</span>
                  {qaAnswer.citations.map((c, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => onOpenEvidence(c.evidence_id, c.source_location)}
                      className="font-mono text-cw-13 px-2 py-0.5 rounded-control bg-canvas hover:bg-accent-soft text-accent border border-border hover:border-accent/40 transition-colors duration-150"
                    >
                      {c.evidence_id}
                      {c.source_location ? ` (${c.source_location})` : ""}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </ProvenanceBlock>

          <AIInterpretationReviewBar
            caseId={activeCase.case_id}
            targetId={`assistant:${query.trim().toLowerCase().slice(0, 48).replace(/\s+/g, "_") || "query"}`}
          />
        </section>
      )}

      {results && (
        <div className="space-y-6">
          <p className="text-cw-14 text-ink">
            Found <strong className="font-semibold tabular-nums">{results.total_hits}</strong>{" "}
            keyword {results.total_hits === 1 ? "match" : "matches"} for{" "}
            <span className="font-medium">&ldquo;{results.query}&rdquo;</span>
          </p>

          {results.file_hits.length > 0 && (
            <Panel title={`Matching evidence files (${results.file_hits.length})`} padded={false}>
              <div className="divide-y divide-border">
                {results.file_hits.map((fh) => (
                  <div key={fh.evidence_id} className="p-5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-ink">{fh.filename}</span>
                        <span className="font-mono text-cw-13 text-ink-secondary">
                          {fh.evidence_id}
                        </span>
                        <StatusPill status={fh.status} />
                      </div>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() =>
                          onOpenEvidence(
                            fh.evidence_id,
                            fh.matches[0] ? `line ${fh.matches[0].line}` : undefined
                          )
                        }
                      >
                        Inspect
                        <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                      </Button>
                    </div>
                    {fh.matches.length > 0 && (
                      <div className="bg-canvas border border-border rounded-panel divide-y divide-border font-mono text-cw-13">
                        {fh.matches.map((m, i) => (
                          <div key={i} className="px-3 py-2 text-ink">
                            <span className="text-ink-secondary mr-2">Line {m.line}:</span>
                            <span>{m.snippet}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Panel>
          )}

          {results.event_hits.length > 0 && (
            <Panel title={`Matching timeline events (${results.event_hits.length})`} padded={false}>
              <div className="divide-y divide-border">
                {results.event_hits.map((ev) => (
                  <div
                    key={ev.event_id}
                    className="px-5 py-3.5 flex flex-wrap items-start justify-between gap-3 text-cw-13"
                  >
                    <div className="space-y-0.5 max-w-2xl">
                      <div className="font-mono text-ink-secondary">
                        {formatStructuredTimestamp(ev.timestamp)}
                      </div>
                      <p className="text-cw-14 text-ink">{ev.description}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => onOpenEvidence(ev.evidence_id, ev.source_location)}
                      className="shrink-0 font-mono text-cw-13 px-2 py-0.5 rounded-control bg-canvas hover:bg-accent-soft text-accent border border-border hover:border-accent/40 transition-colors duration-150"
                    >
                      {ev.filename || ev.evidence_id}
                      {ev.source_location ? ` (${ev.source_location})` : ""}
                    </button>
                  </div>
                ))}
              </div>
            </Panel>
          )}

          {results.total_hits === 0 && !qaAnswer?.facts.length && (
            <EmptyState
              title="No matching records"
              description={`No extracted files, events, or identifiers in ${activeCase.case_id} matched "${results.query}".`}
            />
          )}
        </div>
      )}
    </div>
  );
};
