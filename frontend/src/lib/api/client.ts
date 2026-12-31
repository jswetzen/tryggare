/**
 * API client for Django backend
 * Handles session-based authentication, HTTP requests, and error handling
 */

// Use PUBLIC_API_BASE_URL for browser (client-side) requests
// In production (same origin), use relative URL
// In development, use full URL to separate backend
const API_BASE_URL = import.meta.env.VITE_PUBLIC_API_BASE_URL || (
  import.meta.env.DEV ? 'http://localhost:8000/api' : '/api'
);

export interface ApiError {
  message: string;
  status: number;
  details?: unknown;
}

/**
 * Pulls a human-readable message out of a DRF error body. Covers the
 * shapes actually in use across this backend: plain views returning
 * {"error": "..."} (most custom @api_view/@action endpoints), DRF's own
 * {"detail": "..."} (permission/throttle/404 errors), serializer
 * {"non_field_errors": [...]}, and per-field validation errors
 * ({"field_name": ["..."]}) — falls back to the HTTP status text if none
 * of those shapes match.
 */
export function extractErrorMessage(details: unknown, fallback: string): string {
  return findFirstErrorString(details, 1) ?? fallback;
}

/**
 * Descends into a DRF error body looking for the first human-readable
 * string. `depth` bounds how many extra levels to recurse into nested
 * field-keyed shapes, e.g. registrations/views.py's per-attendee
 * `{"children": {"1": ["..."]}}` — one level beyond the flat shapes
 * (`{"field": ["..."]}`) this already handled is enough for every shape
 * currently in use across this backend.
 */
function findFirstErrorString(details: unknown, depth: number): string | null {
  if (!details || typeof details !== 'object') return null;
  const body = details as Record<string, unknown>;

  if (typeof body.error === 'string') return body.error;
  if (typeof body.detail === 'string') return body.detail;

  const nonFieldErrors = body.non_field_errors;
  if (Array.isArray(nonFieldErrors) && typeof nonFieldErrors[0] === 'string') {
    return nonFieldErrors[0];
  }

  for (const value of Object.values(body)) {
    if (Array.isArray(value) && typeof value[0] === 'string') return value[0];
    if (typeof value === 'string') return value;
    if (depth > 0) {
      const nested = findFirstErrorString(value, depth - 1);
      if (nested) return nested;
    }
  }

  return null;
}

/**
 * Pulls a single attendee's field error out of a DRF error body shaped like
 * `{"children": {"1": ["message"]}}` (see registrations/views.py's
 * per-attendee ValidationError, e.g. the ticket age-band check) — null if
 * that attendee has no error. `details` is the `ApiError.details` a failed
 * `apiClient.post` throws.
 */
export function extractFieldError(
  details: unknown,
  group: 'parents' | 'children',
  index: number
): string | null {
  if (!details || typeof details !== 'object') return null;
  const groupErrors = (details as Record<string, unknown>)[group];
  if (!groupErrors || typeof groupErrors !== 'object') return null;
  const entry = (groupErrors as Record<string, unknown>)[String(index)];
  if (Array.isArray(entry) && typeof entry[0] === 'string') return entry[0];
  return null;
}

/**
 * Pulls a group-level error out of a DRF error body shaped like
 * `{"parents": ["message"]}` — a flat list of strings under the group key,
 * which is how the backend reports a rule about the group as a whole (e.g.
 * "children need a guardian") rather than about one row. null when the group
 * has no such error. A per-row shape (a list of objects, or an object keyed
 * by index) deliberately does not match — see extractFieldError and
 * extractRowFieldError for those.
 */
/**
 * Pulls a whole-registration error out of a DRF body that is a bare list of
 * strings — `["At least one person on the registration needs to be
 * attending."]`, what a view-level `ValidationError("msg")` renders as.
 * Unlike the per-group shapes below it names no row or field. null when the
 * body is not that shape.
 */
export function extractTopLevelError(details: unknown): string | null {
  if (!Array.isArray(details)) return null;
  return typeof details[0] === 'string' ? details[0] : null;
}

export function extractGroupError(details: unknown, group: 'parents' | 'children'): string | null {
  if (!details || typeof details !== 'object') return null;
  const groupErrors = (details as Record<string, unknown>)[group];
  if (!Array.isArray(groupErrors)) return null;
  const first = groupErrors.find((entry) => typeof entry === 'string');
  return typeof first === 'string' ? first : null;
}

/**
 * Pulls one named field's error for one row out of DRF's list-serializer
 * shape, `{"parents": {"1": {"phone": ["message"]}}}` — keyed by the row's
 * position in the submitted array, with only the failing rows present. A
 * list with one entry per row is read the same way. null when that row/field
 * has no error.
 */
