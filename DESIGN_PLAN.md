# CaseWeave Frontend Redesign Plan

> Status: **Awaiting approval** — no frontend source code, styles, dependencies, or backend files have been modified yet.

This plan is based on reading every file in `frontend/`, checking relevant backend serialization (`backend/app/config.py`, `backend/app/main.py`, `backend/app/schemas.py`, `backend/app/api/routes.py`), verifying token contrast ratios programmatically, and running headless Chrome screenshots across the live empty workspace (`127.0.0.1:3001`) and an isolated staging backend seeded with `CW-DEMO-001` (`127.0.0.1:8002` via local proxy, leaving `data/caseweave_v2.db` untouched).

---

## 1. Current Frontend Inventory

### Entry, config, and style files
| File | Role |
|---|---|
| `frontend/index.html` | Forces `class="dark"`, dark body `#0C0B0A`, inline dark SVG favicon, title `CASEWEAVE v2 — Digital Forensics Workspace` |
| `frontend/package.json` | React 18.3.1, Vite 6.0.6, TypeScript 5.7.2, Tailwind CSS 3.4.17, `lucide-react` 0.468.0, `cytoscape` 3.30.4. Scripts: `dev`, `build` (`tsc -b && vite build`), `preview`. **No lint script or frontend test runner currently exists.** |
| `frontend/vite.config.ts` | Dev server `127.0.0.1:3001`, proxies `/api` → `http://127.0.0.1:8001` |
| `frontend/tailwind.config.js` | Dark obsidian/ivory/brass/sage/ochre/brick palette; system font stacks (no self-hosted IBM Plex) |
| `frontend/src/index.css` | Dark CSS variables (`--cw-*`), dark scrollbars, `cw-panel*`, `cw-input-dark`, `cw-btn-*`, `cw-badge`, `cw-link` |
| `frontend/src/main.tsx` | React root mount |
| `frontend/src/api.ts` | Complete typed REST client for `/api/*` and `/api/v1/*` (no changes planned) |
| `frontend/src/types.ts` | All TypeScript interfaces and `SectionId` union of 28 sections (no changes planned) |
| `frontend/src/App.tsx` | App shell, sidebar (5 collapsible groups), top 01–05 stepper, case polling, modals/drawer, session state, inline welcome hero |

### Audit of hard-coded colours and remote URLs
- **Remote URLs in `frontend/`:** `0` (already offline-clean, aside from localhost/SVG namespace URLs).
- **Hard-coded hex colour literals:** `3,382` occurrences across `44` files.
- **IBM Plex fonts on host (`C:\Windows\Fonts`):** Not installed locally (needs self-hosting strategy — see Decision 1).

### All 28 routes / sections (`SectionId`)
Case navigation is state-driven (`section` + `activeCaseId`, persisted in `sessionStorage` under `caseweave_v2_section` and `caseweave_v2_active_case_id`). No URL router is used.

| # | `SectionId` | Page file | Requires case | Current sidebar group |
|---|---|---|---|---|
| 1 | `overview` | `pages/OverviewPage.tsx` (or inline hero in `App.tsx` when `!activeCase`) | Yes in nav (`requiresCase`), renders inline welcome when none | Workspace |
| 2 | `cases` | `pages/CaseManagementPage.tsx` | No | Workspace |
| 3 | `evidence` | `pages/EvidenceFilesPage.tsx` | Yes | Workspace |
| 4 | `processing` | `pages/ProcessingCentrePage.tsx` | Yes | Workspace |
| 5 | `ai-investigation` | `pages/AIInvestigationPage.tsx` | Yes | Examine |
| 6 | `anomalies` | `pages/AnomaliesPage.tsx` | Yes | Examine |
| 7 | `timeline` | `pages/TimelinePage.tsx` | Yes | Examine |
| 8 | `entities` | `pages/PeopleEntitiesPage.tsx` | Yes | Examine |
| 9 | `connections` | `pages/ConnectionsPage.tsx` | Yes | Examine |
| 10 | `search` | `pages/SearchPage.tsx` | Yes | Examine |
| 11 | `reports` | `pages/ReportsPage.tsx` | Yes | Examine |
| 12 | `justification` | `pages/EvidenceJustificationPage.tsx` | Yes | Review & audit |
| 13 | `feedback` | `pages/InvestigatorFeedbackPage.tsx` | Yes | Review & audit |
| 14 | `feedback-validation` | `pages/FeedbackValidationPage.tsx` | Yes | Review & audit |
| 15 | `disambiguation` | `pages/CaseDisambiguationPage.tsx` | Yes | Review & audit |
| 16 | `adaptive-reasoning` | `pages/AdaptiveReasoningPage.tsx` | Yes | Review & audit |
| 17 | `intelligence-dashboard` | `pages/IntelligenceDashboardPage.tsx` | No | Review & audit |
| 18 | `audit` | `pages/AuditTrailPage.tsx` | No | Review & audit |
| 19 | `hypotheses` | `pages/HypothesisArenaPage.tsx` | Yes | Forensic lab (collapsed until case active) |
| 20 | `challenges` | `pages/DevilsAdvocatePage.tsx` | Yes | Forensic lab |
| 21 | `contradictions` | `pages/ContradictionsPage.tsx` | Yes | Forensic lab |
| 22 | `shadow` | `pages/EvidenceShadowPage.tsx` | Yes | Forensic lab |
| 23 | `crashtest` | `pages/CrashTestPage.tsx` | Yes | Forensic lab |
| 24 | `robustness` | `pages/RobustnessPage.tsx` | Yes | Forensic lab |
| 25 | `datasets` | `pages/DatasetsPage.tsx` | No | System |
| 26 | `sovereign` | `pages/SovereignAIPage.tsx` | No | System |
| 27 | `learning-admin` | `pages/LearningAdminPage.tsx` | No | System |
| 28 | `settings` | `pages/SettingsPage.tsx` | No | System |

