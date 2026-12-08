import { ConnectionError, errorFromResponse } from "./errors.js";
import { VERSION } from "./version.js";

export type Body = string | Uint8Array | Record<string, unknown> | undefined;

export interface RequestOptions {
  body?: Body;
  headers?: Record<string, string>;
  /** Retry this request on 429, 5xx and network errors. Only safe when replaying it has no extra effect. */
  retry?: boolean;
  /** Milliseconds until the response headers must arrive; the body may stream for longer. */
  timeout?: number;
}

export interface HttpConfig {
  apiKey: string;
  baseURL: string;
  fetch: typeof fetch;
  timeout: number;
  createTimeout: number;
  maxRetries: number;
  deviceBootTimeout: number;
  sleep?: (ms: number) => Promise<void>;
}

const RETRYABLE = new Set([408, 429, 500, 502, 503, 504]);

export function backoffDelay(attempt: number, retryAfter: string | null): number {
  const seconds = Number(retryAfter);
  if (retryAfter && Number.isFinite(seconds)) return Math.min(seconds * 1000, 30_000);
  const base = Math.min(500 * 2 ** attempt, 8000);
  return base / 2 + Math.random() * (base / 2);
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export class Http {
  readonly #config: HttpConfig;

  constructor(config: HttpConfig) {
    this.#config = config;
  }

  get createTimeout(): number {
    return this.#config.createTimeout;
  }

  get deviceBootTimeout(): number {
    return this.#config.deviceBootTimeout;
  }

  sleep(ms: number): Promise<void> {
    return (this.#config.sleep ?? wait)(ms);
  }

  async raw(method: string, path: string, options: RequestOptions = {}): Promise<Response> {
    const retries = options.retry ? this.#config.maxRetries : 0;
    for (let attempt = 0; ; attempt++) {
      let res: Response;
      try {
        res = await this.send(method, path, options);
      } catch (error) {
        if (attempt < retries) {
          await (this.#config.sleep ?? wait)(backoffDelay(attempt, null));
          continue;
        }
        throw error;
      }
      if (res.ok) return res;
      if (attempt < retries && RETRYABLE.has(res.status)) {
        await res.body?.cancel();
        await (this.#config.sleep ?? wait)(backoffDelay(attempt, res.headers.get("retry-after")));
        continue;
      }
      const body = await res.json().catch(() => null);
      throw errorFromResponse(res.status, body, res.headers.get("x-request-id") ?? undefined);
    }
  }

  async json<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    return (await (await this.raw(method, path, options)).json()) as T;
  }

  private async send(method: string, path: string, options: RequestOptions): Promise<Response> {
    const { body } = options;
    const isJson = body !== undefined && !(typeof body === "string" || body instanceof Uint8Array);
    const timeout = options.timeout ?? this.#config.timeout;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      return await this.#config.fetch(`${this.#config.baseURL}${path}`, {
        method,
        headers: {
          authorization: `Bearer ${this.#config.apiKey}`,
          "user-agent": `sandboxplease-js/${VERSION}`,
          ...(isJson ? { "content-type": "application/json" } : {}),
          ...options.headers,
        },
        body: isJson ? JSON.stringify(body) : (body as BodyInit | undefined),
        signal: controller.signal,
      });
    } catch (error) {
      const timedOut = controller.signal.aborted;
      throw new ConnectionError(
        0,
        timedOut ? "timeout" : "connection_error",
        timedOut
          ? `${method} ${path} got no response within ${timeout}ms`
          : `Could not reach ${this.#config.baseURL}: ${(error as Error).message}`,
        {
          hint: timedOut
            ? "Raise the client timeout: new SandboxPlease({ timeout: 120_000 })"
            : "Check your network, or SANDBOXPLEASE_BASE_URL if you point the SDK at another server",
        },
      );
    } finally {
      clearTimeout(timer);
    }
  }
}
