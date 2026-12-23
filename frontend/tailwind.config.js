/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "var(--cw-canvas)",
        surface: "var(--cw-surface)",
        "surface-alt": "var(--cw-surface-alt)",
        ink: "var(--cw-ink)",
        "ink-secondary": "var(--cw-ink-secondary)",
        "ink-disabled": "var(--cw-ink-disabled)",
        border: "var(--cw-border)",
        "border-control": "var(--cw-border-control)",
        accent: {
          DEFAULT: "var(--cw-accent)",
          hover: "var(--cw-accent-hover)",
          soft: "var(--cw-accent-soft)",
        },
        confirmed: {
          DEFAULT: "var(--cw-confirmed)",
          bg: "var(--cw-confirmed-bg)",
          border: "var(--cw-confirmed-border)",
        },
        review: {
          DEFAULT: "var(--cw-review)",
          bg: "var(--cw-review-bg)",
          border: "var(--cw-review-border)",
        },
        contradiction: {
          DEFAULT: "var(--cw-contradiction)",
          hover: "var(--cw-contradiction-hover)",
          bg: "var(--cw-contradiction-bg)",
          border: "var(--cw-contradiction-border)",
        },
      },
      fontFamily: {
        sans: [
          '"IBM Plex Sans"',
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          '"Segoe UI"',
          "sans-serif",
        ],
        mono: [
          '"IBM Plex Mono"',
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Consolas",
          "monospace",
        ],
      },
      fontSize: {
        "cw-13": ["13px", { lineHeight: "1.45" }],
        "cw-14": ["14px", { lineHeight: "1.5" }],
        "cw-16": ["16px", { lineHeight: "1.4" }],
        "cw-20": ["20px", { lineHeight: "1.3" }],
        "cw-28": ["28px", { lineHeight: "1.2" }],
      },
      borderRadius: {
        control: "6px",
        panel: "8px",
      },
      boxShadow: {
        overlay: "0 8px 24px rgba(23, 32, 46, 0.12), 0 2px 6px rgba(23, 32, 46, 0.06)",
      },
      spacing: {
        sidebar: "232px",
      },
    },
  },
  plugins: [],
};
