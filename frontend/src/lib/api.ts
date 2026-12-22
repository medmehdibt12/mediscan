/** Client HTTP minimal. Le jeton est conservé dans localStorage : simple, mais lisible par un script injecté (XSS) ;
 *  la page n'inclut aucun script tiers et FastAPI envoie des en-têtes restrictifs. */
const TOKEN_KEY = "mediscan.token";

export const token = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set: (t: string) => { try { localStorage.setItem(TOKEN_KEY, t); } catch { /* stockage indisponible */ } },
  clear: () => { try { localStorage.removeItem(TOKEN_KEY); } catch { /* idem */ } },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export function errorText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: string }).msg) : "")).filter(Boolean).join(" ");
  return "Erreur de requête";
}

async function request<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  const t = token.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  } catch {
    throw new ApiError(0, "Serveur injoignable. Vérifiez que le backend est démarré.");
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && t) window.dispatchEvent(new Event("mediscan:expired"));
    throw new ApiError(res.status, errorText((data as { detail?: unknown }).detail));
  }
  return data as T;
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  patch: <T>(p: string, b: unknown) => request<T>("PATCH", p, b),
  put: <T>(p: string, b: unknown) => request<T>("PUT", p, b),
  del: <T = void>(p: string) => request<T>("DELETE", p),
  upload: <T>(p: string, file: File) => { const f = new FormData(); f.append("file", file); return request<T>("POST", p, undefined, f); },
};
