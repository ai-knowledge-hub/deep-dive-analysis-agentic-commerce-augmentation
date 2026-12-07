/** Compare the browser destination, not Next's internal listener hostname. */
export function sameOrigin(request: Request, requireOrigin = false): boolean {
  if (request.headers.get("sec-fetch-site") === "cross-site") return false;
  const origin = request.headers.get("origin");
  if (!origin) return !requireOrigin;
  const listener = new URL(request.url);
  // Host is the browser destination. Forwarded-host overrides are not trusted.
  const destination = request.headers.get("host") ?? listener.host;
  try {
    const parsed = new URL(origin);
    return ["http:", "https:"].includes(parsed.protocol)
      && parsed.protocol === listener.protocol && parsed.host === destination;
  } catch { return false; }
}
