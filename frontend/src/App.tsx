import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  BarChart3,
  Bot,
  BrainCircuit,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Cpu,
  Database,
  EyeOff,
  FilePlus2,
  FileText,
  FlaskConical,
  FolderKanban,
  FolderOpen,
  GitBranch,
  GitFork,
  HardDrive,
  LayoutDashboard,
  Lock,
  Menu,
  MessageSquareText,
  Network,
  Play,
  RefreshCw,
  Scale,
  ScrollText,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  Sliders,
  Users,
  X,
} from "lucide-react";
import { api } from "./api";
import { CreateCaseModal } from "./components/CreateCaseModal";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvidenceInspectorModal } from "./components/EvidenceInspectorModal";
import { Approach3OverviewCard, LoadingCard } from "./components/InnovationPrimitives";
import { LearningPerformancePanel } from "./components/LearningPerformancePanel";
import { SystemToolsDrawer } from "./components/SystemToolsDrawer";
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

type NavItem = { id: SectionId; label: string; icon: React.ComponentType<{ className?: string }>; requiresCase?: boolean };

const COMMAND_SECTIONS: NavItem[] = [
  { id: "overview", label: "Overview Dashboard", icon: LayoutDashboard, requiresCase: true },
  { id: "cases", label: "Case Management", icon: FolderKanban },
  { id: "evidence", label: "Evidence Vault", icon: HardDrive, requiresCase: true },
  { id: "processing", label: "Processing Centre", icon: Activity, requiresCase: true },
];

const INVESTIGATION_SECTIONS: NavItem[] = [
  { id: "ai-investigation", label: "AI Investigation", icon: Bot, requiresCase: true },
  { id: "anomalies", label: "Anomaly Detection", icon: AlertTriangle, requiresCase: true },
  { id: "timeline", label: "Timeline", icon: Clock, requiresCase: true },
  { id: "entities", label: "People & Entities", icon: Users, requiresCase: true },
  { id: "connections", label: "Connections", icon: Network, requiresCase: true },
  { id: "search", label: "Search", icon: Search, requiresCase: true },
  { id: "reports", label: "Reports", icon: FileText, requiresCase: true },
];

const APPROACH3_SECTIONS: NavItem[] = [
  { id: "justification", label: "Evidence Justification", icon: ShieldCheck, requiresCase: true },
  { id: "feedback", label: "Investigator Feedback", icon: MessageSquareText, requiresCase: true },
  { id: "feedback-validation", label: "Feedback Validation", icon: Scale, requiresCase: true },
  { id: "disambiguation", label: "Case Disambiguation", icon: GitBranch, requiresCase: true },
  { id: "adaptive-reasoning", label: "Adaptive Reasoning", icon: RefreshCw, requiresCase: true },
  { id: "intelligence-dashboard", label: "Intelligence & Learning Dashboard", icon: BrainCircuit },
  { id: "audit", label: "Audit Trail", icon: ScrollText },
];

const LAB_SECTIONS: NavItem[] = [
  { id: "hypotheses", label: "Hypothesis Arena", icon: Scale, requiresCase: true },
  { id: "challenges", label: "Devil's Advocate", icon: AlertOctagon, requiresCase: true },
  { id: "contradictions", label: "Contradiction Explorer", icon: GitFork, requiresCase: true },
  { id: "shadow", label: "Evidence Shadow", icon: EyeOff, requiresCase: true },
  { id: "crashtest", label: "Crash Test Lab", icon: FlaskConical, requiresCase: true },
  { id: "robustness", label: "Robustness Report", icon: BarChart3, requiresCase: true },
];

const PLATFORM_SECTIONS: NavItem[] = [
  { id: "datasets", label: "Dataset Library", icon: Database },
  { id: "sovereign", label: "Sovereign AI & Bench", icon: Cpu },
  { id: "learning-admin", label: "Learning & Policy Admin", icon: Sliders },
  { id: "settings", label: "Settings", icon: Settings },
];

const ALL_SECTION_IDS: ReadonlySet<string> = new Set([
  ...COMMAND_SECTIONS,
  ...INVESTIGATION_SECTIONS,
  ...APPROACH3_SECTIONS,
  ...LAB_SECTIONS,
  ...PLATFORM_SECTIONS,
].map((s) => s.id));

