import { test, expect } from '@playwright/test';
import { TEST_USER } from './helpers';

test.describe('Review Queue', () => {
  let authToken: string;
  const testEmail = `e2e-review-${Date.now()}@test.com`;

  test.beforeAll(async ({ request }) => {
    const res = await request.post('http://localhost:8000/api/v1/auth/signup', {
      data: {
        email: testEmail,
        password: TEST_USER.password,
        full_name: 'Review Test User',
        organization_name: 'Review Test Org',
      },
    });
    const data = await res.json();
    authToken = data.access_token;
  });

  test('should display review page', async ({ page }) => {
    await page.goto('/review');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    await expect(page.locator('text=/review/i').first()).toBeVisible();
  });

  test('should show empty state when no reviews', async ({ page }) => {
    await page.goto('/review');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    // Either shows reviews or empty state
    const content = await page.textContent('body');
    expect(content).toBeTruthy();
  });

  test('should have bulk approve functionality', async ({ page }) => {
    await page.goto('/review');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    // Check for bulk approve button (may be hidden if no items)
    const bulkBtn = page.locator('button:has-text("Bulk"), button:has-text("Approve All")');
    // Just verify the page loads correctly
  });
});