### All 14 shared components
`CaseweaveMark.tsx`, `ConnectionsGraph.tsx`, `CreateCaseModal.tsx`, `DataTable.tsx`, `ErrorBoundary.tsx`, `EvidenceInspectorModal.tsx`, `InfoTip.tsx`, `InnovationPrimitives.tsx` (contains `EpistemicBadge`, `WorkspaceHeader`, `EvidenceChipList`, `WorkspaceBanners`, `LoadingCard`, `EmptyCard`, `InlineReasonBox`, `HumanReviewHistoryList`, `AIInterpretationReviewBar`, `WorkspaceAIInsightPanel`, `Approach3OverviewCard`), `LearningPerformancePanel.tsx`, `MetricCard.tsx`, `StatusPill.tsx`, `SvgCharts.tsx`, `SystemToolsDrawer.tsx`, `VideoEvidenceViewer.tsx`.

### Key application states
- **Global (`App.tsx`):** `cases`, `activeCaseId`, `section`, `summary`, `evidence`, `health`, `analyzing`, `seedingDemo`, `reportNotice`, `appError`, `createOpen`, `toolsOpen`, `inspectId`, `inspectLoc`, `mobileNavOpen`, collapsible nav toggles (`labOpen`, `reviewOpen`, `platformOpen`).
- **Auto-polling:** Polls `api.listJobs(activeCaseId)` every 1 s when `analyzing || hasProcessingEvidence` (and inside `EvidenceFilesPage` / `ProcessingCentrePage`).
- **Empty / live states captured:**
  - Empty DB (`127.0.0.1:3001`): welcome overview, cases (empty), audit (empty), intelligence dashboard (empty), datasets (seeded catalogue), sovereign AI, learning admin (baseline only), settings, create case modal, system status drawer, and `1280×768` viewport check.
  - Seeded staging DB (`CW-DEMO-001` via `127.0.0.1:3002`): case overview, evidence, processing, timeline, entities, connections, anomalies, AI investigation, search, reports, evidence justification, feedback, feedback validation, disambiguation, adaptive reasoning, hypotheses, challenges, contradictions, evidence shadow, crash test, robustness, and evidence inspector modal (`EVD-DEMO-007`).
  - *Not visually triggered yet (code read in full):* populated `Cases` row (our extra script hit `about:blank` origin storage before navigating), populated results inside `AIInvestigationPage`, `SearchPage`, `EvidenceJustificationPage`, `InvestigatorFeedbackPage`, `FeedbackValidationPage`, `CaseDisambiguationPage`, `AdaptiveReasoningPage`, and `CrashTestPage` simulation history. These states will be verified after approval during page-by-page build & screenshot passes.

---

## 2. Problems Found

### Shell & cross-cutting issues
1. **Muddy dark theme & low contrast:** Near-black `#0C0B0A` canvas, tan `#C8A972` accent, and faint grey `#7A7164` disabled items feel heavy and hard to scan for long investigative work.
2. **Oversized scrolling sidebar:** 5 nav groups with 28 items push items below the fold even at 900 px height (clips `Intelligence dashboard` at `1440×900`, and cuts off everything below `Feedback validation` at `1280×768` — hiding 13+ destinations).
3. **Triple-repeated navigation & premature stepper:** The 01–05 workflow stepper renders even with no active case (`Cases`, `Audit`, `Datasets`, `Settings`, welcome screen), alongside sidebar links and "Available without a case" links.
4. **Inconsistent headers & casing:** Some pages use open `border-b` headers (`CaseManagementPage`, `IntelligenceDashboardPage`), others wrap headers in boxed cards (`AuditTrailPage`, `DatasetsPage`, `SettingsPage`, `SovereignAIPage`, `LearningAdminPage`). Mix of Title Case, ALL CAPS badges, and sentence case.
5. **Action names drift:** "Create New Investigation" / "New investigation" / "Create new investigation"; "Try Synthetic Demo Case" / "Seed synthetic demo"; "Analyse Evidence (N Waiting)" / "Analyse evidence".
6. **Semantic status colours abused for buttons & non-status items:** Green `#2E5A44` is used for action buttons ("Re-analyse All Evidence", "Verify file", "Run Isolated Benchmark"). `StatusPill` with `"Confirmed"` / `"Requires verification"` is misused for dataset licence permission (`DatasetsPage`), AI provider availability, and model host RAM fit (`SovereignAIPage`).
7. **Repeated card grids & pill soup:** Almost every page opens with 3–5 identical bordered `MetricCard` boxes, and findings/challenges/contradictions/gaps stack 4–5 bordered pills per header without a clear visual anchor distinguishing automated output from investigator-confirmed conclusions.
8. **Missing provenance system:** `EpistemicBadge` uses subtle pills; there is no unified dashed-left-rule (`Automated`) vs solid-left-rule (confirmed + reviewer + timestamp) treatment shared across findings, timeline, connections, and reports.
9. **Monospace overuse & internal jargon:** Mono is used for ordinary numbers, counts, and button badges; internal identifiers (`pol-v1.0-baseline`, `Linear scorer (non-RL)`, `Case-disjoint`, `LogisticRegression`, `EvidenceSelectionDecision`, `hasUniversalTruthScore = false`, `corroborationCoverageRatio`, `CHL-*`, `GAP-*`, `SIMULATED_OUTCOME`) appear directly in user-facing copy.
10. **Table polish gaps:** Several numeric columns are left-aligned (`PeopleEntitiesPage` Mentions, `RobustnessPage` counts); `EvidenceFilesPage` lacks a copy button on SHA-256; some cells use `flex` directly on `<td>` (`RobustnessPage`).
11. **Missing accessibility safeguards:** `index.css` sets `input:focus-visible { outline: none }` and relies on faint ring overrides; no `@media (prefers-reduced-motion: reduce)`; some icon-only buttons lack explicit accessible names or rely on `title` only; `InfoTip` hover tooltips obscure adjacent content on narrow screens.

### Problems per page