const GLOBAL_SECTIONS: ReadonlySet<SectionId> = new Set([
  "cases",
  "audit",
  "intelligence-dashboard",
  "datasets",
  "sovereign",
  "learning-admin",
  "settings",
]);

function readSessionValue(key: string): string | null {
  try {
    return typeof window !== "undefined" ? window.sessionStorage.getItem(key) : null;
  } catch {
    return null;
  }
}

export function App() {
  const [cases, setCases] = useState<CaseRecord[]>([]);
  const [activeCaseId, setActiveCaseId] = useState<string | null>(() => readSessionValue("caseweave_v2_active_case_id"));
  const [section, setSection] = useState<SectionId>(() => {
    const saved = readSessionValue("caseweave_v2_section");
    return saved && ALL_SECTION_IDS.has(saved) ? (saved as SectionId) : "overview";
  });
  const [labOpen, setLabOpen] = useState(true);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [summary, setSummary] = useState<CaseSummary | null>(null);
  const [evidence, setEvidence] = useState<EvidenceItem[]>([]);
  const [createOpen, setCreateOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [inspectId, setInspectId] = useState<string | null>(null);
  const [inspectLoc, setInspectLoc] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [seedingDemo, setSeedingDemo] = useState(false);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [reportNotice, setReportNotice] = useState<string | null>(null);
  const [appError, setAppError] = useState<string | null>(null);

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
      setActiveCaseId((prev) => (prev && list.some((c) => c.case_id === prev) ? prev : list[0]?.case_id ?? null));
    } catch {
      /* retain last known case list on transient error */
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
      latestEvidenceRef.current = [];
      return [];
    }
    const [sumRes, evRes] = await Promise.allSettled([
      api.getSummary(targetCaseId),
      api.listEvidence(targetCaseId),
    ]);
    if (activeCaseIdRef.current !== targetCaseId) return null;
    if (seq !== refreshSeqRef.current) return latestEvidenceRef.current;
    if (sumRes.status === "fulfilled") setSummary(sumRes.value);
    if (evRes.status === "fulfilled") {
      latestEvidenceRef.current = evRes.value;
      setEvidence(evRes.value);
      return evRes.value;
    }
    return null;
  }, [activeCaseId, loadCases]);

  useEffect(() => {
    loadCases();
    api.getHealth().then(setHealth).catch(() => null);
  }, [loadCases]);

  useEffect(() => {
    setInspectId(null);
    setInspectLoc(null);
    setAppError(null);
    refreshActiveCase();
  }, [refreshActiveCase]);

  useEffect(() => {
    setInspectId(null);
    setInspectLoc(null);
  }, [section]);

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

    pollCaseJobs();
    const timer = window.setInterval(pollCaseJobs, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeCaseId, shouldPollCase]);

  const navigate = (next: SectionId) => {
    setSection(next);
    setMobileNavOpen(false);
    setInspectId(null);
    setInspectLoc(null);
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
      setAppError(err instanceof Error ? err.message : "Failed to seed synthetic demo case.");
    } finally {
      setSeedingDemo(false);
    }
  };

  const handleDeleteCase = async (cid: string) => {
    if (!window.confirm(`Delete investigation ${cid} and its local vault files?`)) return;
    setAppError(null);
    try {
      await api.deleteCase(cid);
      if (activeCaseId === cid) setActiveCaseId(null);
      await loadCases();
    } catch (err) {
      setAppError(err instanceof Error ? err.message : `Failed to delete investigation ${cid}.`);
    }
  };

  const stepDone = {
    created: Boolean(activeCase),
    uploaded: Boolean(activeCase && evidence.length > 0),
    analysed: Boolean(activeCase && evidence.some((e) => !["Uploaded", "Identified", "Processing"].includes(e.status))),
    findings: Boolean(summary && (summary.counts.events_total > 0 || summary.counts.entities_total > 0)),
  };

  const renderNavButton = (s: NavItem) => {
    const Icon = s.icon;
    const active = section === s.id;
    const disabled = Boolean(s.requiresCase && !activeCase);
    return (
      <button
        key={s.id}
        data-nav-id={s.id}
        disabled={disabled}
        onClick={() => navigate(s.id)}
        className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors border ${
          active
            ? "bg-cyan-500/15 text-cyan-200 border-cyan-500/35"
            : "border-transparent text-slate-300 hover:bg-[#162236] hover:text-slate-100 disabled:opacity-35 disabled:hover:bg-transparent"
        }`}
      >
        <Icon className={`w-4 h-4 shrink-0 ${active ? "text-cyan-300" : "text-slate-400"}`} />
        <span className="truncate">{s.label}</span>
      </button>
    );
  };

  const sidebarContent = (
    <aside className="w-64 shrink-0 bg-[#0c1320] border-r border-[#1f2f47] text-slate-100 flex flex-col h-full">
      <div className="px-4 py-3.5 border-b border-[#1f2f47] flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center">
            <Shield className="w-4 h-4 text-cyan-300" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-wider text-slate-100">CASEWEAVE</div>
            <div className="text-[10px] text-slate-400 uppercase tracking-wider">Forensic Intelligence v2</div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileNavOpen(false)}
          className="lg:hidden p-1 rounded hover:bg-[#162236] text-slate-400"
          aria-label="Close navigation menu"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="p-3 border-b border-[#1f2f47] space-y-2">
        <button
          onClick={() => setCreateOpen(true)}
          className="w-full inline-flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white transition-colors"
        >
          <FilePlus2 className="w-3.5 h-3.5" />
          Create New Investigation
        </button>

        {cases.length > 0 && (
          <select
            aria-label="Active investigation selector"
            value={activeCaseId || ""}
            onChange={(e) => setActiveCaseId(e.target.value || null)}
            className="w-full px-2.5 py-1.5 text-xs cw-input-dark"
          >
            {cases.map((c) => (
              <option key={c.case_id} value={c.case_id}>
                {c.case_id}: {c.title}
              </option>
            ))}
          </select>
        )}
      </div>

      <nav className="flex-1 p-2.5 space-y-3 overflow-y-auto" aria-label="Primary navigation">
        <div className="space-y-0.5">
          <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Command &amp; Evidence
          </div>
          {COMMAND_SECTIONS.map(renderNavButton)}
        </div>

        <div className="pt-2 border-t border-[#1a273d] space-y-0.5">
          <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Investigation &amp; Analysis
          </div>
          {INVESTIGATION_SECTIONS.map(renderNavButton)}
        </div>

        <div className="pt-2 border-t border-[#1a273d] space-y-0.5">
          <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-cyan-400/90">
            INVESTIGATION TOOLS — INVESTIGATOR INTELLIGENCE
          </div>
          {APPROACH3_SECTIONS.map(renderNavButton)}
        </div>

        <div className="pt-2 border-t border-[#1a273d] space-y-0.5">
          <button
            type="button"
            onClick={() => setLabOpen((v) => !v)}
            className="w-full px-3 pb-1 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-slate-500 hover:text-slate-300"
          >
            <span>Forensic Lab (Approach 2)</span>
            {labOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
          </button>
          {labOpen && LAB_SECTIONS.map(renderNavButton)}
        </div>

        <div className="pt-2 border-t border-[#1a273d] space-y-0.5">
          <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Platform
          </div>
          {PLATFORM_SECTIONS.map(renderNavButton)}
        </div>
      </nav>

      <div className="p-3 border-t border-[#1f2f47] space-y-2">
        <button
          onClick={() => setToolsOpen(true)}
          className="w-full flex items-center justify-between px-3 py-2 rounded-lg bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-xs text-slate-200"
        >
          <span className="inline-flex items-center gap-1.5">
            <Settings className="w-3.5 h-3.5 text-slate-400" />
            System Status &amp; Audit
          </span>
          <Lock className="w-3.5 h-3.5 text-teal-300" />
        </button>
        <div className="text-[10px] text-slate-500 px-1 font-mono">
          Local-only · 127.0.0.1:3001 / 8001
        </div>
      </div>
    </aside>
  );

  return (
    <div className="min-h-screen flex bg-[#080c13] text-slate-200">
      {/* Desktop sidebar */}
      <div className="hidden lg:block shrink-0 h-screen sticky top-0">{sidebarContent}</div>

      {/* Mobile slide-over sidebar */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden bg-black/65 backdrop-blur-xs">
          <div className="h-full">{sidebarContent}</div>
          <div className="flex-1" onClick={() => setMobileNavOpen(false)} />
        </div>
      )}

      {/* Main workspace */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 bg-[#0c1320]/95 backdrop-blur border-b border-[#1f2f47] px-4 sm:px-6 py-2.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="lg:hidden p-1.5 rounded-lg bg-[#162236] border border-[#2d415f] text-slate-200"
              aria-label="Open navigation menu"
            >
              <Menu className="w-4 h-4" />
            </button>

            <div className="hidden sm:flex flex-wrap items-center gap-1.5 text-[11px]">
              {[
                { label: "1. Case", done: stepDone.created, onClick: () => setCreateOpen(true) },
                { label: "2. Upload", done: stepDone.uploaded, onClick: () => activeCase && navigate("evidence") },
                { label: "3. Analyse", done: stepDone.analysed, onClick: () => activeCase && (evidence.some((e) => e.status === "Identified") ? handleAnalyzePending() : navigate("evidence")) },
                { label: "4. Findings", done: stepDone.findings, onClick: () => activeCase && navigate("timeline") },
                { label: "5. Report", done: false, onClick: () => activeCase && navigate("reports") },
              ].map((st, idx) => (
                <React.Fragment key={st.label}>
                  <button
                    onClick={st.onClick}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full font-medium border transition ${
                      st.done
                        ? "bg-teal-500/15 text-teal-200 border-teal-500/35"
                        : "bg-[#162236] text-slate-300 border-[#2d415f] hover:border-cyan-500/40 hover:text-cyan-200"
                    }`}
                  >
                    {st.done && <CheckCircle2 className="w-3 h-3 text-teal-300" />}
                    {st.label}
                  </button>
                  {idx < 4 && <span className="text-slate-600">→</span>}
                </React.Fragment>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {activeCase && activeCase.pending_analysis_count > 0 && (
              <button
                onClick={handleAnalyzePending}
                disabled={analyzing || hasProcessingEvidence}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-teal-600 hover:bg-teal-500 text-white disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" />
                {analyzing || hasProcessingEvidence ? "Analysing..." : "Analyse Evidence"}
              </button>
            )}
            {activeCase && (
              <button
                onClick={handleGenerateReportAndOpen}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#162236] hover:bg-[#1e2f4b] border border-[#2d415f] text-slate-100"
              >
                Generate Report
              </button>
            )}
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-4 sm:p-6 max-w-7xl w-full mx-auto space-y-4">
          {health?.database_mode === "staging" && (
            <div className="px-4 py-2.5 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200">
              <b className="font-mono">STAGING DATABASE ACTIVE</b> (<code>{health.database_filename || "caseweave_v2_staging.db"}</code>) — isolated from production database and models junction. Original vault files remain untouched.
            </div>
          )}
          {appError && (
            <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200 flex items-center justify-between gap-2">
              <span>{appError}</span>
              <button onClick={() => setAppError(null)} className="underline text-[11px] shrink-0">Dismiss</button>
            </div>
          )}

          <ErrorBoundary resetKey={`${activeCaseId || "none"}:${section}`}>
            <Suspense fallback={<LoadingCard message="Loading workspace..." />}>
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
                  onDeleteCase={handleDeleteCase}
                  onSeedDemo={handleSeedDemo}
                  seedingDemo={seedingDemo}
                />
              ) : section === "audit" ? (
                <AuditTrailPage activeCaseId={activeCaseId} cases={cases} />
              ) : section === "intelligence-dashboard" ? (
                <IntelligenceDashboardPage activeCase={activeCase} onNavigate={navigate} />
              ) : section === "settings" ? (
                <SettingsPage onHealthUpdated={setHealth} />
              ) : section === "datasets" ? (
                <DatasetsPage />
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
                    loadCases().then(() => {
                      setActiveCaseId(cid);
                      navigate("overview");
                    });
                  }}
                />
              ) : !activeCase && !GLOBAL_SECTIONS.has(section) ? (
                <div className="max-w-5xl mx-auto mt-4 space-y-5">
                  <div className="cw-panel p-8 text-center space-y-4">
                    <div className="w-12 h-12 rounded-2xl bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center mx-auto">
                      <Shield className="w-6 h-6 text-cyan-300" />
                    </div>
                    <h1 className="text-2xl font-bold text-slate-100">CASEWEAVE v2 Forensic Intelligence</h1>
                    <p className="text-sm text-slate-400 max-w-xl mx-auto">
                      Organise, verify, and analyse digital evidence — chats, call logs, GPS files, documents, photos, audio, video, emails, archives, and databases — completely offline with investigator-guided self-correction.
                    </p>
                    <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
                      <button
                        onClick={() => setCreateOpen(true)}
                        className="inline-flex items-center gap-2 px-6 py-2.5 rounded-xl text-sm font-semibold bg-cyan-600 hover:bg-cyan-500 text-white"
                      >
                        <FilePlus2 className="w-4 h-4" />
                        Create New Investigation
                      </button>
                      <button
                        onClick={handleSeedDemo}
                        disabled={seedingDemo}
                        className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-medium bg-[#162236] hover:bg-[#1e2f4b] text-amber-200 border border-[#2d415f]"
                      >
                        <FolderOpen className="w-4 h-4" />
                        {seedingDemo ? "Loading Demo..." : "Try Synthetic Demo Case"}
                      </button>
                    </div>
                  </div>

                  <Approach3OverviewCard activeCaseId={null} onNavigate={navigate} />

                  <LearningPerformancePanel activeCaseId={null} onNavigate={navigate} />
                </div>
              ) : activeCase ? (
                <>
                  {section === "overview" && (
                    <OverviewPage
                      activeCase={activeCase}
                      summary={summary}
                      analyzing={analyzing}
                      onAnalyze={handleAnalyzePending}
                      onNavigate={navigate}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                      onGenerateReport={handleGenerateReportAndOpen}
                    />
                  )}
                  {section === "evidence" && (
                    <EvidenceFilesPage
                      activeCase={activeCase}
                      evidence={evidence}
                      onRefresh={refreshActiveCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "processing" && (
                    <ProcessingCentrePage
                      activeCase={activeCase}
                      evidence={evidence}
                      onRefreshCase={refreshActiveCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "ai-investigation" && (
                    <AIInvestigationPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => { setInspectId(eid); setInspectLoc(loc || null); }}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "timeline" && (
                    <TimelinePage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => { setInspectId(eid); setInspectLoc(loc || null); }}
                    />
                  )}
                  {section === "entities" && (
                    <PeopleEntitiesPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "connections" && (
                    <ConnectionsPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "anomalies" && (
                    <AnomaliesPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                      onUpdated={refreshActiveCase}
                    />
                  )}
                  {section === "search" && (
                    <SearchPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => { setInspectId(eid); setInspectLoc(loc || null); }}
                      onOpenJustification={() => navigate("justification")}
                    />
                  )}
                  {section === "justification" && (
                    <EvidenceJustificationPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid, loc) => { setInspectId(eid); setInspectLoc(loc || null); }}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "feedback" && (
                    <InvestigatorFeedbackPage
                      activeCase={activeCase}
                      allCases={cases}
                      evidence={evidence}
                      onOpenEvidence={(eid, loc) => { setInspectId(eid); setInspectLoc(loc || null); }}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "feedback-validation" && (
                    <FeedbackValidationPage
                      activeCase={activeCase}
                      allCases={cases}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "disambiguation" && (
                    <CaseDisambiguationPage
                      activeCase={activeCase}
                      allCases={cases}
                      onSwitchActiveCase={(cid) => setActiveCaseId(cid)}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "adaptive-reasoning" && (
                    <AdaptiveReasoningPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "reports" && (
                    <ReportsPage
                      activeCase={activeCase}
                      initialNotice={reportNotice}
                      onClearNotice={() => setReportNotice(null)}
                      onNavigate={navigate}
                    />
                  )}
                  {section === "hypotheses" && (
                    <HypothesisArenaPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "challenges" && (
                    <DevilsAdvocatePage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "contradictions" && (
                    <ContradictionsPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "shadow" && (
                    <EvidenceShadowPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "crashtest" && (
                    <CrashTestPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                  {section === "robustness" && (
                    <RobustnessPage
                      activeCase={activeCase}
                      onOpenEvidence={(eid) => { setInspectId(eid); setInspectLoc(null); }}
                    />
                  )}
                </>
              ) : null}
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>

      <CreateCaseModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(created) => {
          loadCases().then(() => {
            setActiveCaseId(created.case_id);
            navigate("evidence");
          });
        }}
      />

      <EvidenceInspectorModal
        evidenceId={inspectId}
        highlightLocation={inspectLoc}
        onClose={() => { setInspectId(null); setInspectLoc(null); }}
      />

      <SystemToolsDrawer open={toolsOpen} caseId={activeCaseId} onClose={() => setToolsOpen(false)} />
    </div>
  );
}

export default App;
