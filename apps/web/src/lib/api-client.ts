/**
 * Frontend API client for Mail Intelligence Platform.
 *
 * Implements PR-3.5 security specifications:
 * - In-memory access token storage (no localStorage)
 * - Transparent HttpOnly cookie authentication (`credentials: "include"`)
 * - CSRF custom header (`X-Requested-With: XMLHttpRequest`) on mutating requests
 * - Single-flight refresh mutex preventing concurrent RefreshTokenReusedError
 */

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

let inMemoryAccessToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export interface RequestOptions extends RequestInit {
  skipAuthRefresh?: boolean;
}

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

/**
 * Transparently refresh access token using HttpOnly cookie.
 * Enforces single-flight concurrency lock to prevent token reuse errors.
 */
export async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "XMLHttpRequest",
        },
      });

      if (!response.ok) {
        setAccessToken(null);
        return null;
      }

      const data = await response.json();
      if (data && typeof data.access_token === "string") {
        setAccessToken(data.access_token);
        return data.access_token;
      }

      setAccessToken(null);
      return null;
    } catch {
      setAccessToken(null);
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

/**
 * Performs a credentialed API request with CSRF headers and automatic token refresh.
 */
export async function apiClient<T = unknown>(
  endpoint: string,
  options: RequestOptions = {}
): Promise<T> {
  const url = endpoint.startsWith("http") ? endpoint : `${API_BASE_URL}${endpoint}`;
  const method = (options.method || "GET").toUpperCase();

  const headers = new Headers(options.headers || {});

  // Enforce credentials for HttpOnly cookie persistence
  options.credentials = "include";

  // Enforce CSRF header on state-mutating requests
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    if (!headers.has("X-Requested-With")) {
      headers.set("X-Requested-With", "XMLHttpRequest");
    }
  }

  // Inject Bearer access token if present in memory
  if (inMemoryAccessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
  }

  if (!headers.has("Content-Type") && options.body && typeof options.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  options.headers = headers;

  let response = await fetch(url, options);

  // If 401 Unauthorized and not skipping refresh, execute single-flight refresh and retry
  if (response.status === 401 && !options.skipAuthRefresh) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      const retryHeaders = new Headers(options.headers);
      retryHeaders.set("Authorization", `Bearer ${newToken}`);
      options.headers = retryHeaders;
      options.skipAuthRefresh = true;
      response = await fetch(url, options);
    }
  }

  if (!response.ok) {
    let errorData: unknown = null;
    try {
      errorData = await response.json();
    } catch {
      // response might be empty or not JSON
    }
    throw new ApiError(
      response.status,
      `API request failed with status ${response.status}`,
      errorData
    );
  }

  if (response.status === 204) {
    return null as T;
  }

  return response.json() as Promise<T>;
}

/**
 * Exchanges an Entra OAuth authorization code and state with the API.
 * Uses transparent credentials: "include" so the oauth_state cookie is validated
 * and the newly issued refresh_token cookie is captured.
 */
export async function exchangeEntraCallback(
  code: string,
  state: string
): Promise<string> {
  const response = await fetch(`${API_BASE_URL}/auth/callback/entra`, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify({ code, state }),
  });

  if (!response.ok) {
    let errorData: unknown = null;
    try {
      errorData = await response.json();
    } catch {
      // ignore non-json response
    }
    throw new ApiError(
      response.status,
      `Authentication failed with status ${response.status}`,
      errorData
    );
  }

  const data = await response.json();
  if (!data || typeof data.access_token !== "string") {
    throw new ApiError(500, "Invalid token response from callback");
  }

  setAccessToken(data.access_token);
  return data.access_token;
}