| Page | Key issues found |
|---|---|
| **Welcome / Overview (no cases)** (`App.tsx` inline) | Marketing landing page tone (3-line headline + pitch paragraph); redundant 01–04 feature columns; middle-dot strings; arrows after links; "Workspace status" card leaks `pol-v1.0-baseline`, `Linear scorer (non-RL)`, `Case-disjoint`; "Available without a case" duplicates sidebar; "Investigator review tools" ledger shows disabled items without clear explanation; 01–05 stepper visible with no case. |
| **Overview (with cases / inside case)** (`OverviewPage.tsx` + `App.tsx`) | `App.tsx` auto-selects `list[0]` on load so there is no workspace-level "Overview with cases" table (recent cases + items needing attention). Inside a case, `OverviewPage` duplicates 6 Forensic Lab + 5 Review links in a right rail, drops `LearningPerformancePanel` with internal jargon, and uses pill-stacked top findings without the dashed/solid provenance rule. |
| **Cases** (`CaseManagementPage.tsx`) | Boxed stat strip; `Metrics` cell concatenates 4 counts with middle dots; `title`-only icon buttons; inconsistent CTA copy ("Seed synthetic demo", "Create new investigation"); delete uses `window.confirm` instead of styled dialog; modal lacks focus trapping. |
| **Evidence** (`EvidenceFilesPage.tsx`) | Card-wrapped header; dashed giant upload dropzone dominates the page even with files present; green primary-style "Re-analyse All Evidence" button; SHA-256 truncated with **no copy button**; no sticky table header; inconsistent button colours (gold vs green vs dark). |
| **Processing** (`ProcessingCentrePage.tsx`) | 4 identical metric cards; empty donut chart box takes half a row when 0 jobs exist; dark SVG chart palette; `Method / Stage` combines raw internal strings (`video_header_parser · Completed`); "Pre+Post OK" shorthand instead of plain language. |
| **Timeline** (`TimelinePage.tsx`) | **Not grouped by day**; flat stack of bordered cards with 4–6 badges per row (`Exact (known TZ)` next to `Needs verification`); contradictions don't stand out via structural left rule; `11 flagged/unknown timezone` count looks confusing beside `TZ: +05:30` rows (needs concise tooltip/subtitle explaining backend flag); no clear Automated/Confirmed provenance rule. |
| **People & entities** (`PeopleEntitiesPage.tsx`) | `Mentions` left-aligned; duplicate proposal banner mixes bright amber box with raw `↔`; no sticky table header; entity ID chips in mono without clear accessible labels; no provenance indicator differentiating extracted vs investigator-verified proposals. |
| **Connections** (`ConnectionsPage.tsx`) | Dark Cytoscape canvas `#090807` with low-contrast edges and overlapping labels; toolbar has 4 crowded selects + middle-dot stats; `Direct Record` vs `Inferred` lacks the unified solid/dashed provenance rule in the inspector and summary table; legend uses decorative ASCII (`───`, `- - -`); `td` uses `truncate` without focus-accessible full text. |
| **Anomalies** (`AnomaliesPage.tsx`) | 5 identical metric cards; pill soup (`High priority` + `Location & Time Conflict` + `Requires verification` + `Deterministic finding`); solid green/ochre/brick action buttons; no dashed vs solid left rule distinguishing automated from confirmed findings; raw `haversine_geotemporal_conflict` shown prominently. |
| **AI investigation** (`AIInvestigationPage.tsx`) | Sparkle decorative icon in empty state; arrow on button; 4 identical KPI cards with ALL-CAPS values (`VALID`, `ABSTAINED`, `ANSWERED`); 3-column card grid for epistemic tiers; `A3` internal label shown in metric title. |
| **Search** (`SearchPage.tsx`) | Separate duplicate assistant block styled differently from `AIInvestigationPage`; ALL-CAPS warning badge (`ABSTAINED — INSUFFICIENT EVIDENCE`); verbose citation validity pill; `1. Directly Extracted Facts` / `2.` / `4.` skips `3.`! |
| **Reports** (`ReportsPage.tsx`) | 3 competing generate buttons plus giant card header; duplicates all 6 Forensic Lab links in an "Adversarial & robustness supplements" grid; report items don't show clear separation preview of Automated vs Investigator-confirmed content. |
| **Evidence justification** (`EvidenceJustificationPage.tsx`) | Sparkle decorative icon in empty state; 4-column card grid; pill-dense cards; bottom deep-link bar duplicates navigation; `Policy: pol-v1.0-baseline` exposed without plain explanation. |
| **Investigator feedback** (`InvestigatorFeedbackPage.tsx`) | 5 identical metric cards; ALL-CAPS outcome codes (`ACCEPTED`, `NEEDS_CLARIFICATION`, `QUARANTINED_FOR_REVIEW`, `REJECTED`); dense side-by-side form; raw status enum strings (`awaiting_clarification`, `rejected_unrelated`). |
| **Feedback validation** (`FeedbackValidationPage.tsx`) | 4 cards + cramped donut box; raw enum dropdown values (`rejected_unrelated`, `quarantined_for_review`); ALL-CAPS outcome chips; `±48h DRIFT` shorthand; 7-dimension grid uses coloured card washes instead of calm border/rule indicators. |
| **Case disambiguation** (`CaseDisambiguationPage.tsx`) | 5 identical metric cards; jargon (`C(t)`, `Tier 1 / 2 / 3 / 4`, `PLAUSIBLE`, `REDUCED`, `CONTEXT_CONFLICT`) with no plain-language labels; long multi-case checkbox list. |
| **Adaptive reasoning** (`AdaptiveReasoningPage.tsx`) | 5 identical metric cards; numbered `01`–`08` pipeline tiles; `NO-OP / CONTROL`, `INITIAL PASS`, `GENUINE LOOP` ALL-CAPS pills; `CTR-*` contradictions duplicated inline with heavy amber borders. |
| **Intelligence dashboard** (`IntelligenceDashboardPage.tsx`) | Leaks `EvidenceSelectionDecision`, `pol-v1.0-baseline`, `non-RL`, `Qwen 2.5 1.5B weights frozen`, `Offline Pairwise Preference Linear Scorer`; repeats `LearningPerformancePanel` plus duplicate split cards. (Should be folded under `System status` tab with plain language.) |
| **Audit trail** (`AuditTrailPage.tsx`) | Card-wrapped header; 3 identical metric cards; raw JSON `details` dumped into table column; raw `datetime-local` dark picker mismatch; `Offset 0 · Showing 0 row(s)` mono footer. |
| **Hypothesis arena** (`HypothesisArenaPage.tsx`) | Inline boxed AI insight panel always expanded; `ACTIVE`, `UNVERIFIED HYPOTHESIS` ALL-CAPS badges; green/red solid buttons; 2-column identical card grid. |
| **Devil's advocate** (`DevilsAdvocatePage.tsx`) | Raw `CHL-*` provenance warning banner; ALL-CAPS `OPEN`, `MEDIUM`, `UNSUPPORTED_ASSUMPTION`; pill soup + solid coloured buttons; inline AI panel dominates top fold. |
| **Contradictions** (`ContradictionsPage.tsx`) | 3 identical metric cards; ALL-CAPS `HIGH`, `TIMESTAMP_CONFLICT`, `UNRESOLVED`; Side A / Side B comparison needs stronger contradiction left rule `#B3362D`; `within 1 minutes` raw backend description string shown verbatim (we render backend text faithfully). |
| **Evidence shadow** (`EvidenceShadowPage.tsx`) | 4 identical metric cards; raw `GAP-*` jargon; ALL-CAPS `HIGH`, `UNAVAILABLE_RECORD`, `CRITICAL`; pill soup + green/ochre action buttons. |
| **Crash test lab** (`CrashTestPage.tsx`) | ALL-CAPS warning (`NON-EVIDENTIARY SIMULATION WARNING`, `SIMULATED_OUTCOME`, `SOURCE_REMOVAL`, `TIMESTAMP_UNCERTAINTY`); 2×2 identical mode card grid; raw simulation jargon. |
| **Robustness report** (`RobustnessPage.tsx`) | Raw code properties (`hasUniversalTruthScore = false`, `corroborationCoverageRatio = count(...)`); 4 metric cards; `Leave-One-Out` table left-aligns numbers and applies `flex` directly to `<td>`. |
| **Dataset library** (`DatasetsPage.tsx`) | Misuses `StatusPill` (`Confirmed` / `Requires verification`) for training licence permission; card-wrapped header; clickable `<div>` cards instead of accessible table/buttons; `local_imported` shown raw. |
| **Sovereign AI & bench** (`SovereignAIPage.tsx`) | Misuses `StatusPill` (`Confirmed` / `Requires verification`) for Ollama availability and RAM fit; giant green/amber/gold button trio; `CW-SYNTH-ADVANCED-001` ID in primary button; `CaseweaveMark` used decoratively in header. (Should live under `System status` tab.) |
| **Learning & policy** (`LearningAdminPage.tsx`) | Heavy ML jargon (`OFFLINE PAIRWISE PREFERENCE LINEAR SCORER (NON-RL)`, `LogisticRegression`, `pol-v1.0-baseline`, `deterministic_evidence_scorer_baseline_v1`, `ACTIVE`); 5 identical metric cards. (Should live under `System status` tab with plain-language explanations.) |
| **Settings** (`SettingsPage.tsx`) | Huge 24 px shouting metric words (`MAIN`, `deterministic`, `DISABLED`, `127.0.0.1:8001`); mixed forms; raw `Optional (Not installed)` pills. (Should live under `System status` tab.) |
| **Modals & drawers** (`CreateCaseModal`, `EvidenceInspectorModal`, `SystemToolsDrawer`, `VideoEvidenceViewer`) | Dark modals without focus trap or return-focus; `EvidenceInspectorModal` stacks 4 badges on header and shows green verify button; `VideoEvidenceViewer` uses 4-up metric boxes and pill soup; `SystemToolsDrawer` overlaps role with `Settings` / `SovereignAI` / `LearningAdmin`. |

