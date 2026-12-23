/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        forensic: {
          base: "#080c13",
          shell: "#0c1320",
          surface: "#101929",
          elevated: "#162236",
          inset: "#090f1a",
          border: "#1f2f47",
          "border-strong": "#2d415f",
          cyan: "#22d3ee",
          teal: "#14b8a6",
          blue: "#3b82f6",
        },
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "Monaco", "monospace"],
      },
    },
  },
  plugins: [],
};
