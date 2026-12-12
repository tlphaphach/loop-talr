/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#FFFDF5",
        card: "#FFFFFF",
        hero: "#FFF7D6",
        "hero-border": "#F5DC7A",
        "warm-border": "#EDE1B8",
        sunny: "#FFD820",
        "sunny-hover": "#F8B008",
        "sunny-soft": "#FFE16E",
        ink: "#101028",
        "ink-secondary": "#202048",
        "ink-muted": "#535070",
        coral: "#F83848",
        "coral-bg": "#FFE8EA",
        "coral-text": "#B81D2B",
        periwinkle: "#6373D9",
        "periwinkle-bg": "#EEF0FF",
        "periwinkle-text": "#33419E",
        sage: "#10B981",
        "sage-bg": "#ECFDF5",
        "sage-text": "#065F46",
        "sage-border": "#A7F3D0",
        "logo-dark": "#101028",
      },
      fontFamily: {
        sans: ['"Be Vietnam Pro"', "ui-sans-serif", "system-ui", "sans-serif"],
      },
      boxShadow: {
        soft: "0 4px 16px rgba(16, 16, 40, 0.05)",
        "soft-hover": "0 8px 24px rgba(16, 16, 40, 0.08)",
      },
    },
  },
  plugins: [],
};