---

## 3. Design Decisions for Your Approval

Before coding, please confirm these 4 choices:

1. **Self-hosting IBM Plex Sans & IBM Plex Mono (offline):** Approved — install `@fontsource/ibm-plex-sans` and `@fontsource/ibm-plex-mono`, import only Latin weights `400`, `500`, and `600`, and verify zero remote requests in the built app.
2. **Complete mapping of all 28 existing pages (`SectionId`) to the compact 768 px sidebar:**
   - **Primary sidebar** (5 items with no active case; 14 items inside an active case — fits comfortably at `768 px` height without scrolling):
     - Always visible: `Overview`, `Cases`
     - Inside an active case only: `Evidence`, `Processing`, `Timeline`, `People`, `Connections`, `Anomalies`, `AI investigation`, `Search`, `Reports`
     - Bottom: `Audit trail`, `Dataset library`, `System status`
   - **Exact 28-page map (13 primary + 15 secondary = 28 existing `SectionId`s, plus 1 new default `Runtime & scorer` tab inside `System status`):**

     | Sidebar location | Highlighted parent | Tab label | Existing `SectionId` | Page component |
     |---|---|---|---|---|
     | Overview | `Overview` | — | `overview` | `OverviewPage.tsx` (or workspace overview when no case selected) |
     | Cases | `Cases` | — | `cases` | `CaseManagementPage.tsx` |
     | Evidence *(in case)* | `Evidence` | — | `evidence` | `EvidenceFilesPage.tsx` |
     | Processing *(in case)* | `Processing` | — | `processing` | `ProcessingCentrePage.tsx` |
     | Timeline *(in case)* | `Timeline` | — | `timeline` | `TimelinePage.tsx` |
     | People *(in case)* | `People` | — | `entities` | `PeopleEntitiesPage.tsx` |
     | Connections *(in case)* | `Connections` | — | `connections` | `ConnectionsPage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Anomalies | `anomalies` | `AnomaliesPage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Contradictions | `contradictions` | `ContradictionsPage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Hypotheses | `hypotheses` | `HypothesisArenaPage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Challenges | `challenges` | `DevilsAdvocatePage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Evidence gaps | `shadow` | `EvidenceShadowPage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Simulations | `crashtest` | `CrashTestPage.tsx` |
     | Anomalies *(in case)* | `Anomalies` | Robustness | `robustness` | `RobustnessPage.tsx` |
     | AI investigation *(in case)* | `AI investigation` | Ask | `ai-investigation` | `AIInvestigationPage.tsx` |
     | AI investigation *(in case)* | `AI investigation` | Justification | `justification` | `EvidenceJustificationPage.tsx` |
     | AI investigation *(in case)* | `AI investigation` | Feedback | `feedback` | `InvestigatorFeedbackPage.tsx` |
     | AI investigation *(in case)* | `AI investigation` | Validation | `feedback-validation` | `FeedbackValidationPage.tsx` |
     | AI investigation *(in case)* | `AI investigation` | Case matching | `disambiguation` | `CaseDisambiguationPage.tsx` |
     | AI investigation *(in case)* | `AI investigation` | Revisions | `adaptive-reasoning` | `AdaptiveReasoningPage.tsx` |
     | Search *(in case)* | `Search` | — | `search` | `SearchPage.tsx` |
     | Reports *(in case)* | `Reports` | — | `reports` | `ReportsPage.tsx` |
     | Audit trail | `Audit trail` | — | `audit` | `AuditTrailPage.tsx` |
     | Dataset library | `Dataset library` | — | `datasets` | `DatasetsPage.tsx` |
     | System status | `System status` | Runtime & scorer *(new default tab)* | `system-status` *(new shell tab)* | `SystemStatusPage.tsx` (replaces drawer; shows health, tools, scorer version, learning method & data splits in plain language) |
     | System status | `System status` | Settings | `settings` | `SettingsPage.tsx` |
     | System status | `System status` | Models & benchmarks | `sovereign` | `SovereignAIPage.tsx` |
     | System status | `System status` | Learning & policy | `learning-admin` | `LearningAdminPage.tsx` |
     | System status | `System status` | Metrics | `intelligence-dashboard` | `IntelligenceDashboardPage.tsx` |

   - Parent sidebar item stays highlighted on every child tab, all existing `SectionId`s restore cleanly from `sessionStorage`, and horizontal tab strips remain usable (wrapping or scrollable with visible focus) at `768 px` width.
