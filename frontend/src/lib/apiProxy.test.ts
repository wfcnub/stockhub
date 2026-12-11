import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildUpstreamUrl, isSameOrigin, isWriteAllowed, proxyRequest, WRITE_BODY_LIMIT } from './apiProxy';
import * as route from '@/app/api/[...path]/route';

function upstreamResponse(body: BodyInit | null, init: ResponseInit = {}): Response {
  return new Response(body, init);
}

function context(...path: string[]) {
  return { params: Promise.resolve({ path }) };
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.stubEnv('BACKEND_INTERNAL_URL', 'http://backend:8000');
  fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('method filter', () => {
  it.each(['PUT', 'OPTIONS'] as const)('%s returns 405 with a detail body', async (method) => {
    const handler = route[method];
    const response = await handler();

    expect(response.status).toBe(405);
    expect(response.headers.get('allow')).toBe('GET, HEAD');
    const body = await response.json();
    expect(body.detail).toMatch(/only forwards GET and HEAD/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    ['POST', ['v1', 'sync', 'start']],
    ['POST', ['v1', 'sync', 'stop']],
    ['POST', ['v1', 'indexes']],
    ['PATCH', ['v1', 'indexes', '1']],
    ['DELETE', ['v1', 'indexes', '1']],
    ['DELETE', ['v1', 'tickers', 'BBCA']],
    ['PATCH', ['v1', 'watchlists']],
    ['POST', ['v1', 'watchlists', '1']],
    ['DELETE', ['v1', 'watchlists', '1', 'items']],
    ['POST', ['v1', 'watchlists', 'abc', 'items']],
    ['POST', ['v1', 'watchlists', '0', 'items']],
    ['POST', ['v1', 'journal', 'trades', '1']],
    ['POST', ['v1', 'watchlists', '1', 'items', 'BBCA', 'extra']],
    ['POST', ['watchlists']],
  ] as const)('%s %j is not on the write allow-list: 405, no upstream call', async (method, path) => {
    const handler = route[method];
    const response = await handler(writeRequest(`http://app/api/${path.join('/')}`, method, '{}'), context(...path));

    expect(response.status).toBe(405);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('proxyRequest rejects POST /v1/sync/start with 405 even from the same origin with JSON', async () => {
    const response = await proxyRequest(writeRequest('http://app/api/v1/sync/start', 'POST', '{}'), [
      'v1',
      'sync',
      'start',
    ]);

    expect(response.status).toBe(405);
    expect(response.headers.get('allow')).toBe('GET, HEAD');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('forwards GET and HEAD', async () => {
    fetchMock.mockImplementation(async () => upstreamResponse('{}', { status: 200 }));

    expect((await route.GET(new Request('http://app/api/v1/stats'), context('v1', 'stats'))).status).toBe(200);
    expect(
      (await route.HEAD(new Request('http://app/api/v1/stats', { method: 'HEAD' }), context('v1', 'stats'))).status,
    ).toBe(200);
    expect(fetchMock.mock.calls.map((call) => call[1].method)).toEqual(['GET', 'HEAD']);
  });
});

function writeRequest(
  url: string,
  method: string,
  body: BodyInit | null,
  headers: Record<string, string> = {},
): Request {
  return new Request(url, {
    method,
    body,
    headers: { host: 'app', origin: 'http://app', 'content-type': 'application/json', ...headers },
  });
}

describe('write allow-list (#190, #191)', () => {
  it('isWriteAllowed matches the anchored method + path pairs only', () => {
    expect(isWriteAllowed('POST', ['v1', 'watchlists'])).toBe(true);
    expect(isWriteAllowed('PATCH', ['v1', 'watchlists', '12'])).toBe(true);
    expect(isWriteAllowed('DELETE', ['v1', 'watchlists', '12'])).toBe(true);
    expect(isWriteAllowed('POST', ['v1', 'watchlists', '12', 'items'])).toBe(true);
    expect(isWriteAllowed('DELETE', ['v1', 'watchlists', '12', 'items', 'BBCA'])).toBe(true);
    expect(isWriteAllowed('POST', ['v1', 'journal', 'trades'])).toBe(true);
    expect(isWriteAllowed('PATCH', ['v1', 'journal', 'trades', '3'])).toBe(true);
    expect(isWriteAllowed('DELETE', ['v1', 'journal', 'trades', '3'])).toBe(true);
    expect(isWriteAllowed('POST', ['v1', 'lab', 'audit'])).toBe(true);
    expect(isWriteAllowed('GET', ['v1', 'lab', 'audit'])).toBe(false);
    expect(isWriteAllowed('POST', ['v1', 'lab', 'shadow'])).toBe(false);

    expect(isWriteAllowed('DELETE', ['v1', 'watchlists'])).toBe(false);
    expect(isWriteAllowed('POST', ['v1', 'sync', 'start'])).toBe(false);
    expect(isWriteAllowed('POST', ['v1', 'watchlistsX'])).toBe(false);
    expect(isWriteAllowed('POST', ['x', 'v1', 'watchlists'])).toBe(false);
    expect(isWriteAllowed('PUT', ['v1', 'watchlists', '1'])).toBe(false);
  });

  it.each([
    ['POST', ['v1', 'watchlists'], '{"name":"Banks"}', 201],
    ['PATCH', ['v1', 'watchlists', '7'], '{"name":"Big banks"}', 200],
    ['POST', ['v1', 'watchlists', '7', 'items'], '{"symbol":"BBCA"}', 201],
    ['POST', ['v1', 'journal', 'trades'], '{"symbol":"BBCA"}', 201],
    ['PATCH', ['v1', 'journal', 'trades', '3'], '{"note":"x"}', 200],
    ['POST', ['v1', 'lab', 'audit'], '{"rules":[]}', 200],
  ] as const)('forwards %s %j with its JSON body', async (method, path, body, status) => {
    fetchMock.mockResolvedValue(
      upstreamResponse('{"id":7}', { status, headers: { 'content-type': 'application/json' } }),
    );

    const response = await route[method](
      writeRequest(`http://app/api/${path.join('/')}`, method, body),
      context(...path),
    );

    expect(response.status).toBe(status);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`http://backend:8000/api/${path.join('/')}`);
    expect(init.method).toBe(method);
    expect(new TextDecoder().decode(init.body)).toBe(body);
    expect(new Headers(init.headers).get('content-type')).toBe('application/json');
    expect(init.redirect).toBe('manual');
  });

  it.each([
    ['DELETE', ['v1', 'watchlists', '7']],
    ['DELETE', ['v1', 'watchlists', '7', 'items', 'BBCA']],
    ['DELETE', ['v1', 'journal', 'trades', '3']],
  ] as const)('forwards %s %j without a body and returns 204 with no body', async (method, path) => {
    fetchMock.mockResolvedValue(upstreamResponse(null, { status: 204 }));

    const response = await route[method](
      writeRequest(`http://app/api/${path.join('/')}`, method, null, { 'content-type': '' }),
      context(...path),
    );

    expect(response.status).toBe(204);
    expect(response.body).toBeNull();
    expect(fetchMock.mock.calls[0][1].body).toBeNull();
  });
});

describe('write content type', () => {
  it.each(['text/plain', 'application/x-www-form-urlencoded', 'multipart/form-data; boundary=x', ''])(
    'rejects a body sent as %j with 415',
    async (contentType) => {
      const response = await route.POST(
        writeRequest('http://app/api/v1/watchlists', 'POST', '{"name":"Banks"}', { 'content-type': contentType }),
        context('v1', 'watchlists'),
      );

      expect(response.status).toBe(415);
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it('accepts application/json with a charset parameter', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{}', { status: 201 }));

    const response = await route.POST(
      writeRequest('http://app/api/v1/watchlists', 'POST', '{"name":"Banks"}', {
        'content-type': 'Application/JSON; charset=utf-8',
      }),
      context('v1', 'watchlists'),
    );

    expect(response.status).toBe(201);
  });

  it('rejects a POST with no body with 415', async () => {
    const response = await route.POST(
      writeRequest('http://app/api/v1/watchlists', 'POST', null),
      context('v1', 'watchlists'),
    );

    expect(response.status).toBe(415);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('write body cap', () => {
  it('forwards a body of exactly the limit', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{}', { status: 201 }));
    const body = JSON.stringify({ name: 'x'.repeat(WRITE_BODY_LIMIT - 11) });
    expect(new TextEncoder().encode(body).byteLength).toBe(WRITE_BODY_LIMIT);

    const response = await route.POST(
      writeRequest('http://app/api/v1/watchlists', 'POST', body),
      context('v1', 'watchlists'),
    );

    expect(response.status).toBe(201);
  });

  it('answers 413 one byte over the limit without calling the backend', async () => {
    const body = JSON.stringify({ name: 'x'.repeat(WRITE_BODY_LIMIT - 10) });

    const response = await route.POST(
      writeRequest('http://app/api/v1/watchlists', 'POST', body),
      context('v1', 'watchlists'),
    );

    expect(response.status).toBe(413);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('measures the bytes read, not a (lying) Content-Length', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (let i = 0; i < 20; i += 1) controller.enqueue(encoder.encode('x'.repeat(1024)));
        controller.close();
      },
    });
    const request = new Request('http://app/api/v1/watchlists', {
      method: 'POST',
      body: stream,
      headers: { host: 'app', origin: 'http://app', 'content-type': 'application/json', 'content-length': '10' },
      duplex: 'half',
    } as RequestInit);

    const response = await route.POST(request, context('v1', 'watchlists'));

    expect(response.status).toBe(413);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('write same-origin check', () => {
  it('rejects a different Origin with 403', async () => {
    const response = await route.POST(
      writeRequest('http://app/api/v1/watchlists', 'POST', '{"name":"x"}', { origin: 'https://evil.example' }),
      context('v1', 'watchlists'),
    );

    expect(response.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('falls back to Referer when Origin is missing', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{}', { status: 201 }));
    const ok = new Request('http://app/api/v1/watchlists', {
      method: 'POST',
      body: '{"name":"x"}',
      headers: { host: 'app', referer: 'http://app/watchlists', 'content-type': 'application/json' },
    });
    const bad = new Request('http://app/api/v1/watchlists', {
      method: 'POST',
      body: '{"name":"x"}',
      headers: { host: 'app', referer: 'https://evil.example/', 'content-type': 'application/json' },
    });

    expect((await route.POST(ok, context('v1', 'watchlists'))).status).toBe(201);
    expect((await route.POST(bad, context('v1', 'watchlists'))).status).toBe(403);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('rejects a write with neither Origin nor Referer', async () => {
    const request = new Request('http://app/api/v1/watchlists', {
      method: 'POST',
      body: '{"name":"x"}',
      headers: { host: 'app', 'content-type': 'application/json' },
    });

    expect((await route.POST(request, context('v1', 'watchlists'))).status).toBe(403);
  });

  it('accepts the public host from X-Forwarded-Host behind the tunnel', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{}', { status: 201 }));
    const request = writeRequest('http://localhost:3000/api/v1/watchlists', 'POST', '{"name":"x"}', {
      host: 'localhost:3000',
      'x-forwarded-host': 'stockhub.example.com',
      origin: 'https://stockhub.example.com',
    });

    expect((await route.POST(request, context('v1', 'watchlists'))).status).toBe(201);
  });

  it('isSameOrigin ignores a malformed Origin', () => {
    expect(isSameOrigin(new Request('http://app/x', { headers: { host: 'app', origin: 'not a url' } }))).toBe(false);
  });
});

describe('write headers', () => {
  it('never forwards Cookie or Authorization on a write', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{}', { status: 201 }));

    await route.POST(
      writeRequest('http://app/api/v1/watchlists', 'POST', '{"name":"x"}', {
        cookie: 'CF_Authorization=secret',
        authorization: 'Bearer secret',
        'cf-access-jwt-assertion': 'secret',
      }),
      context('v1', 'watchlists'),
    );

    const sent = new Headers(fetchMock.mock.calls[0][1].headers);
    expect(sent.get('cookie')).toBeNull();
    expect(sent.get('authorization')).toBeNull();
    expect(sent.get('cf-access-jwt-assertion')).toBeNull();
    expect(sent.get('origin')).toBeNull();
    expect(sent.get('content-type')).toBe('application/json');
  });
});

describe('upstream URL', () => {
  it('maps /api/v1/... to BACKEND_INTERNAL_URL/api/v1/... and keeps the query string', () => {
    expect(buildUpstreamUrl(['v1', 'tickers', 'BBCA', 'chart'], '?range=1Y&ma_periods=10%2C20')).toBe(
      'http://backend:8000/api/v1/tickers/BBCA/chart?range=1Y&ma_periods=10%2C20',
    );
  });

  it('reads BACKEND_INTERNAL_URL at request time and tolerates a trailing slash', () => {
    vi.stubEnv('BACKEND_INTERNAL_URL', 'http://other:9000/');
    expect(buildUpstreamUrl(['v1', 'stats'], '')).toBe('http://other:9000/api/v1/stats');
  });

  it('defaults to localhost:8000 when unset', () => {
    vi.stubEnv('BACKEND_INTERNAL_URL', '');
    expect(buildUpstreamUrl(['v1', 'stats'], '')).toBe('http://localhost:8000/api/v1/stats');
  });

  it('encodes segments and rejects traversal or non-v1 paths', () => {
    expect(buildUpstreamUrl(['v1', 'tickers', 'A B'], '')).toBe('http://backend:8000/api/v1/tickers/A%20B');
    expect(buildUpstreamUrl(['v1', '..', 'admin'], '')).toBeNull();
    expect(buildUpstreamUrl(['v1', '.', 'stats'], '')).toBeNull();
    expect(buildUpstreamUrl(['v1', 'a/b'], '')).toBeNull();
    expect(buildUpstreamUrl(['v1', '', 'x'], '')).toBeNull();
    expect(buildUpstreamUrl(['docs'], '')).toBeNull();
    expect(buildUpstreamUrl([], '')).toBeNull();
  });

  it('answers 404 for a path outside /api/v1 without calling the backend', async () => {
    const response = await route.GET(new Request('http://app/api/openapi.json'), context('openapi.json'));

    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ detail: 'Not found' });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('headers', () => {
  it('forwards only allow-listed request headers (no cookies or authorization)', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{}'));

    await route.GET(
      new Request('http://app/api/v1/stats', {
        headers: {
          accept: 'application/json',
          'accept-language': 'en',
          'accept-encoding': 'br',
          cookie: 'CF_Authorization=secret',
          authorization: 'Bearer secret',
          'cf-access-jwt-assertion': 'secret',
          'x-custom': 'nope',
        },
      }),
      context('v1', 'stats'),
    );

    const sent = new Headers(fetchMock.mock.calls[0][1].headers);
    expect(sent.get('accept')).toBe('application/json');
    expect(sent.get('accept-language')).toBe('en');
    expect(sent.get('cookie')).toBeNull();
    expect(sent.get('authorization')).toBeNull();
    expect(sent.get('cf-access-jwt-assertion')).toBeNull();
    expect(sent.get('accept-encoding')).toBeNull();
    expect(sent.get('x-custom')).toBeNull();
  });

  it('passes status, body and relevant response headers through, dropping the rest', async () => {
    fetchMock.mockResolvedValue(
      upstreamResponse('{"detail":"Ticker not found"}', {
        status: 404,
        headers: {
          'content-type': 'application/json',
          etag: '"abc"',
          'cache-control': 'max-age=60',
          'set-cookie': 'session=1',
          'content-encoding': 'gzip',
          'transfer-encoding': 'chunked',
          server: 'uvicorn',
        },
      }),
    );

    const response = await route.GET(new Request('http://app/api/v1/tickers/NOPE'), context('v1', 'tickers', 'NOPE'));

    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ detail: 'Ticker not found' });
    expect(response.headers.get('content-type')).toBe('application/json');
    expect(response.headers.get('etag')).toBe('"abc"');
    expect(response.headers.get('cache-control')).toBe('max-age=60');
    expect(response.headers.get('set-cookie')).toBeNull();
    expect(response.headers.get('content-encoding')).toBeNull();
    expect(response.headers.get('server')).toBeNull();
  });

  it('passes a 304 through with no body', async () => {
    fetchMock.mockResolvedValue(upstreamResponse(null, { status: 304 }));

    const response = await route.GET(new Request('http://app/api/v1/stats'), context('v1', 'stats'));

    expect(response.status).toBe(304);
    expect(response.body).toBeNull();
  });

  it('HEAD returns no body', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{"a":1}', { headers: { 'content-type': 'application/json' } }));

    const response = await route.HEAD(
      new Request('http://app/api/v1/stats', { method: 'HEAD' }),
      context('v1', 'stats'),
    );

    expect(response.status).toBe(200);
    expect(response.body).toBeNull();
    expect(response.headers.get('content-type')).toBe('application/json');
  });
});

describe('streaming', () => {
  it('returns the upstream body as a stream without buffering it', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('{"results":['));
        controller.enqueue(encoder.encode(']}'));
        controller.close();
      },
    });
    fetchMock.mockResolvedValue(upstreamResponse(stream, { headers: { 'content-type': 'application/json' } }));

    const response = await route.GET(new Request('http://app/api/v1/screener'), context('v1', 'screener'));

    expect(response.body).toBeInstanceOf(ReadableStream);
    expect(await response.text()).toBe('{"results":[]}');
  });
});

describe('failures', () => {
  it('maps a connection failure to 502 with a detail body', async () => {
    fetchMock.mockRejectedValue(new TypeError('fetch failed'));

    const response = await route.GET(new Request('http://app/api/v1/stats'), context('v1', 'stats'));

    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ detail: 'Backend unavailable' });
  });

  it('maps an upstream timeout to 504', async () => {
    vi.stubEnv('BACKEND_PROXY_TIMEOUT_MS', '20');
    fetchMock.mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
        }),
    );

    const response = await route.GET(
      new Request('http://app/api/v1/screener/divergences'),
      context('v1', 'screener', 'divergences'),
    );

    expect(response.status).toBe(504);
    expect(await response.json()).toEqual({ detail: 'Backend request timed out' });
  });

  it('passes an upstream 5xx through unchanged', async () => {
    fetchMock.mockResolvedValue(upstreamResponse('{"detail":"boom"}', { status: 500 }));

    const response = await route.GET(new Request('http://app/api/v1/stats'), context('v1', 'stats'));

    expect(response.status).toBe(500);
  });

  it('stops quietly when the client aborts', async () => {
    const controller = new AbortController();
    controller.abort();
    fetchMock.mockRejectedValue(new DOMException('aborted', 'AbortError'));

    const response = await route.GET(
      new Request('http://app/api/v1/stats', { signal: controller.signal }),
      context('v1', 'stats'),
    );

    expect(response.status).toBe(499);
  });
});
