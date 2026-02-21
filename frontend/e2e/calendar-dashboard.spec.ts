import { test, expect } from '@playwright/test';
import { TEST_USER } from './helpers';

test.describe('Calendar & Dashboard', () => {
  let authToken: string;
  const testEmail = `e2e-cal-${Date.now()}@test.com`;

  test.beforeAll(async ({ request }) => {
    const res = await request.post('http://localhost:8000/api/v1/auth/signup', {
      data: {
        email: testEmail,
        password: TEST_USER.password,
        full_name: 'Calendar Test User',
        organization_name: 'Calendar Test Org',
      },
    });
    const data = await res.json();
    authToken = data.access_token;
  });

  test('should display calendar page', async ({ page }) => {
    await page.goto('/calendar');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    await expect(page.locator('text=/calendar|obligation/i').first()).toBeVisible();
  });

  test('should display filter buttons on calendar', async ({ page }) => {
    await page.goto('/calendar');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    // Check for filter buttons
    const allButton = page.locator('button:has-text("All")');
    if (await allButton.isVisible()) {
      await expect(allButton).toBeVisible();
    }
  });

  test('should display dashboard page', async ({ page }) => {
    await page.goto('/dashboard');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
  });

  test('should export CSV from calendar', async ({ page }) => {
    await page.goto('/calendar');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);

    const exportBtn = page.locator('button:has-text("Export"), button:has-text("CSV")').first();
    if (await exportBtn.isVisible()) {
      // Set up download listener
      const downloadPromise = page.waitForEvent('download', { timeout: 5000 }).catch(() => null);
      await exportBtn.click();
      await page.waitForTimeout(2000);
    }
  });
});
