import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

const KEY = "mediscan.theme";
const read = () => { try { return localStorage.getItem(KEY); } catch { return null; } };

export function ThemeToggle() {
  const [theme, setTheme] = useState<"dark" | "light">(() => (read() === "light" ? "light" : "dark"));
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(KEY, theme); } catch { /* stockage indisponible */ }
  }, [theme]);
  return (
    <button className="btn ghost sm" type="button" aria-label={theme === "dark" ? "Passer au thème clair" : "Passer au thème sombre"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
      {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
    </button>
  );
}
