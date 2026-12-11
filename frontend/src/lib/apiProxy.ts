/**
 * Server-side proxy used by `app/api/[...path]/route.ts`.
 *
 * In the container image the browser talks to this Next.js server (NEXT_PUBLIC_API_URL=/api/v1) and the
 * server forwards to the FastAPI backend at BACKEND_INTERNAL_URL. GET and HEAD are forwarded for every
 * /v1 path. Writes (POST, PATCH, DELETE) are forwarded only for the user-data routes in WRITE_ROUTES
 * (watchlists #190, trade journal #191) and the read-only strategy lab audit (#153); every other write gets a 405 `{ detail }` until the backend has
 * an admin token. Forwarded writes must come from the same origin, carry at most WRITE_BODY_LIMIT bytes
 * of JSON, and never carry cookies or Authorization upstream.
 *
 * Environment (read per request, so it works with container env as well as build args):
 * - BACKEND_INTERNAL_URL: backend origin, default http://localhost:8000 (no trailing path).
 * - BACKEND_PROXY_TIMEOUT_MS: upstream timeout, default 60000.
 */

export const ALLOWED_METHODS = ['GET', 'HEAD'] as const;
export const WRITE_METHODS = ['POST', 'PATCH', 'DELETE'] as const;
type WriteMethod = (typeof WRITE_METHODS)[number];

/** Largest write body forwarded, measured on the bytes actually read (Content-Length is not trusted). */
export const WRITE_BODY_LIMIT = 16 * 1024;

const ID = '[1-9][0-9]{0,17}';
const SYMBOL = '[A-Za-z0-9][A-Za-z0-9.\\-]{0,19}';

/** Anchored method + path allow-list for writes, matched against the joined /v1/... path. */
const WRITE_ROUTES: ReadonlyArray<{ pattern: RegExp; methods: readonly WriteMethod[] }> = [
  { pattern: new RegExp('^/v1/watchlists$'), methods: ['POST'] },
  { pattern: new RegExp(`^/v1/watchlists/${ID}$`), methods: ['PATCH', 'DELETE'] },
  { pattern: new RegExp(`^/v1/watchlists/${ID}/items$`), methods: ['POST'] },
  { pattern: new RegExp(`^/v1/watchlists/${ID}/items/${SYMBOL}$`), methods: ['DELETE'] },
  { pattern: new RegExp('^/v1/journal/trades$'), methods: ['POST'] },
  { pattern: new RegExp(`^/v1/journal/trades/${ID}$`), methods: ['PATCH', 'DELETE'] },
  // Read-only on the backend; POST only because the strategy lab (#153) sends its rules as a JSON body.
  { pattern: new RegExp('^/v1/lab/audit$'), methods: ['POST'] },
];

/** True when this method may be forwarded for this path (segments as Next decodes them). */
export function isWriteAllowed(method: string, segments: readonly string[]): boolean {
  const path = `/${segments.join('/')}`;
  return WRITE_ROUTES.some(
    (route) => (route.methods as readonly string[]).includes(method) && route.pattern.test(path),
  );
}

/** Only the contract's versioned API is exposed (not /docs, /openapi.json, /health, ...). */
const ALLOWED_FIRST_SEGMENT = 'v1';

const DEFAULT_BACKEND_URL = 'http://localhost:8000';
const DEFAULT_TIMEOUT_MS = 60_000;

// Allow-lists on purpose: cookies (e.g. the Cloudflare Access session) and Authorization must never reach the
// backend, and hop-by-hop / encoding headers must not be copied across the two HTTP hops.
const FORWARDED_REQUEST_HEADERS = ['accept', 'accept-language', 'if-none-match', 'if-modified-since'] as const;
const FORWARDED_RESPONSE_HEADERS = [
  'content-type',
  'cache-control',
  'etag',
  'last-modified',
  'expires',
  'content-language',
] as const;

export function json(status: number, body: { detail: string }, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...headers },
  });
}

export function methodNotAllowed(): Response {
  return json(
    405,
    { detail: 'Method not allowed: this proxy only forwards GET and HEAD requests here' },
    { allow: ALLOWED_METHODS.join(', ') },
  );
}

function hostOf(value: string | null): string | null {
  if (!value) return null;
  try {
    return new URL(value).host.toLowerCase();
  } catch {
    return null;
  }
}

/**
 * Same-origin check for writes: Origin (or Referer when Origin is absent) must name this host. The host
 * is the Host header, or X-Forwarded-Host when a proxy in front (Cloudflare tunnel) rewrote Host.
 */
export function isSameOrigin(request: Request): boolean {
  const source = hostOf(request.headers.get('origin')) ?? hostOf(request.headers.get('referer'));
  if (!source) return false;
  const hosts = new Set<string>();
  const host = request.headers.get('host');
  if (host) hosts.add(host.toLowerCase());
  const forwarded = request.headers.get('x-forwarded-host');
  if (forwarded) hosts.add(forwarded.split(',')[0].trim().toLowerCase());
  if (hosts.size === 0) {
    const own = hostOf(request.url);
    if (own) hosts.add(own);
  }
  return hosts.has(source);
}

