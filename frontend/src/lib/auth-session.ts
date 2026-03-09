let authRecoveryTriggered = false;

const AUTH_STORAGE_KEYS = ["token", "userId", "tenantId", "role"] as const;
const TOKEN_EXPIRY_SKEW_SECONDS = 30;

export function clearStoredAuth() {
  if (typeof window === "undefined") return;
  for (const key of AUTH_STORAGE_KEYS) {
    localStorage.removeItem(key);
  }
}

function decodeJwtPayload(token: string): Record<string, any> | null {
  if (typeof window === "undefined") return null;
  const parts = token.split(".");
  if (parts.length < 2) return null;
  const payload = parts[1];
  const base64 = payload.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base64 + "=".repeat((4 - (base64.length % 4 || 4)) % 4);

  try {
    const json = atob(padded);
    return JSON.parse(json);
  } catch {
    return null;
  }
}

function isTokenStillValid(token: string): boolean {
  const payload = decodeJwtPayload(token);
  if (!payload) return false;
  const exp = Number(payload.exp);
  if (!Number.isFinite(exp)) return false;
  const nowSeconds = Math.floor(Date.now() / 1000);
  return exp > nowSeconds + TOKEN_EXPIRY_SKEW_SECONDS;
}

export function hasValidStoredToken(): boolean {
  if (typeof window === "undefined") return false;
  const token = localStorage.getItem("token");
  if (!token) return false;
  if (!isTokenStillValid(token)) {
    clearStoredAuth();
    return false;
  }
  return true;
}

export function hasStoredSessionMetadata(): boolean {
  if (typeof window === "undefined") return false;
  const userId = localStorage.getItem("userId");
  const tenantId = localStorage.getItem("tenantId");
  const role = localStorage.getItem("role");
  return Boolean(userId && tenantId && role);
}

export function getValidStoredToken(): string | null {
  if (!hasValidStoredToken()) return null;
  return localStorage.getItem("token");
}

export function isAuthFailure(status: number, detail?: string): boolean {
  if (status === 401 || status === 403) return true;
  if (!detail) return false;
  return /invalid or expired token|invalid token|not authenticated|could not validate credentials|user not found|inactive/i.test(
    detail
  );
}

export function recoverFromAuthFailure(status: number, detail?: string): boolean {
  if (typeof window === "undefined") return false;
  if (!isAuthFailure(status, detail)) return false;

  clearStoredAuth();

  if (!authRecoveryTriggered) {
    authRecoveryTriggered = true;
    if (!window.location.pathname.startsWith("/login")) {
      window.location.replace("/login?reason=session_expired");
    }
  }

  return true;
}
