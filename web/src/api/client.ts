// Typed client for the FastAPI /api/ui/ endpoints.
//
// Types come from schema.d.ts, generated from the backend's OpenAPI schema:
//   uv run python scripts/export_openapi.py && (cd web && npm run gen:api)
// URLs are page-relative with no leading slash (default base "api/ui/"), so the
// same build works when FastAPI serves it at "/", behind a reverse proxy that
// strips a subpath prefix (for example "/tibber/"), and through the Vite proxy
// in development.

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

type UiPath = Extract<keyof paths, `/api/ui/${string}`>;
type Method = "get" | "post" | "put" | "delete";

type PathsWith<M extends Method> = {
  [P in UiPath]: paths[P][M] extends { responses: unknown } ? P : never;
}[UiPath];

type Op<P extends UiPath, M extends Method> = paths[P][M];

type Json<T> = T extends { content: { "application/json": infer R } }
  ? R
  : never;

type ResponseOf<O> = O extends { responses: { 200: infer R } }
  ? Json<R>
  : O extends { responses: { 201: infer R } }
    ? Json<R>
    : unknown;

// One option key (`query`, `path` or `body`): absent when the endpoint takes
// none, optional or required exactly as the OpenAPI schema says.
type Part<K extends string, T, Optional> = [Exclude<T, undefined>] extends [
  never,
]
  ? {}
  : Optional extends true
    ? { [k in K]?: Exclude<T, undefined> }
    : { [k in K]: Exclude<T, undefined> };

type ParamPart<O, K extends "query" | "path"> = O extends {
  parameters: infer P;
}
  ? K extends keyof P
    ? Part<K, P[K], {} extends Pick<P, K> ? true : false>
    : {}
  : {};

type BodyPart<O> = "requestBody" extends keyof O
  ? Part<
      "body",
      Json<Exclude<O["requestBody" & keyof O], undefined>>,
      {} extends Pick<O, "requestBody" & keyof O> ? true : false
    >
  : {};

export type RequestOptions<O> = ParamPart<O, "query"> &
  ParamPart<O, "path"> &
  BodyPart<O>;

// Options may be omitted only when nothing in them is required.
type Args<O> = {} extends RequestOptions<O>
  ? [options?: RequestOptions<O>]
  : [options: RequestOptions<O>];

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown) {
    super(
      typeof detail === "string" ? detail : `Request failed with ${status}`,
    );
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export interface ClientOptions {
  /** Relative base the /api/ui/ paths are resolved against. */
  base?: string;
  fetch?: typeof fetch;
}

const UI_PREFIX = "/api/ui/";
// Page-relative (no leading slash), so a reverse-proxy subpath is kept.
const DEFAULT_BASE = "api/ui/";

export function createClient({
  base = DEFAULT_BASE,
  fetch: fetchFn = (...args) => fetch(...args),
}: ClientOptions = {}) {
  async function request(
    method: Method,
    template: string,
    options: { query?: object; path?: object; body?: unknown } = {},
  ): Promise<unknown> {
    let rel = template.slice(UI_PREFIX.length);
    for (const [key, value] of Object.entries(options.path ?? {})) {
      rel = rel.replace(`{${key}}`, encodeURIComponent(String(value)));
    }
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(options.query ?? {})) {
      if (value !== undefined && value !== null) search.set(key, String(value));
    }
    const qs = search.toString();
    const url = base + rel + (qs ? `?${qs}` : "");

    const init: RequestInit & { headers: Record<string, string> } = {
      method: method.toUpperCase(),
      headers: { Accept: "application/json" },
    };
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }

    const res = await fetchFn(url, init);
    const text = await res.text();
    let data: unknown = undefined;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
    }
    if (!res.ok) {
      const detail =
        data && typeof data === "object" && "detail" in data
          ? (data as { detail: unknown }).detail
          : data;
      throw new ApiError(res.status, detail);
    }
    return data;
  }

  const verb =
    <M extends Method>(method: M) =>
    <P extends PathsWith<M>>(
      path: P,
      ...[options]: Args<Op<P, M>>
    ): Promise<ResponseOf<Op<P, M>>> =>
      request(method, path, options as object) as Promise<
        ResponseOf<Op<P, M>>
      >;

  return {
    get: verb("get"),
    post: verb("post"),
    put: verb("put"),
    delete: verb("delete"),
  };
}

export type ApiClient = ReturnType<typeof createClient>;

/** The shared client the pages use. */
export const api = createClient();