export function extractRowFieldError(
  details: unknown,
  group: 'parents' | 'children',
  index: number,
  field: string
): string | null {
  if (!details || typeof details !== 'object') return null;
  const groupErrors = (details as Record<string, unknown>)[group];
  if (!groupErrors || typeof groupErrors !== 'object') return null;
  const row = (groupErrors as Record<string, unknown>)[String(index)];
  if (!row || typeof row !== 'object' || Array.isArray(row)) return null;
  const fieldErrors = (row as Record<string, unknown>)[field];
  if (Array.isArray(fieldErrors) && typeof fieldErrors[0] === 'string') return fieldErrors[0];
  if (typeof fieldErrors === 'string') return fieldErrors;
  return null;
}

export class ApiClient {
  private baseUrl: string;
  private csrfToken: string | null = null;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  /**
   * Absolute base URL for the API, e.g. for building file-download links
   * (<a href>) that need to hit the backend directly with session cookies.
   */
  getBaseUrl(): string {
    return this.baseUrl;
  }

  /**
   * Get CSRF token from cookie or Django
   */
  async getCsrfToken(): Promise<string> {
    // First try to get from cookie
    const cookieToken = this.getCsrfTokenFromCookie();
    if (cookieToken) {
      this.csrfToken = cookieToken;
      return cookieToken;
    }

    // If not in cookie, fetch from API
    if (this.csrfToken) {
      return this.csrfToken;
    }

    const response = await fetch(`${this.baseUrl.replace('/api', '')}/api/csrf/`, {
      credentials: 'include',
    });
    const data = await response.json();
    this.csrfToken = data.csrfToken;
    return this.csrfToken;
  }

  /**
   * Get CSRF token from cookie
   */
  private getCsrfTokenFromCookie(): string | null {
    const name = 'csrftoken';
    const cookies = document.cookie.split(';');
    for (const cookie of cookies) {
      const trimmed = cookie.trim();
      if (trimmed.startsWith(name + '=')) {
        return decodeURIComponent(trimmed.substring(name.length + 1));
      }
    }
    return null;
  }

  /**
   * Clear cached CSRF token
   */
  clearCsrfToken() {
    this.csrfToken = null;
  }

  /**
   * Make authenticated request with session cookies
   */
  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const headers: HeadersInit = {
      'Content-Type': 'application/json',
      ...options.headers,
    };

    // Add CSRF token for non-GET requests
    if (options.method && options.method !== 'GET') {
      const csrfToken = await this.getCsrfToken();
      headers['X-CSRFToken'] = csrfToken;
    }

    const url = `${this.baseUrl}${endpoint}`;

    try {
      const response = await fetch(url, {
        ...options,
        headers,
        credentials: 'include', // Always send cookies for session-based auth
      });

      if (!response.ok) {
        const error: ApiError = {
          message: response.statusText,
          status: response.status,
        };

        try {
          error.details = await response.json();
          // The backend already returns a descriptive, request-locale-aware
          // message (Django's LocaleMiddleware reads the django_language
          // cookie i18n.ts sets on every locale switch) — response.statusText
          // is just the raw HTTP status line ("Bad Request") and was masking
          // it entirely. Extract the real message so callers' error toasts
          // show something a guardian/staff member can act on.
          error.message = extractErrorMessage(error.details, response.statusText);
        } catch {
          // Response body is not JSON
        }

        throw error;
      }

      // Handle 204 No Content
      if (response.status === 204) {
        return {} as T;
      }

      return await response.json();
    } catch (error) {
      if ((error as ApiError).status) {
        throw error;
      }
      throw {
        message: 'Network error',
        status: 0,
        details: error,
      } as ApiError;
    }
  }

  /**
   * GET request
   */
  async get<T>(endpoint: string): Promise<T> {
    return this.request<T>(endpoint, { method: 'GET' });
  }

  /**
   * POST request
   */
  async post<T>(endpoint: string, data?: unknown, headers?: Record<string, string>): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'POST',
      headers,
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  /**
   * PUT request
   */
  async put<T>(endpoint: string, data?: unknown): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'PUT',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  /**
   * PATCH request
   */
  async patch<T>(endpoint: string, data?: unknown): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'PATCH',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  /**
   * DELETE request
   */
  async delete<T>(endpoint: string): Promise<T> {
    return this.request<T>(endpoint, { method: 'DELETE' });
  }
}

// Export singleton instance
export const apiClient = new ApiClient();
