/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
      },
      colors: {
        navy: {
          950: "#050b16",
          900: "#0a1628",
          850: "#0e1d36",
          800: "#122444",
          700: "#1a335c",
          600: "#24477e",
        },
      },
      boxShadow: {
        glow: "0 0 28px -6px rgba(59, 130, 246, 0.35)",
      },
    },
  },
  plugins: [],
};
