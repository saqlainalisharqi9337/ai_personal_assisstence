import { createContext, useContext, useEffect, useState } from "react";

const ThemeContext = createContext(null);

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem("smart_ai_theme");
    return saved === "light" ? "light" : "dark";
  });

  const [autoSpeak, setAutoSpeak] = useState(() => {
    return localStorage.getItem("smart_ai_autospeak") === "true";
  });

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
    localStorage.setItem("smart_ai_theme", theme);
  }, [theme]);

  useEffect(() => {
    localStorage.setItem("smart_ai_autospeak", String(autoSpeak));
  }, [autoSpeak]);

  const toggleTheme = () => setTheme((prev) => (prev === "dark" ? "light" : "dark"));

  return (
    <ThemeContext.Provider value={{ theme, setTheme, toggleTheme, autoSpeak, setAutoSpeak }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}
