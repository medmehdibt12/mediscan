import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { AuthProvider } from "./lib/auth";
import { ConfirmerProvider } from "./lib/confirmer";
import { ToastProvider } from "./lib/toast";
import "@fontsource-variable/readex-pro/wght.css";      // police locale (latin et arabe), aucune requête externe
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/pages.css";

try { document.documentElement.dataset.theme = localStorage.getItem("mediscan.theme") === "dark" ? "dark" : "light"; } catch { /* thème par défaut */ }

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, "")}>
      <ToastProvider>
        <ConfirmerProvider>
          <AuthProvider>
            <App />
          </AuthProvider>
        </ConfirmerProvider>
      </ToastProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
