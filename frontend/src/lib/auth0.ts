import { createAuth0Client, Auth0Client } from "@auth0/auth0-spa-js";

const AUTH_MODE = (process.env.NEXT_PUBLIC_AUTH_MODE || "local").trim().toLowerCase();
const AUTH0_DOMAIN = (process.env.NEXT_PUBLIC_AUTH0_DOMAIN || "").trim();
const AUTH0_CLIENT_ID = (process.env.NEXT_PUBLIC_AUTH0_CLIENT_ID || "").trim();
const AUTH0_AUDIENCE = (process.env.NEXT_PUBLIC_AUTH0_AUDIENCE || "").trim();
const AUTH0_CONNECTION = (process.env.NEXT_PUBLIC_AUTH0_CONNECTION || "google-oauth2").trim();

let auth0ClientPromise: Promise<Auth0Client> | null = null;

export function isAuth0ModeEnabled(): boolean {
  return AUTH_MODE === "auth0" || AUTH_MODE === "hybrid";
}

export function isAuth0Configured(): boolean {
  return Boolean(AUTH0_DOMAIN && AUTH0_CLIENT_ID);
}

export function isAuth0Enabled(): boolean {
  return isAuth0ModeEnabled() && isAuth0Configured();
}

export function getAuth0ConfigurationWarning(): string | null {
  if (isAuth0ModeEnabled() && !isAuth0Configured()) {
    return "Auth0 is enabled by mode, but domain/client ID are missing in frontend environment variables.";
  }
  return null;
}

function getRedirectUri(): string {
  if (typeof window === "undefined") return "";
  return `${window.location.origin}/auth/callback`;
}

async function getAuth0Client(): Promise<Auth0Client> {
  if (!AUTH0_DOMAIN || !AUTH0_CLIENT_ID) {
    throw new Error("Auth0 is not configured in frontend environment variables.");
  }

  if (!auth0ClientPromise) {
    auth0ClientPromise = createAuth0Client({
      domain: AUTH0_DOMAIN,
      clientId: AUTH0_CLIENT_ID,
      authorizationParams: {
        redirect_uri: getRedirectUri(),
        audience: AUTH0_AUDIENCE || undefined,
        scope: "openid profile email",
      },
      cacheLocation: "localstorage",
    });
  }

  return auth0ClientPromise;
}

export async function startAuth0GoogleLogin(screenHint: "login" | "signup" = "login") {
  const client = await getAuth0Client();
  await client.loginWithRedirect({
    authorizationParams: {
      connection: AUTH0_CONNECTION,
      screen_hint: screenHint,
      redirect_uri: getRedirectUri(),
    },
  });
}

export async function handleAuth0Callback() {
  const client = await getAuth0Client();
  await client.handleRedirectCallback();
  const idToken = (await client.getIdTokenClaims())?.__raw;
  if (!idToken) {
    throw new Error("Failed to retrieve Auth0 ID token.");
  }

  return idToken;
}