3. **Overview when cases exist:** Approved — keep `activeCaseId = null` when nothing is saved in `sessionStorage` so Overview displays the **Recent cases** table and **Items needing attention** using only existing endpoints (`GET /api/cases` + `GET /api/cases/{id}/summary`, verified to return `counts.needs_review` and `top_findings`).
4. **Lint & test setup:** Approved — no ESLint or Vitest added. Verify with `tsc -b`, `vite build`, zero remote requests check, staging-DB click-through (`create case → upload evidence → process → review findings → generate report`), and screenshots at `1440 px` and `768 px`.

---

## 4. Design Tokens (WCAG AA Verified)

All tokens live in `frontend/src/index.css` as CSS custom properties, mapped into `frontend/tailwind.config.js`, and mirrored once in `frontend/src/tokens.ts` solely for Cytoscape canvas styling and SVG chart fills (which cannot read CSS variables directly inside canvas APIs). **Zero hard-coded hex values anywhere else.**

### Colour tokens & measured contrast ratios
| Token | Hex | Usage | Measured contrast |
|---|---|---|---|
| `--cw-canvas` | `#F5F6F8` | Page background, sidebar tint | — |
| `--cw-surface` | `#FFFFFF` | Panels, tables, controls, dialogs | — |
| `--cw-surface-alt` | `#EBEEF2` | Table sticky header, subtle row hover, selected sidebar row | Ink `14.07:1`, Secondary `5.48:1` |
| `--cw-ink` | `#17202E` | Primary text, headings, data values | On canvas `15.14:1`, on white `16.37:1` |
| `--cw-ink-secondary` | `#556070` | Labels, metadata, captions, nav idle | On canvas `5.90:1`, on white `6.38:1` |
| `--cw-ink-disabled` | `#667080` | Disabled labels (still readable + cursor/reason) | On canvas `4.63:1`, on white `5.01:1` |
| `--cw-border` | `#DCE0E6` | Panel borders, table dividers, hairlines | Decorative structural rule |
| `--cw-border-control` | `#828C9C` | Inputs, selects, checkboxes, secondary button borders | On white `3.40:1`, on canvas `3.14:1` (passes WCAG 1.4.11) |
| `--cw-accent` | `#1F4FA8` | Primary actions, active nav, selection, links, focus ring | On white `7.66:1`, white on accent `7.66:1`, on canvas `7.08:1` |
| `--cw-accent-hover` | `#183E87` | Primary button hover | White text `10.11:1` |
| `--cw-accent-soft` | `#EDF2FA` | Active row/tab/selection background | Accent text `6.81:1` |
| `--cw-confirmed` | `#1D7A55` | **Status only:** confirmed / verified / valid / ready | On white `5.29:1`, on tint `4.81:1` |
| `--cw-confirmed-bg` | `#EDF6F2` | Subtle status badge tint | `#1D7A55` text `4.81:1` |
| `--cw-review` | `#9A6200` | **Status only:** needs review / partial / uncertain / demo | On white `5.10:1`, on tint `4.73:1` |
| `--cw-review-bg` | `#FDF6E7` | Subtle status badge tint | `#9A6200` text `4.73:1` |
| `--cw-contradiction` | `#B3362D` | **Status only:** contradiction / failed / rejected / corrupted | On white `6.03:1`, on tint `5.37:1`, white on solid `6.03:1` |
| `--cw-contradiction-bg` | `#FBEFEE` | Subtle status badge tint | `#B3362D` text `5.37:1` |

