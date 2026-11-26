/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      colors: {
        dark: {
          canvas: "var(--bg-canvas)",
          sidebar: "var(--bg-sidebar)",
          card: "var(--bg-card)",
          "card-hover": "var(--bg-card-hover)",
          inset: "var(--bg-inset)",
          subtle: "var(--bg-subtle)",
          border: "var(--border-default)",
          "border-subtle": "var(--border-subtle)",
          primary: "var(--text-primary)",
          secondary: "var(--text-secondary)",
          muted: "var(--text-muted)",
        },
      },
      animation: {
        "fade-in": "fadeIn 0.18s ease-out forwards",
        "spin-slow": "spin 3s linear infinite",
      },
    },
  },
  plugins: [],
};