function isJson(contentType: string | null): boolean {
  return contentType !== null && contentType.split(';')[0].trim().toLowerCase() === 'application/json';
}

/** Reads at most `limit` bytes; null when the body is larger (the rest is not read). */
async function readCapped(request: Request, limit: number): Promise<Uint8Array<ArrayBuffer> | null> {
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel().catch(() => undefined);
      return null;
    }
    chunks.push(value);
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

type WriteCheck = { ok: true; body: Uint8Array<ArrayBuffer> | null } | { ok: false; response: Response };

/** Every rule a write must pass before it reaches the backend. */
async function checkWrite(request: Request, method: WriteMethod, segments: readonly string[]): Promise<WriteCheck> {
  if (!isWriteAllowed(method, segments)) return { ok: false, response: methodNotAllowed() };
  if (!isSameOrigin(request)) {
    return { ok: false, response: json(403, { detail: 'Cross-origin writes are not allowed' }) };
  }
  const body = await readCapped(request, WRITE_BODY_LIMIT);
  if (body === null) {
    return { ok: false, response: json(413, { detail: `Request body is larger than ${WRITE_BODY_LIMIT} bytes` }) };
  }
  if (body.byteLength === 0) {
    // DELETE carries no body; POST and PATCH always need one.
    return method === 'DELETE'
      ? { ok: true, body: null }
      : { ok: false, response: json(415, { detail: 'Writes need an application/json body' }) };
  }
  if (!isJson(request.headers.get('content-type'))) {
    return { ok: false, response: json(415, { detail: 'Writes need an application/json body' }) };
  }
  return { ok: true, body };
}

export function getBackendBaseUrl(): string {
  const configured = process.env.BACKEND_INTERNAL_URL?.trim();
  return (configured || DEFAULT_BACKEND_URL).replace(/\/+$/, '');
}

function getTimeoutMs(): number {
  const parsed = Number(process.env.BACKEND_PROXY_TIMEOUT_MS);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : DEFAULT_TIMEOUT_MS;
}

/** Returns the upstream URL for `/api/<segments>?<query>`, or null when the path is not allowed. */
export function buildUpstreamUrl(segments: readonly string[], search: string): string | null {
  if (segments.length === 0 || segments[0] !== ALLOWED_FIRST_SEGMENT) {
    return null;
  }

  // Next decodes path segments; reject anything that could climb out of /api/v1 once re-joined.
  if (segments.some((segment) => segment === '' || segment === '.' || segment === '..' || segment.includes('/'))) {
    return null;
  }

  const path = segments.map((segment) => encodeURIComponent(segment)).join('/');
  return `${getBackendBaseUrl()}/api/${path}${search}`;
}

function pick(source: Headers, names: readonly string[]): Headers {
  const picked = new Headers();
  for (const name of names) {
    const value = source.get(name);
    if (value !== null) {
      picked.set(name, value);
    }
  }
  return picked;
}

export async function proxyRequest(request: Request, segments: readonly string[]): Promise<Response> {
  const method = request.method.toUpperCase();
  const isRead = (ALLOWED_METHODS as readonly string[]).includes(method);
  const isWrite = (WRITE_METHODS as readonly string[]).includes(method);
  if (!isRead && !isWrite) {
    return methodNotAllowed();
  }

  const url = new URL(request.url);
  const upstreamUrl = buildUpstreamUrl(segments, url.search);
  if (!upstreamUrl) {
    return isWrite ? methodNotAllowed() : json(404, { detail: 'Not found' });
  }

  const headers = pick(request.headers, FORWARDED_REQUEST_HEADERS);
  let body: Uint8Array<ArrayBuffer> | null = null;
  if (isWrite) {
    const check = await checkWrite(request, method as WriteMethod, segments);
    if (!check.ok) return check.response;
    body = check.body;
    if (body) headers.set('content-type', 'application/json');
  }

  const timeoutSignal = AbortSignal.timeout(getTimeoutMs());
  const signal = AbortSignal.any([request.signal, timeoutSignal]);

  let upstream: Response;
  try {
    upstream = await fetch(upstreamUrl, {
      method,
      headers,
      body,
      // A write must not be replayed against a redirect target.
      redirect: isWrite ? 'manual' : 'follow',
      cache: 'no-store',
      signal,
    });
  } catch {
    if (request.signal.aborted) {
      // Client went away; nobody reads this response.
      return new Response(null, { status: 499 });
    }
    if (timeoutSignal.aborted) {
      return json(504, { detail: 'Backend request timed out' });
    }
    return json(502, { detail: 'Backend unavailable' });
  }

  const responseHeaders = pick(upstream.headers, FORWARDED_RESPONSE_HEADERS);
  // Stream the body through; HEAD/204/304 have no body.
  const responseBody = method === 'HEAD' || upstream.status === 204 ? null : upstream.body;
  return new Response(responseBody, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}