*Forbidden:* Gradients, glassmorphism, glows, emoji, decorative icons, oversized heroes, all-caps eyebrow labels, identical card grids, fade-in-on-scroll, hover lift effects.

### Typography
- **UI font:** `IBM Plex Sans`, fallback `system-ui, sans-serif` (weights `400`, `500`, `600`).
- **Mono font:** `IBM Plex Mono`, fallback `ui-monospace, monospace` — **strictly only for hashes, IDs, file paths, and timestamps** (not counts, labels, or buttons).
- **Type scale:** `13 px` (table cells, nav, captions, badges), `14 px` (body default), `16 px` (section headings, dialog titles), `20 px` (case sub-page titles, key counts), `28 px` (primary page title). Sentence case everywhere.
- **Numeric alignment:** `tabular-nums` + right-alignment on all numeric table columns.

### Spacing, radius, elevation
- **8 px spacing grid** (`8`, `16`, `24`, `32`, `40`, `48 px`; `4 px` tight inline micro-gap inside controls/badges only).
- **Radius:** `6 px` on controls (buttons, inputs, selects, badges, nav items); `8 px` on panels, tables, dialogs.
- **Elevation:** Flat separation via spacing and `1 px` `--cw-border` hairlines. Subtle shadow (`0 8px 24px rgba(23, 32, 46, 0.12)`) **only** on menus, popovers, drawers, and dialogs.
- **Motion:** Colour/border transitions only (`120 ms`); wrapped in `@media (prefers-reduced-motion: reduce)` disabling transitions and spins.

### Signature Element: Provenance Treatment
One consistent structural device across **findings/anomalies, timeline, connections, hypotheses, challenges, contradictions, evidence gaps, and reports preview**:

```
Automated (machine-generated)          Investigator-confirmed
┊ Automated  · Rule-based check        │ Confirmed · A. Sharma · 20 Dec 2026, 20:42
┊ Two files show locations 25.3 km...  │ Two files show locations 25.3 km...
  (2px dashed #828C9C / #9A6200          (2px solid #1D7A55 left rule)
   or #B3362D left rule)
```

- **Automated:** `2px dashed` left rule (`--cw-border-control`, or `--cw-contradiction` when conflicting/high-priority, `--cw-review` when uncertain) + small text label `Automated` (never colour alone; optionally paired with source kind like `Rule-based`, `Local AI`, `Simulation — not evidence`, `Inferred link`).
- **Investigator-confirmed:** `2px solid` left rule (`--cw-confirmed`) + text label `Confirmed` + reviewer name and formatted timestamp **only when `reviewed_by` / `reviewed_at` exists in the backend response**.
- **Rejected / Dismissed:** `2px solid` left rule (`--cw-contradiction`) + `Rejected` + reviewer/timestamp if present.
- **Needs further review:** `2px dashed` left rule (`--cw-review`) + `Needs review` + reviewer/timestamp if present.
- Never relies on colour alone: border style (dashed vs solid) + explicit text label always travel together.

---

## 5. Shared Component Library

Build under `frontend/src/components/ui/` (replacing fragmented ad-hoc styling):

| Component | Purpose & states |
|---|---|
| `Button` | Variants: `primary` (`#1F4FA8`), `secondary` (white + `--cw-border-control`), `ghost`, `danger` (only for reject/delete confirmations). Sizes: `sm`, `md`. Loading spinner (reduced-motion safe), disabled state with `title` / helper reason. |
| `Input`, `Select`, `Textarea`, `Checkbox` | Light surface, `6 px` radius, `--cw-border-control`, visible `2 px` `--cw-accent` focus ring + `2 px` offset, inline label + error + helper text. |
| `Panel` | White `#FFFFFF`, `1 px solid #DCE0E6`, `8 px` radius, optional header slot (title, description, actions) + divider. No shadows. |
| `Badge` | Sentence-case status pill using **only** semantic status tokens or neutral grey (`active`, `archived`, `synthetic demo`, `non-status` neutral tags for dataset licences/runtime). Never abuses `Confirmed` for hardware/licence state. |
| `DataTable` | Sticky `#EBEEF2` header, clear hover `#F5F6F8` and selected `#EDF2FA` row states, right-aligned numeric columns, truncation with full value on `title` + keyboard focus reveal, built-in loading / empty (with next-step action!) / error states. |
| `Dialog` / `Drawer` | White surface, `8 px` radius, subtle backdrop & shadow, `Escape` closes, **focus trap + return focus on close**, labelled header, footer actions. Replaces `window.confirm` with `ConfirmDialog`. |
| `EmptyState` | Honest plain-language message + what to do next + optional action button. No decorative sparkles or fake metrics. |
| `ProvenanceBlock` | The signature dashed-vs-solid left rule wrapper with explicit label (`Automated` / `Confirmed` / `Rejected` / `Needs review` / `Simulated — not evidence`), optional reviewer & timestamp (shown strictly if provided), and supporting evidence ID chips. |
| `HashValue` | Shortened `IBM Plex Mono` SHA-256 (`12 chars` + ellipsis), full value on hover/focus, **labelled Copy button** with transient `Copied` state (and clipboard fallback). |
| `SubNav` | Calm horizontal underline tab strip (`aria-label`, keyboard arrow/Tab support) for secondary views inside `Anomalies`, `AI investigation`, and `System status`. |
| `PageHeader` | Consistent open header (`28 px` title, optional case ID/demo badge, 1-line plain description, right-aligned actions). Replaces mixed boxed vs unboxed headers. |
| `ProgressBar` | Clean inline Case / Upload / Analyse / Findings / Report bar shown **only inside an active case**, reflecting real case counts/statuses (no numbers `01`–`05`!). |
| `InlineAlert` | Accessible `role="alert"` / `role="status"` banner for error, warning, info, success, and staging DB notice. |
| `CaseweaveMark` | Crisp monochrome + `#1F4FA8` geometric `CW` mark (18–24 px) for light sidebar and updated inline SVG favicon. |
| `SvgCharts` & `ConnectionsGraph` | Updated to consume `tokens.ts` light palette (`#FFFFFF` canvas, `#17202E` labels, solid `#1F4FA8` direct edges, dashed `#556070` inferred edges, `#B3362D` conflicts). |

