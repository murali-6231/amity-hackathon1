import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  Clock,
  Database,
  FileText,
  FolderKanban,
  HardDrive,
  LayoutDashboard,
  Loader2,
  Menu,
  Network,
  ScrollText,
  Search,
  Settings,
  Users,
  X,
} from "lucide-react";
import { api } from "./api";
import { CaseweaveMark } from "./components/CaseweaveMark";
import { CreateCaseModal } from "./components/CreateCaseModal";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvidenceInspectorModal } from "./components/EvidenceInspectorModal";
import { SystemStatusPage } from "./components/SystemStatusPage";
import { WorkspaceOverview } from "./components/WorkspaceOverview";
import { Button, ConfirmDialog, InlineAlert, PageSubNavContext, ProgressBar, type ProgressStep } from "./components/ui";
import {
  ALL_NAV_SECTION_IDS,
  GLOBAL_SECTIONS,
  getParentNavId,
  getSubNavForSection,
  type NavSectionId,
  type ParentNavId,
} from "./navigation";
import { OverviewPage } from "./pages/OverviewPage";
import type { CaseRecord, CaseSummary, EvidenceItem, HealthInfo, SectionId } from "./types";

const AdaptiveReasoningPage = lazy(() => import("./pages/AdaptiveReasoningPage").then((m) => ({ default: m.AdaptiveReasoningPage })));
const AIInvestigationPage = lazy(() => import("./pages/AIInvestigationPage").then((m) => ({ default: m.AIInvestigationPage })));
const AnomaliesPage = lazy(() => import("./pages/AnomaliesPage").then((m) => ({ default: m.AnomaliesPage })));
const AuditTrailPage = lazy(() => import("./pages/AuditTrailPage").then((m) => ({ default: m.AuditTrailPage })));
const CaseDisambiguationPage = lazy(() => import("./pages/CaseDisambiguationPage").then((m) => ({ default: m.CaseDisambiguationPage })));
const CaseManagementPage = lazy(() => import("./pages/CaseManagementPage").then((m) => ({ default: m.CaseManagementPage })));
const ConnectionsPage = lazy(() => import("./pages/ConnectionsPage").then((m) => ({ default: m.ConnectionsPage })));
const ContradictionsPage = lazy(() => import("./pages/ContradictionsPage").then((m) => ({ default: m.ContradictionsPage })));
const CrashTestPage = lazy(() => import("./pages/CrashTestPage").then((m) => ({ default: m.CrashTestPage })));
const DatasetsPage = lazy(() => import("./pages/DatasetsPage").then((m) => ({ default: m.DatasetsPage })));
const DevilsAdvocatePage = lazy(() => import("./pages/DevilsAdvocatePage").then((m) => ({ default: m.DevilsAdvocatePage })));
const EvidenceFilesPage = lazy(() => import("./pages/EvidenceFilesPage").then((m) => ({ default: m.EvidenceFilesPage })));
const EvidenceJustificationPage = lazy(() => import("./pages/EvidenceJustificationPage").then((m) => ({ default: m.EvidenceJustificationPage })));
const EvidenceShadowPage = lazy(() => import("./pages/EvidenceShadowPage").then((m) => ({ default: m.EvidenceShadowPage })));
const FeedbackValidationPage = lazy(() => import("./pages/FeedbackValidationPage").then((m) => ({ default: m.FeedbackValidationPage })));
const HypothesisArenaPage = lazy(() => import("./pages/HypothesisArenaPage").then((m) => ({ default: m.HypothesisArenaPage })));
const IntelligenceDashboardPage = lazy(() => import("./pages/IntelligenceDashboardPage").then((m) => ({ default: m.IntelligenceDashboardPage })));
const InvestigatorFeedbackPage = lazy(() => import("./pages/InvestigatorFeedbackPage").then((m) => ({ default: m.InvestigatorFeedbackPage })));
const LearningAdminPage = lazy(() => import("./pages/LearningAdminPage").then((m) => ({ default: m.LearningAdminPage })));
const PeopleEntitiesPage = lazy(() => import("./pages/PeopleEntitiesPage").then((m) => ({ default: m.PeopleEntitiesPage })));
const ProcessingCentrePage = lazy(() => import("./pages/ProcessingCentrePage").then((m) => ({ default: m.ProcessingCentrePage })));
const ReportsPage = lazy(() => import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const RobustnessPage = lazy(() => import("./pages/RobustnessPage").then((m) => ({ default: m.RobustnessPage })));
const SearchPage = lazy(() => import("./pages/SearchPage").then((m) => ({ default: m.SearchPage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const SovereignAIPage = lazy(() => import("./pages/SovereignAIPage").then((m) => ({ default: m.SovereignAIPage })));
const TimelinePage = lazy(() => import("./pages/TimelinePage").then((m) => ({ default: m.TimelinePage })));

interface NavLinkDef {
  id: ParentNavId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const TOP_NAV_ITEMS: NavLinkDef[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "cases", label: "Cases", icon: FolderKanban },
];

const CASE_NAV_ITEMS: NavLinkDef[] = [
  { id: "evidence", label: "Evidence", icon: HardDrive },
  { id: "processing", label: "Processing", icon: Activity },
  { id: "timeline", label: "Timeline", icon: Clock },
  { id: "entities", label: "People", icon: Users },
  { id: "connections", label: "Connections", icon: Network },
  { id: "anomalies", label: "Anomalies", icon: AlertTriangle },
  { id: "ai-investigation", label: "AI investigation", icon: Bot },
  { id: "search", label: "Search", icon: Search },
  { id: "reports", label: "Reports", icon: FileText },
];

const BOTTOM_NAV_ITEMS: NavLinkDef[] = [
  { id: "audit", label: "Audit trail", icon: ScrollText },
  { id: "datasets", label: "Dataset library", icon: Database },
  { id: "system-status", label: "System status", icon: Settings },
];

function readSessionValue(key: string): string | null {
  try {
    return typeof window !== "undefined" ? window.sessionStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

export function App() {
  const [cases, setCases] = useState<CaseRecord[]>([]);
  const [casesLoading, setCasesLoading] = useState(true);
  const [activeCaseId, setActiveCaseId] = useState<string | null>(() => readSessionValue("caseweave_v2_active_case_id"));
  const [section, setSection] = useState<NavSectionId>(() => {
    const saved = readSessionValue("caseweave_v2_section");
    return saved && ALL_NAV_SECTION_IDS.has(saved) ? (saved as NavSectionId) : "overview";
  });
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [summary, setSummary] = useState<CaseSummary | null>(null);
  const [evidence, setEvidence] = useState<EvidenceItem[]>([]);
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [deletingCase, setDeletingCase] = useState(false);
  const [inspectId, setInspectId] = useState<string | null>(null);
  const [inspectLoc, setInspectLoc] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [seedingDemo, setSeedingDemo] = useState(false);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [reportNotice, setReportNotice] = useState<string | null>(null);
  const [appError, setAppError] = useState<string | null>(null);
  const [hasReports, setHasReports] = useState(false);

  useEffect(() => {
    try {
      if (typeof window === "undefined") return;
      if (activeCaseId) window.sessionStorage.setItem("caseweave_v2_active_case_id", activeCaseId);
      else window.sessionStorage.removeItem("caseweave_v2_active_case_id");
    } catch {
      /* ignore storage errors */
    }
  }, [activeCaseId]);

  useEffect(() => {
    try {
      if (typeof window !== "undefined") window.sessionStorage.setItem("caseweave_v2_section", section);
    } catch {
      /* ignore storage errors */
    }
  }, [section]);

  const casesSeqRef = useRef(0);
  const refreshSeqRef = useRef(0);
  const activeCaseIdRef = useRef<string | null>(activeCaseId);
  activeCaseIdRef.current = activeCaseId;
  const latestEvidenceRef = useRef<EvidenceItem[]>(evidence);
  latestEvidenceRef.current = evidence;

  const loadCases = useCallback(async () => {
    const seq = ++casesSeqRef.current;
    try {
      const list = await api.listCases();
      if (seq !== casesSeqRef.current) return;
      setCases(list);
      // Preserve null when no case is saved; clear only if saved case no longer exists.
      setActiveCaseId((prev) => (prev && list.some((c) => c.case_id === prev) ? prev : null));
    } catch {
      /* retain last known case list on transient error */
    } finally {
      if (seq === casesSeqRef.current) setCasesLoading(false);
    }
  }, []);

  const refreshActiveCase = useCallback(async (): Promise<EvidenceItem[] | null> => {
    const seq = ++refreshSeqRef.current;
    const targetCaseId = activeCaseId;
    await loadCases();
    if (activeCaseIdRef.current !== targetCaseId) return null;
    if (seq !== refreshSeqRef.current) return latestEvidenceRef.current;
    if (!targetCaseId) {
      setSummary(null);
      setEvidence([]);
      setHasReports(false);
      latestEvidenceRef.current = [];
      return [];
    }
    const [sumRes, evRes, rptRes] = await Promise.allSettled([
      api.getSummary(targetCaseId),
      api.listEvidence(targetCaseId),
      api.listReports(targetCaseId),
    ]);
    if (activeCaseIdRef.current !== targetCaseId) return null;
    if (seq !== refreshSeqRef.current) return latestEvidenceRef.current;
    if (sumRes.status === "fulfilled") setSummary(sumRes.value);
    if (rptRes.status === "fulfilled") setHasReports(rptRes.value.length > 0);
    if (evRes.status === "fulfilled") {
      latestEvidenceRef.current = evRes.value;
      setEvidence(evRes.value);
      return evRes.value;
    }
    return null;
  }, [activeCaseId, loadCases]);

  useEffect(() => {
    void loadCases();
    api.getHealth().then(setHealth).catch(() => null);
  }, [loadCases]);

  useEffect(() => {
    setInspectId(null);
    setInspectLoc(null);
    setAppError(null);
    void refreshActiveCase();
  }, [refreshActiveCase]);

  useEffect(() => {
    setInspectId(null);
    setInspectLoc(null);
  }, [section]);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileNavOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileNavOpen]);

  const activeCase = cases.find((c) => c.case_id === activeCaseId) || null;
  const hasProcessingEvidence = evidence.some((e) => e.status === "Processing");
  const hasProcessingRef = useRef(hasProcessingEvidence);
  hasProcessingRef.current = hasProcessingEvidence;
  const refreshActiveCaseRef = useRef(refreshActiveCase);
  refreshActiveCaseRef.current = refreshActiveCase;
  const analyzeRequestPendingRef = useRef(false);
  const wasActiveJobRef = useRef(false);

  useEffect(() => {
    analyzeRequestPendingRef.current = false;
    wasActiveJobRef.current = false;
    setAnalyzing(false);
  }, [activeCaseId]);

  const shouldPollCase = Boolean(activeCaseId && (analyzing || hasProcessingEvidence));

  useEffect(() => {
    if (!activeCaseId || !shouldPollCase) return;
    let cancelled = false;
    let inFlight = false;
    const pollCaseId = activeCaseId;

    const pollCaseJobs = async () => {
      if (cancelled || inFlight) return;
      inFlight = true;
      try {
        let list: Awaited<ReturnType<typeof api.listJobs>> | null = null;
        try {
          list = await api.listJobs(pollCaseId);
        } catch {
          list = null;
        }
        if (cancelled || activeCaseIdRef.current !== pollCaseId || list === null) return;
        const active = list.filter((j) => j.status === "queued" || j.status === "running");
        const wasActive = wasActiveJobRef.current;
        wasActiveJobRef.current = active.length > 0;

        if (active.length > 0 || wasActive || hasProcessingRef.current) {
          const freshEvidence = await refreshActiveCaseRef.current();
          if (cancelled || activeCaseIdRef.current !== pollCaseId) return;
          if (
            active.length === 0 &&
            !analyzeRequestPendingRef.current &&
            freshEvidence !== null &&
            !freshEvidence.some((e) => e.status === "Processing")
          ) {
            setAnalyzing(false);
          }
        } else if (!analyzeRequestPendingRef.current) {
          const freshEvidence = await refreshActiveCaseRef.current();
          if (
            !cancelled &&
            activeCaseIdRef.current === pollCaseId &&
            freshEvidence !== null &&
            !freshEvidence.some((e) => e.status === "Processing")
          ) {
            setAnalyzing(false);
          }
        }
      } finally {
        inFlight = false;
      }
    };

    void pollCaseJobs();
    const timer = window.setInterval(pollCaseJobs, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeCaseId, shouldPollCase]);

  const navigate = (next: NavSectionId) => {
    setSection(next);
    setMobileNavOpen(false);
    setInspectId(null);
    setInspectLoc(null);
  };

  const navigateSection = (next: SectionId) => navigate(next);

  const handleCaseSwitch = (nextCaseId: string) => {
    if (!nextCaseId) {
      setActiveCaseId(null);
      if (!GLOBAL_SECTIONS.has(section)) {
        navigate("overview");
      }
      return;
    }
    setActiveCaseId(nextCaseId);
    setMobileNavOpen(false);
  };

  const handleAnalyzePending = async () => {
    if (!activeCase) return;
    analyzeRequestPendingRef.current = true;
    setAnalyzing(true);
    setAppError(null);
    try {
      await api.analyzePending(activeCase.case_id);
      analyzeRequestPendingRef.current = false;
      await refreshActiveCase();
    } catch (err) {
      analyzeRequestPendingRef.current = false;
      setAnalyzing(false);
      setAppError(err instanceof Error ? err.message : "Failed to start evidence analysis.");
    }
  };

  const handleGenerateReportAndOpen = async () => {
    if (!activeCase) return;
    setAppError(null);
    try {
      const res = await api.generateReport(activeCase.case_id, "pdf");
      setHasReports(true);
      setReportNotice(
        `Validated PDF report created: ${res.filename}${res.page_count ? ` (${res.page_count} pages)` : ""}.`
      );
      navigate("reports");
    } catch (err) {
      setAppError(err instanceof Error ? err.message : "Failed to generate investigation report.");
    }
  };

  const handleSeedDemo = async () => {
    setSeedingDemo(true);
    setAppError(null);
    try {
      const demo = await api.seedDemoCase();
      await loadCases();
      setActiveCaseId(demo.case_id);
      navigate("overview");
    } catch (err) {
      setAppError(err instanceof Error ? err.message : "Failed to open demo case.");
    } finally {
      setSeedingDemo(false);
    }
  };

  const handleConfirmDeleteCase = async () => {
    if (!deleteTargetId) return;
    setDeletingCase(true);
    setAppError(null);
    try {
      await api.deleteCase(deleteTargetId);
      if (activeCaseId === deleteTargetId) {
        setActiveCaseId(null);
        if (!GLOBAL_SECTIONS.has(section)) navigate("overview");
      }
      setDeleteTargetId(null);
      await loadCases();
    } catch (err) {
      setAppError(err instanceof Error ? err.message : `Failed to delete investigation ${deleteTargetId}.`);
    } finally {
      setDeletingCase(false);
    }
  };

  const activeParentNav = getParentNavId(section);
  const subNav = getSubNavForSection(section);
  const showSubNav = Boolean(subNav && (GLOBAL_SECTIONS.has(section) || activeCase));

  /* Real in-case progress steps (only rendered when activeCase is truthy). */
  const uploadedDone = Boolean(activeCase && evidence.length > 0);
  const analysedDone = Boolean(
    activeCase && evidence.length > 0 && evidence.every((e) => !["Uploaded", "Identified", "Processing"].includes(e.status))
  );
  const findingsDone = Boolean(
    summary && (summary.counts.events_total > 0 || summary.counts.entities_total > 0)
  );
  const progressSteps: ProgressStep[] = activeCase
    ? [
        {
          id: "case",
          label: "Case",
          status: "done",
          onClick: () => navigate("overview"),
        },
        {
          id: "upload",
          label: "Upload",
          status: uploadedDone ? "done" : "current",
          onClick: () => navigate("evidence"),
        },
        {
          id: "analyse",
          label: "Analyse",
          status: analysedDone ? "done" : uploadedDone ? "current" : "upcoming",
          onClick: () => {
            if (evidence.some((e) => e.status === "Uploaded" || e.status === "Identified")) {
              void handleAnalyzePending();
            } else {
              navigate("processing");
            }
          },
        },
        {
          id: "findings",
          label: "Findings",
          status: findingsDone ? "done" : analysedDone ? "current" : "upcoming",
          onClick: () => navigate("anomalies"),
        },
        {
          id: "report",
          label: "Report",
          status: hasReports ? "done" : findingsDone ? "current" : "upcoming",
          onClick: () => navigate("reports"),
        },
      ]
    : [];

  const renderNavLink = (item: NavLinkDef) => {
    const Icon = item.icon;
    const active = activeParentNav === item.id;
    return (
      <button
        key={item.id}
        type="button"
        data-nav-id={item.id}
        aria-current={active ? "page" : undefined}
        onClick={() => navigate(item.id)}
        className={`w-full h-8 px-3 rounded-control flex items-center gap-2.5 text-cw-13 text-left transition-colors duration-150 ${
          active
            ? "bg-accent-soft text-accent font-semibold"
            : "text-ink-secondary hover:bg-surface-alt hover:text-ink font-medium"
        }`}
      >
        <Icon
          className={`w-4 h-4 shrink-0 ${active ? "text-accent" : "text-ink-secondary"}`}
          aria-hidden="true"
        />
        <span className="truncate">{item.label}</span>
      </button>
    );
  };

  const sidebarContent = (
    <aside className="w-sidebar shrink-0 h-full bg-surface border-r border-border flex flex-col">
      {/* Brand header */}
      <div className="px-4 h-14 flex items-center justify-between gap-2 shrink-0">
        <button
          type="button"
          onClick={() => navigate("overview")}
          className="flex items-center gap-2 rounded-control text-left min-w-0"
          aria-label="CaseWeave overview"
        >
          <CaseweaveMark className="w-6 h-6 shrink-0" />
          <span className="text-cw-16 font-semibold text-ink tracking-[-0.01em] truncate">
            CaseWeave
          </span>
        </button>
        <button
          type="button"
          onClick={() => setMobileNavOpen(false)}
          className="lg:hidden p-1.5 rounded-control text-ink-secondary hover:text-ink hover:bg-surface-alt"
          aria-label="Close navigation menu"
        >
          <X className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      {/* Case switcher */}
      <div className="px-3 pb-3 border-b border-border shrink-0">
        <label htmlFor="cw-case-switcher" className="sr-only">
          Active case
        </label>
        <select
          id="cw-case-switcher"
          value={activeCaseId || ""}
          onChange={(e) => handleCaseSwitch(e.target.value)}
          disabled={cases.length === 0}
          title={cases.length === 0 ? "No cases created yet" : "Switch active case"}
          className="w-full h-9 px-2.5 rounded-control border border-border-control bg-surface text-cw-13 text-ink disabled:bg-canvas disabled:text-ink-disabled disabled:cursor-not-allowed truncate"
        >
          <option value="">{cases.length === 0 ? "No cases yet" : "All cases"}</option>
          {cases.map((c) => (
            <option key={c.case_id} value={c.case_id}>
              {c.title}
            </option>
          ))}
        </select>
      </div>

      {/* Primary navigation — fits comfortably inside 768 px height without cramped scrolling */}
      <nav aria-label="Primary navigation" className="flex-1 px-3 py-3 space-y-4 overflow-y-auto">
        <div className="space-y-0.5">{TOP_NAV_ITEMS.map(renderNavLink)}</div>

        {activeCase && (
          <div className="space-y-0.5 pt-2 border-t border-border">
            {CASE_NAV_ITEMS.map(renderNavLink)}
          </div>
        )}
      </nav>

      {/* Bottom global destinations */}
      <div className="px-3 py-3 border-t border-border space-y-0.5 shrink-0">
        {BOTTOM_NAV_ITEMS.map(renderNavLink)}
      </div>
    </aside>
  );

  return (
    <div className="min-h-screen flex bg-canvas text-ink">
      {/* Desktop docked sidebar (>= 1024 px) */}
      <div className="hidden lg:block shrink-0 h-screen sticky top-0">{sidebarContent}</div>

      {/* Narrow-screen slide-over sidebar (< 1024 px) */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden bg-backdrop">
          <div className="h-full shadow-overlay">{sidebarContent}</div>
          <button
            type="button"
            aria-label="Close navigation overlay"
            className="flex-1 cursor-default"
            onClick={() => setMobileNavOpen(false)}
          />
        </div>
      )}

      {/* Main content area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top bar: mobile menu always (<1024px); progress bar + actions ONLY inside an active case */}
        <header
          className={`sticky top-0 z-20 bg-surface border-b border-border flex-col ${
            activeCase ? "flex" : "flex lg:hidden"
          }`}
        >
          <div className="px-4 md:px-6 lg:px-8 min-h-14 py-2 flex items-center justify-between gap-4">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileNavOpen(true)}
                className="lg:hidden inline-flex items-center justify-center h-9 w-9 rounded-control border border-border-control bg-surface text-ink hover:bg-canvas shrink-0"
                aria-label="Open navigation menu"
              >
                <Menu className="w-4 h-4" aria-hidden="true" />
              </button>

              <span className="lg:hidden text-cw-14 font-semibold text-ink truncate">
                {activeCase ? activeCase.title : "CaseWeave"}
              </span>

              {activeCase && (
                <div className="hidden lg:block">
                  <ProgressBar steps={progressSteps} />
                </div>
              )}
            </div>

            {activeCase && (
              <div className="flex items-center gap-2 shrink-0">
                {activeCase.pending_analysis_count > 0 && (
                  <Button
                    variant="primary"
                    size="sm"
                    loading={analyzing || hasProcessingEvidence}
                    onClick={() => void handleAnalyzePending()}
                  >
                    {analyzing || hasProcessingEvidence ? "Analysing…" : "Analyse evidence"}
                  </Button>
                )}
                <Button variant="secondary" size="sm" onClick={() => void handleGenerateReportAndOpen()}>
                  Generate report
                </Button>
              </div>
            )}
          </div>

          {activeCase && (
            <div className="lg:hidden px-4 md:px-6 py-2 border-t border-border bg-canvas">
              <ProgressBar steps={progressSteps} />
            </div>
          )}
        </header>

        <main className="flex-1 px-4 md:px-6 lg:px-8 py-6 lg:py-8 w-full max-w-[1360px] space-y-6">
          {health?.database_mode === "staging" && (
            <InlineAlert tone="review">
              Staging database active (
              <span className="font-mono">{health.database_filename || "staging"}</span>
              ). Production data is untouched.
            </InlineAlert>
          )}

          {appError && (
            <InlineAlert tone="contradiction" onDismiss={() => setAppError(null)}>
              {appError}
            </InlineAlert>
          )}

          <PageSubNavContext.Provider
            value={
              showSubNav && subNav
                ? {
                    ariaLabel: subNav.label,
                    tabs: subNav.tabs,
                    activeId: section,
                    onSelect: navigate,
                  }
                : null
            }
          >
          <ErrorBoundary resetKey={`${activeCaseId || "none"}:${section}`}>
            <Suspense
              fallback={
                <div role="status" className="py-12 flex items-center gap-2 text-cw-13 text-ink-secondary">
                  <Loader2 className="w-4 h-4 animate-spin text-accent" aria-hidden="true" />
                  <span>Loading view…</span>
                </div>
              }
            >
              {section === "cases" ? (
                <CaseManagementPage
                  cases={cases}
                  activeCaseId={activeCaseId}
                  onOpenCase={(cid, targetSec = "overview") => {
                    setActiveCaseId(cid);
                    navigate(targetSec);
                  }}
                  onCreateOpen={() => setCreateOpen(true)}
                  onRefreshCases={loadCases}
                  onDeleteCase={(cid) => setDeleteTargetId(cid)}
                  onSeedDemo={handleSeedDemo}
                  seedingDemo={seedingDemo}
                />
              ) : section === "audit" ? (
                <AuditTrailPage activeCaseId={activeCaseId} cases={cases} />
              ) : section === "datasets" ? (
                <DatasetsPage />
              ) : section === "system-status" ? (
                <SystemStatusPage
                  activeCaseId={activeCaseId}
                  onNavigate={navigateSection}
                  onHealthUpdated={setHealth}
                />
              ) : section === "settings" ? (
                <SettingsPage onHealthUpdated={setHealth} />
              ) : section === "intelligence-dashboard" ? (
                <IntelligenceDashboardPage activeCase={activeCase} onNavigate={navigateSection} />
              ) : section === "learning-admin" ? (
                <LearningAdminPage />
              ) : section === "sovereign" ? (
                <SovereignAIPage
                  onSeedBenchmarkCase={async () => {
                    const c = await api.seedBenchmarkCase();
                    await loadCases();
                    setActiveCaseId(c.case_id);
                    navigate("overview");
                  }}
                  onOpenCase={(cid) => {
                    void loadCases().then(() => {
                      setActiveCaseId(cid);
                      navigate("overview");
                    });
                  }}
                />
              ) : !activeCase ? (
                <WorkspaceOverview
                  cases={cases}
                  casesLoading={casesLoading}
                  seedingDemo={seedingDemo}
                  onCreateInvestigation={() => setCreateOpen(true)}
                  onOpenDemoCase={() => void handleSeedDemo()}
                  onOpenCase={(cid, targetSec = "overview") => {
                    setActiveCaseId(cid);
                    navigate(targetSec);
                  }}
                  onViewAllCases={() => navigate("cases")}
                />
              ) : (
                <>
                  {section === "overview" && (
                    <OverviewPage
                      activeCase={activeCase}
                      summary={summary}
                      analyzing={analyzing}
                      onAnalyze={handleAnalyzePending}
                      onNavigate={navigateSection}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                      onGenerateReport={handleGenerateReportAndOpen}
                    />
                  )}
                  {section === "evidence" && (
                    <EvidenceFilesPage
                      activeCase={activeCase}
                      evidence={evidence}
                      onRefresh={refreshActiveCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "processing" && (
                    <ProcessingCentrePage
                      activeCase={activeCase}
                      evidence={evidence}
                      onRefreshCase={refreshActiveCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "ai-investigation" && (
                    <AIInvestigationPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => {
                        setInspectId(eid);
                        setInspectLoc(loc || null);
                      }}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "timeline" && (
                    <TimelinePage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => {
                        setInspectId(eid);
                        setInspectLoc(loc || null);
                      }}
                    />
                  )}
                  {section === "entities" && (
                    <PeopleEntitiesPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "connections" && (
                    <ConnectionsPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "anomalies" && (
                    <AnomaliesPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                      onUpdated={refreshActiveCase}
                    />
                  )}
                  {section === "search" && (
                    <SearchPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => {
                        setInspectId(eid);
                        setInspectLoc(loc || null);
                      }}
                      onOpenJustification={() => navigate("justification")}
                    />
                  )}
                  {section === "justification" && (
                    <EvidenceJustificationPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => {
                        setInspectId(eid);
                        setInspectLoc(loc || null);
                      }}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "feedback" && (
                    <InvestigatorFeedbackPage
                      activeCase={activeCase}
                      allCases={cases}
                      evidence={evidence}
                      onOpenEvidence={(eid, loc) => {
                        setInspectId(eid);
                        setInspectLoc(loc || null);
                      }}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "feedback-validation" && (
                    <FeedbackValidationPage
                      activeCase={activeCase}
                      allCases={cases}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "disambiguation" && (
                    <CaseDisambiguationPage
                      activeCase={activeCase}
                      allCases={cases}
                      onSwitchActiveCase={(cid) => setActiveCaseId(cid)}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "adaptive-reasoning" && (
                    <AdaptiveReasoningPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "reports" && (
                    <ReportsPage
                      activeCase={activeCase}
                      initialNotice={reportNotice}
                      onClearNotice={() => setReportNotice(null)}
                      onNavigate={navigateSection}
                    />
                  )}
                  {section === "hypotheses" && (
                    <HypothesisArenaPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "challenges" && (
                    <DevilsAdvocatePage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "contradictions" && (
                    <ContradictionsPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "shadow" && (
                    <EvidenceShadowPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "crashtest" && (
                    <CrashTestPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                  {section === "robustness" && (
                    <RobustnessPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => {
                        setInspectId(eid);
                        setInspectLoc(null);
                      }}
                    />
                  )}
                </>
              )}
            </Suspense>
          </ErrorBoundary>
          </PageSubNavContext.Provider>
        </main>
      </div>

      <CreateCaseModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(created) => {
          void loadCases().then(() => {
            setActiveCaseId(created.case_id);
            navigate("evidence");
          });
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteTargetId)}
        onClose={() => {
          if (!deletingCase) setDeleteTargetId(null);
        }}
        onConfirm={handleConfirmDeleteCase}
        title="Delete investigation"
        description={
          <>
            Delete <span className="font-mono text-ink">{deleteTargetId}</span> and its local vault files? This action cannot be undone.
          </>
        }
        confirmLabel="Delete investigation"
        danger
        busy={deletingCase}
      />

      <EvidenceInspectorModal
        evidenceId={inspectId}
        highlightLocation={inspectLoc}
        onClose={() => {
          setInspectId(null);
          setInspectLoc(null);
        }}
      />
    </div>
  );
}

export default App;
