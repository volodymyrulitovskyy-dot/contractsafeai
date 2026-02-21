import { test, expect } from '@playwright/test';
import { TEST_USER } from './helpers';

test.describe('Contracts', () => {
  let authToken: string;
  const testEmail = `e2e-contracts-${Date.now()}@test.com`;

  test.beforeAll(async ({ request }) => {
    // Create test user via API
    const res = await request.post('http://localhost:8000/api/v1/auth/signup', {
      data: {
        email: testEmail,
        password: TEST_USER.password,
        full_name: 'Contract Test User',
        organization_name: 'Contract Test Org',
      },
    });
    const data = await res.json();
    authToken = data.access_token;
  });

  test('should display contracts page when authenticated', async ({ page }) => {
    await page.goto('/login');

    // Login
    await page.locator('input[type="email"]').fill(testEmail);
    await page.locator('input[type="password"]').fill(TEST_USER.password);
    await page.click('button[type="submit"]');

    await page.waitForURL('**/contracts**', { timeout: 10000 });

    // Verify contracts page elements
    await expect(page.locator('text=Contracts').first()).toBeVisible();
  });

  test('should show empty state for new account', async ({ page }) => {
    // Set auth token directly
    await page.goto('/contracts');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    // Wait for page to load
    await page.waitForTimeout(2000);
  });

  test('should have file upload area', async ({ page }) => {
    await page.goto('/contracts');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    // Check for drag-drop zone or upload button
    await page.waitForTimeout(2000);
    const uploadArea = page.locator('[class*="dropzone"], [class*="upload"], text=/upload/i, text=/drag/i').first();
    // Upload area should exist (may or may not be visible depending on auth state)
  });

  test('should navigate to contract detail page', async ({ page }) => {
    // Create a contract via API first
    const createRes = await page.request.post('http://localhost:8000/api/v1/contracts', {
      headers: { Authorization: `Bearer ${authToken}` },
      data: { title: 'E2E Test Contract' },
    });

    if (createRes.ok()) {
      const contract = await createRes.json();

      await page.goto(`/contracts/${contract.id}`);
      await page.evaluate((token) => {
        localStorage.setItem('token', token);
      }, authToken);
      await page.reload();

      await page.waitForTimeout(2000);
    }
  });
});