---

## 6. Wireframes

### A. App shell (1440 px, fits at 768 px height; sidebar collapses to drawer < 1024 px)
```
┌──────────────────────┬───────────────────────────────────────────────────────┐
│ [CW] CaseWeave       │ Case • Upload • Analyse • Findings • Report  [Action] │ ← bar ONLY inside a case
│ ┌──────────────────┐ ├───────────────────────────────────────────────────────┤
│ │ All cases      ▾ │ │                                                       │
│ └──────────────────┘ │   Main content (max-width 1360 px, left-aligned,      │
│                      │   24–32 px padding, #F5F6F8 canvas)                   │
│ Overview             │                                                       │
│ Cases                │                                                       │
│                      │                                                       │
│ Case (only w/ case)  │                                                       │
│   Evidence           │                                                       │
│   Processing         │                                                       │
│   Timeline           │                                                       │
│   People             │                                                       │
│   Connections        │                                                       │
│   Anomalies          │                                                       │
│   AI investigation   │                                                       │
│   Search             │                                                       │
│   Reports            │                                                       │
│                      │                                                       │
│ ──────────────────── │                                                       │
│ Audit trail          │                                                       │
│ Dataset library      │                                                       │
│ System status        │                                                       │
└──────────────────────┴───────────────────────────────────────────────────────┘
  232 px fixed (≥1024)    Height budget at 768 px:
  Slide-over drawer <1024  brand+switcher (~104px) + 11 nav (~352px) +
                           bottom 3 (~112px) + padding (~40px) = ~608 px ✓
```
*(No header progress bar when no case is selected; on mobile/tablet `< 1024 px`, a compact top bar holds the menu button, product name, and active case name.)*

### B. Overview — no cases
```
┌──────────────────────────────────────────────────────────────────────────────┐
│  CaseWeave                                                                   │
│  Examine digital evidence, reconstruct timelines, and review findings        │
│  before writing a report.                                                    │
│                                                                              │
│  [ Create investigation ]   [ Open demo case ]                               │
│                                                                              │
│  Offline, stored on this computer                                            │
└──────────────────────────────────────────────────────────────────────────────┘
```
*(No 01–04 grid, no pitch paragraph, no right-hand jargon card, no repeated links, no stepper.)*

### C. Overview — with cases (no active case selected)
```
Overview                                            [ Create investigation ]
───────────────────────────────────────────────────────────────────────────────

Recent cases                                                    View all cases
┌──────────────────────────────┬──────────┬──────────┬──────────┬─────────────┐
│ Name                         │ Status   │ Evidence │ To review│ Last active │
├──────────────────────────────┼──────────┼──────────┼──────────┼─────────────┤
│ Mall Theft Investigation     │ Active   │        7 │       12 │ 23 Dec 2026 │
│ CW-DEMO-001 · Synthetic demo │          │          │          │             │
└──────────────────────────────┴──────────┴──────────┴──────────┴─────────────┘

Items needing attention
┌──────────────────────────────────────────────────────────────────────────────┐
│ ┊ Automated · Mall Theft Investigation (CW-DEMO-001)                [Review] │
│ ┊ Two files show locations 25.3 km apart within 0.8 min                      │
│ ┊ High priority · Needs verification · EVD-DEMO-003, EVD-DEMO-004            │
├──────────────────────────────────────────────────────────────────────────────┤
│ ┊ Automated · Mall Theft Investigation (CW-DEMO-001)                [Review] │
│ ┊ Conflicting places for MH-12-XY-4821 within 1 min                          │
└──────────────────────────────────────────────────────────────────────────────┘
```
*(If a case has no unreviewed findings, shows an honest empty line: "No items awaiting review.")*

### D. Evidence page
```
Evidence                                                       [ Analyse (N) ]
Original files stay sealed with SHA-256 checksums. Analysis runs on copies.
───────────────────────────────────────────────────────────────────────────────
┌─ Upload bar (compact when files exist; larger empty state when 0 files) ────┐
│  Drop files here, or  [ Browse files ]  [ Browse folder ]  Supported formats│
└──────────────────────────────────────────────────────────────────────────────┘

[ Filter by name, format, hash, or status ]
┌─────────────────────────┬────────┬────────────────────┬──────────┬──────────┐
│ File                    │ Size   │ SHA-256            │ Status   │ Action   │
├─────────────────────────┼────────┼────────────────────┼──────────┼──────────┤
│ loading_bay_photo.jpg   │ 7.2 KB │ 74ae9d7a8a59… [⧉]  │ Analysed │ [Inspect]│
│ EVD-DEMO-004 · JPEG     │        │                    │          │          │
├─────────────────────────┼────────┼────────────────────┼──────────┼──────────┤
│ corrupted_cctv_clip.mp4 │   41 B │ 6e80ec503aec… [⧉]  │ Failed   │ [Inspect]│
│ EVD-DEMO-007 · MP4      │        │                    │          │          │
└─────────────────────────┴────────┴────────────────────┴──────────┴──────────┘
```

### E. Timeline page (grouped by day, contradictions unmistakable)
```
Timeline                                                 11 events · 1 missing
───────────────────────────────────────────────────────────────────────────────
[ Search keyword, location, or file ]  [ All formats ▾ ]  [ ] Uncertain only
                                                          [ ] Contradictions

20 December 2026                                                      9 events
───────────────────────────────────────────────────────────────────────────────
  19:30:15 +05:30   ┊ Automated · Call record                 [cdr_records.csv]
                    ┊ Call between +91-9876543210 and +91-9822011223
                    ┊ Central Mall Perimeter

  20:14:00 +05:30   ┊ Automated · Contradiction               [incident.pdf]
  (red dashed rule) ┊ Vehicle MH-12-XY-4821 observed at Central Mall Loading
                    ┊ Bay B2. Conflicts with 20:15:00 reading 25.3 km away.
                    ┊ [Compare contradiction]

  20:15:00 +05:30   │ Confirmed · Lead Investigator · 20 Dec  [gps_tracker.csv]
  (green solid rule)│ GPS point at North Highway Toll Plaza.
```

