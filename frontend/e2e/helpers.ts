import { Page, expect } from '@playwright/test';

const API_BASE = 'http://localhost:8000';
const TEST_USER = {
  email: `e2e-${Date.now()}@test.com`,
  password: 'TestPassword123!@#',
  fullName: 'E2E Test User',
  orgName: 'E2E Test Org',
};

export { TEST_USER, API_BASE };

export async function signupViaAPI(): Promise<{ token: string; userId: string; tenantId: string }> {
  const res = await fetch(`${API_BASE}/api/v1/auth/signup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email: TEST_USER.email,
      password: TEST_USER.password,
      full_name: TEST_USER.fullName,
      organization_name: TEST_USER.orgName,
    }),
  });

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`Signup failed: ${res.status} ${body}`);
  }

  const data = await res.json();
  return {
    token: data.access_token,
    userId: data.user_id,
    tenantId: data.tenant_id,
  };
}

export async function loginViaUI(page: Page, email?: string, password?: string) {
  await page.goto('/login');
  await page.fill('input[type="email"]', email || TEST_USER.email);
  await page.fill('input[type="password"]', password || TEST_USER.password);
  await page.click('button[type="submit"]');
  await page.waitForURL('**/contracts**', { timeout: 10000 });
}

export async function signupViaUI(page: Page) {
  await page.goto('/signup');
  await page.fill('input[name="fullName"], input[placeholder*="name" i]', TEST_USER.fullName);
  await page.fill('input[name="email"], input[type="email"]', TEST_USER.email);
  await page.fill('input[name="orgName"], input[placeholder*="organization" i]', TEST_USER.orgName);
  await page.fill('input[name="password"], input[type="password"]', TEST_USER.password);
  await page.click('button[type="submit"]');
  await page.waitForURL('**/contracts**', { timeout: 10000 });
}

export async function setAuthToken(page: Page, token: string) {
  await page.evaluate((t) => {
    localStorage.setItem('token', t);
  }, token);
}
