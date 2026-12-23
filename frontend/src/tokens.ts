/**
 * Single JS/TS token mirror for canvas/SVG APIs (Cytoscape, chart strokes/fills)
 * that cannot consume CSS custom properties directly. Keep in sync with src/index.css.
 */
export const TOKENS = {
  canvas: "#F5F6F8",
  surface: "#FFFFFF",
  surfaceAlt: "#EBEEF2",
  ink: "#17202E",
  inkSecondary: "#556070",
  inkDisabled: "#667080",
  border: "#DCE0E6",
  borderControl: "#828C9C",
  accent: "#1F4FA8",
  accentHover: "#183E87",
  accentSoft: "#EDF2FA",
  confirmed: "#1D7A55",
  confirmedBg: "#EDF6F2",
  review: "#9A6200",
  reviewBg: "#FDF6E7",
  contradiction: "#B3362D",
  contradictionBg: "#FBEFEE",
  fontSans: '"IBM Plex Sans", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
  fontMono: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
} as const;