### F. System status (consolidated bottom nav view)
Sub-nav tabs: `Runtime & scorer` | `Settings` | `Models & benchmarks` | `Learning & policy` | `Metrics`
- **`Runtime & scorer`:**
  - Storage & privacy (`Offline, stored on 127.0.0.1:8001`, database mode).
  - **Evidence ranking details** (moved from Overview, with plain-language explanations next to backend values):
    - *Ranking ruleset version* (`pol-v1.0-baseline`) — "The current set of fixed scoring rules used to prioritise which evidence appears first."
    - *How it learns* (`Linear scorer — does not use reinforcement learning`) — "Compares pairs of verified examples offline using a simple weighted formula. It does not change itself automatically or alter language model weights."
    - *Evaluation split* (`Case-disjoint` / `Leakage flagged`) — "Records from the same case never appear in both training and test sets, so checks measure performance on unseen cases."
  - Local tool readiness table (OCR, FFmpeg, FFprobe, Whisper) with honest `Ready` / `Weights pending` / `Not installed` badges (neutral grey or status tint, never `"Confirmed"`).
  - Recent activity log preview with link to `Audit trail`.

---

## 7. Order of Work (after approval)

1. **Fonts & tokens:** Self-host IBM Plex Sans & IBM Plex Mono (400/500/600), update `index.html` (remove `dark` class, light favicon), `tailwind.config.js`, `src/index.css`, create `src/tokens.ts`.
2. **Shared UI primitives (`src/components/ui/`):** `Button`, `Input`/`Select`/`Textarea`/`Checkbox`, `Panel`, `Badge`, `DataTable`, `Dialog`/`ConfirmDialog`/`Drawer`, `EmptyState`, `ProvenanceBlock`, `HashValue`, `SubNav`, `PageHeader`, `ProgressBar`, `InlineAlert`, plus updated `CaseweaveMark`, `InfoTip`, `ErrorBoundary`, `StatusPill`, `SvgCharts`.
3. **App shell (`src/App.tsx`):** New compact sidebar (exact item list, fits 768 px height, collapses below 1024 px), case-only progress bar, clean welcome state, workspace-level Overview routing, consistent modals (`CreateCaseModal`, `EvidenceInspectorModal` with `HashValue` copy, `VideoEvidenceViewer`).
4. **Core pages (screenshot at 1440 & 768 px after each, fix before moving on):**
   1. `OverviewPage` (no cases, with cases table + attention items, inside a case)
   2. `CaseManagementPage` (sticky table, right-aligned numbers, `ConfirmDialog` for delete/archive)
   3. `EvidenceFilesPage` (compact upload bar, `HashValue` copy button, sticky table, honest states)
   4. `ProcessingCentrePage`
   5. `TimelinePage` (grouped by day, contradictions highlighted, provenance rules)
   6. `PeopleEntitiesPage`
   7. `ConnectionsPage` + light `ConnectionsGraph` (solid direct vs dashed inferred, provenance inspector)
   8. `AnomaliesPage` (provenance rules, sub-nav strip to lab views)
   9. `AIInvestigationPage` (sub-nav strip to justification/feedback/validation/disambiguation/revisions)
   10. `SearchPage` (consistent assistant block + fixed numbering)
   11. `ReportsPage` (clear Automated vs Confirmed separation, clean export list)
5. **Secondary case views (screenshot at 1440 & 768 px):**
   12. `ContradictionsPage`, `HypothesisArenaPage`, `DevilsAdvocatePage`, `EvidenceShadowPage`, `CrashTestPage`, `RobustnessPage`
   13. `EvidenceJustificationPage`, `InvestigatorFeedbackPage`, `FeedbackValidationPage`, `CaseDisambiguationPage`, `AdaptiveReasoningPage`
6. **Bottom global views (screenshot at 1440 & 768 px):**
   14. `AuditTrailPage`
   15. `DatasetsPage` (fix licence badges)
   16. `SystemStatusPage` (new consolidated shell hosting `Runtime & scorer` + plain-language scorer details + `SettingsPage` + `SovereignAIPage` + `LearningAdminPage` + `IntelligenceDashboardPage`)
7. **Cleanup & verification:** Remove obsolete dark CSS utilities (`cw-input-dark`, `cw-legacy-surface`, unused `MetricCard` / `SystemToolsDrawer` styles), run hex-literal audit (0 outside token files) + remote-URL audit (0) + `1920`, `1440`, `1280`, `768 px` spot checks + keyboard focus checks + `tsc -b` & `npm run build` & available backend tests. Report results honestly.

---

## 8. Risks & Constraints

- **No backend changes:** `CaseRecord` has `anomaly_count` (total) rather than unreviewed count, so Overview's "Items to review" fetches `GET /api/cases/{id}/summary` for recent cases (graceful `—` fallback on error).
- **Large dataset lists / tables:** `AuditTrailPage`, `TimelinePage`, and `ConnectionsPage` can contain hundreds of rows; keep existing backend pagination/limits and ensure sticky headers + keyboard focus remain crisp.
- **Staging backend banner:** During verification against a staging DB, keep the top `role="status"` staging banner subtle and clear so it never masquerades as an error.
- **Existing uncommitted changes:** `git status` shows prior uncommitted dark-theme edits in `frontend/`; changes will build cleanly on top of the current working tree without touching `backend/`, `contracts/`, or `data/`.

---

Please review this plan and reply to approve (or adjust) the **4 decisions in Section 3**. Once you confirm, I will begin with fonts, tokens, and shared components.
