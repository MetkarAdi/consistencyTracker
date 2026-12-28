export class ApiError extends Error {
  public kind?: string;
  constructor(message: string, public status: number | null, public endpoint: string,
    public requestId?: string, public retryable = false, public original?: unknown) { super(message); this.name = "ApiError"; }
}

function diagnosticBody(text: string, contentType: string): string {
  // Keep diagnostics bounded. Never print HTML pages or full response objects.
  if (contentType.includes("html") || /<\s*(html|!doctype)/i.test(text)) return "[HTML response omitted]";
  if (/traceback|stack trace|\bat\s+\S+\s*\([^\n]+:\d+:\d+\)/i.test(text)) return "[Diagnostic trace omitted]";
  return text.slice(0, 400).replace(/(bearer\s+|(?:api[_-]?key|token|password|secret)["'\s:=]+)[^\s,"'}]+/gi, "$1[redacted]");
}

export function reportClientError(error: unknown, context: Record<string, unknown> = {}) {
  const err = error instanceof Error ? error : new Error(String(error));
  console.error("Consistency OS request/runtime error", { ...context, message: err.message, stack: err.stack,
    originalStack: err instanceof ApiError && err.original instanceof Error ? err.original.stack : undefined });
}

export function failApi(error: ApiError, context: Record<string, unknown>): never {
  if (typeof context.kind === "string") error.kind = context.kind;
  reportClientError(error, { endpoint: error.endpoint, status: error.status, requestId: error.requestId, ...context });
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("api-error", { detail: error }));
  throw error;
}

export async function apiFetch<T = any>(endpoint: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try { response = await fetch(endpoint, options); }
  catch (cause) { return failApi(new ApiError("Cannot reach the server. Check your connection and try again.", null, endpoint, undefined, true, cause), { kind: "network" }); }
  const status = response.status;
  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  const requestId = response.headers.get("x-request-id") ?? undefined;
  if (status === 204) return undefined as T;
  let body: string;
  try { body = await response.text(); }
  catch (cause) { return failApi(new ApiError("The response was interrupted. Please try again.", status, endpoint, requestId, true, cause), { kind: "body" }); }
  let data: unknown;
  const isJson = contentType.includes("application/json") || contentType.includes("+json");
  if (isJson) {
    try { data = JSON.parse(body); }
    catch (cause) { return failApi(new ApiError("The server returned an invalid response. Please try again.", status, endpoint, requestId, true, cause),
      { kind: "parse", responseBody: diagnosticBody(body, contentType) }); }
  }
  if (!response.ok) {
    const detail = data && typeof data === "object" && "detail" in data ? data.detail : undefined;
    const code = data && typeof data === "object" && "error" in data && data.error && typeof data.error === "object" && "code" in data.error ? data.error.code : undefined;
    const message = (status < 500 || code === "ai_unavailable") && typeof detail === "string" ? detail :
      status === 503 ? "The service is temporarily unavailable. Please try again." :
      status >= 500 ? "The server could not complete the request. Please try again." : `Request failed (${status}). Check your details and try again.`;
    return failApi(new ApiError(message, status, endpoint, requestId, status >= 500 || status === 429),
      { kind: "http", responseBody: diagnosticBody(body, contentType) });
  }
  if (!isJson) return failApi(new ApiError("The server returned an unexpected response. Please try again.", status, endpoint, requestId, true),
    { kind: "content-type", responseBody: diagnosticBody(body, contentType) });
  return data as T;
}
