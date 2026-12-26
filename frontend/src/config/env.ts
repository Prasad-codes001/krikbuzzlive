const trimSlash = (val: string) => val.replace(/\/+$/, "");

export const API_BASE_URL = trimSlash(process.env.REACT_APP_API_BASE_URL || "");

export function getApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export function getWsUrl(matchId: string, since: number): string {
  const explicit = trimSlash(process.env.REACT_APP_WS_BASE_URL || "");
  let base = explicit;

  if (!base) {
    if (API_BASE_URL) {
      base = API_BASE_URL.replace(/^http/i, "ws");
    } else if (typeof window !== "undefined") {
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      base = `${protocol}//${window.location.host}`;
    }
  }

  const params = new URLSearchParams({
    matchId,
    since: String(Math.max(0, since)),
  });

  return `${base}/ws?${params.toString()}`;
}
