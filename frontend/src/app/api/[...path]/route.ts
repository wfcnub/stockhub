import { methodNotAllowed, proxyRequest } from '@/lib/apiProxy';

// Always evaluated per request: BACKEND_INTERNAL_URL is read at runtime, never baked in at build time.
export const dynamic = 'force-dynamic';

type RouteContext = { params: Promise<{ path: string[] }> };

async function forward(request: Request, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  return proxyRequest(request, path);
}

export const GET = forward;
export const HEAD = forward;

// Writes go through proxyRequest, which forwards only the allow-listed user-data routes (watchlists,
// trade journal) and answers 405 for every other path. PUT and OPTIONS stay blocked; explicit handlers
// give a `{ detail }` body instead of Next's empty default 405.
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
export const PUT = methodNotAllowed;
export const OPTIONS = methodNotAllowed;
