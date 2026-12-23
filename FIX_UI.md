# Finish the CaseWeave redesign

The new shell, sidebar, Overview, System status and dialog look right. Keep them. Many page bodies still use the old dark theme, so the app looks like two products mixed together. Finish the migration on **every page and tab**, not only the ones listed here.

Follow REDESIGN.md and DESIGN_PLAN.md. Change the frontend only, keep all features working, use the staging database, and never touch data/caseweave_v2.db.

## Problems seen in screenshots

**Dark blocks (fix first)**
- Evidence: the upload panel, drop zone, inventory panel, table header and rows are black.
- Contradictions: the AI analysis box, three stat cards, conflict cards, Side A and Side B boxes and the "Show formatting/TZ checks" control are black.
- AI investigation: the suggested questions are black pills.

All of these become white surfaces with a 1px token border, or plain canvas. No dark fills anywhere. Do not just swap black for white and keep boxes inside boxes: remove containers that add nothing.

**Unreadable text**
- "Contradiction Explorer", "AI Investigation" and "Ready for Evidence-Grounded Investigation" are pale cream on a light background and almost invisible.
- The case ID, "Synthetic case data" badge, checkbox labels and helper text are too faint.

All text must meet WCAG AA.

**Old styles left over**
- Tan buttons (Browse Files, Investigate, Evidence Justification, Inspect) and the green "Re-analyse All Evidence" button. Use the shared Button: one primary per view, the rest secondary.
- The heavy dark divider under page headers.
- The dashed box around AI analysis. Use the provenance block with a dashed left rule. A dashed border on the file drop zone is fine.

## Make the pages neat
- One page header pattern everywhere: title, one short sentence, actions on the right. Put section tabs **below** the title, not above it.
- Evidence: a compact drop zone (about 160px high, smaller once files exist), then the table directly on one surface. Columns align, the SHA-256 has a copy button, long findings clamp to two lines with the full text available.
- Contradictions: replace the three large stat cards with one summary line. Each conflict is one card: severity and status badges, title, explanation, then Side A and Side B as two columns separated by a thin line. Stack them on narrow screens.
- AI investigation: suggested questions are a simple list of secondary buttons. The empty state is short and has no sparkle icon.
- Badges show readable text ("Timestamp conflict", "High", "Unresolved"), not TIMESTAMP_CONFLICT or all caps. Change display labels only, never stored values.
- Use plain copy. Remove phrases such as "4-tier epistemic separation" and "substantive conflicts / noise", without overstating what the system does.
- Format structured timestamp fields consistently and keep the timezone. Do not rewrite evidence text or imply a timezone that is unknown.
- System status: fix the tool table's corners and border so it sits cleanly inside its panel.

## How to work
1. List every route and tab, and search for hard-coded colours, inline styles and old class names. Show me the count per file.
2. Fix shared components first, then migrate page by page: Evidence, Contradictions, AI investigation, then all the rest. Commit after each page.
3. Map each old colour to a token by meaning. Do not bulk find-and-replace.
4. Screenshot every page and tab at 1440 and 768 px with seeded staging data, including empty, loading, error, result, drawer and dialog states. Look at each screenshot and fix what is wrong before moving on.

## Done means
- No hex, rgb or named colours outside the token file (show the search result).
- No dark panels, tan or old green buttons, or low-contrast text on any route.
- tsc -b and vite build pass.
- Click-through works: create case, upload, process, review findings, generate report.
- A final table lists every route and tab with: migrated, screenshot checked, anything not verified.

Do not stop after the first few pages. Do not say a page is done unless you have looked at its screenshot.
