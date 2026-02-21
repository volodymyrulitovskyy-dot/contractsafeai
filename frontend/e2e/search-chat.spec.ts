import { test, expect } from '@playwright/test';
import { TEST_USER } from './helpers';

test.describe('Search & Chat', () => {
  let authToken: string;
  const testEmail = `e2e-search-${Date.now()}@test.com`;

  test.beforeAll(async ({ request }) => {
    const res = await request.post('http://localhost:8000/api/v1/auth/signup', {
      data: {
        email: testEmail,
        password: TEST_USER.password,
        full_name: 'Search Test User',
        organization_name: 'Search Test Org',
      },
    });
    const data = await res.json();
    authToken = data.access_token;
  });

  test('should display search page', async ({ page }) => {
    await page.goto('/search');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    await expect(page.locator('input[type="text"], input[type="search"], input[placeholder*="search" i]').first()).toBeVisible();
  });

  test('should perform a search', async ({ page }) => {
    await page.goto('/search');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();
    await page.waitForTimeout(1000);

    const searchInput = page.locator('input[type="text"], input[type="search"], input[placeholder*="search" i]').first();
    await searchInput.fill('contract');

    // Press enter or click search button
    const searchBtn = page.locator('button:has-text("Search"), button[type="submit"]').first();
    if (await searchBtn.isVisible()) {
      await searchBtn.click();
    } else {
      await searchInput.press('Enter');
    }

    await page.waitForTimeout(2000);
  });

  test('should display chat page', async ({ page }) => {
    await page.goto('/chat');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();

    await page.waitForTimeout(2000);
    // Should have a message input area
    const chatInput = page.locator('input, textarea').last();
    await expect(chatInput).toBeVisible();
  });

  test('should send a chat message', async ({ page }) => {
    await page.goto('/chat');
    await page.evaluate((token) => {
      localStorage.setItem('token', token);
    }, authToken);
    await page.reload();
    await page.waitForTimeout(1000);

    const chatInput = page.locator('textarea, input[placeholder*="ask" i], input[placeholder*="message" i]').first();
    if (await chatInput.isVisible()) {
      await chatInput.fill('What contracts do I have?');

      // Submit
      const sendBtn = page.locator('button:has-text("Send"), button[type="submit"]').first();
      if (await sendBtn.isVisible()) {
        await sendBtn.click();
      } else {
        await chatInput.press('Enter');
      }

      await page.waitForTimeout(3000);
    }
  });
});
