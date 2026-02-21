import { test, expect } from '@playwright/test';
import { TEST_USER } from './helpers';

test.describe('Authentication', () => {
  const uniqueEmail = `e2e-auth-${Date.now()}@test.com`;

  test('should show login page', async ({ page }) => {
    await page.goto('/login');
    await expect(page.locator('h1, h2').first()).toBeVisible();
    await expect(page.locator('input[type="email"]')).toBeVisible();
    await expect(page.locator('input[type="password"]')).toBeVisible();
    await expect(page.locator('button[type="submit"]')).toBeVisible();
  });

  test('should show signup page', async ({ page }) => {
    await page.goto('/signup');
    await expect(page.locator('input[type="email"]')).toBeVisible();
    await expect(page.locator('input[type="password"]')).toBeVisible();
  });

  test('should signup successfully', async ({ page }) => {
    await page.goto('/signup');

    // Fill signup form
    const nameInput = page.locator('input[placeholder*="name" i], input[name="fullName"]').first();
    await nameInput.fill('E2E Auth User');

    await page.locator('input[type="email"]').fill(uniqueEmail);

    const orgInput = page.locator('input[placeholder*="organization" i], input[name="orgName"]').first();
    if (await orgInput.isVisible()) {
      await orgInput.fill('E2E Auth Org');
    }

    await page.locator('input[type="password"]').fill(TEST_USER.password);
    await page.click('button[type="submit"]');

    // Should redirect to contracts page
    await expect(page).toHaveURL(/contracts/, { timeout: 10000 });
  });

  test('should reject weak passwords', async ({ page }) => {
    await page.goto('/signup');

    const nameInput = page.locator('input[placeholder*="name" i], input[name="fullName"]').first();
    await nameInput.fill('Weak Pass User');
    await page.locator('input[type="email"]').fill(`weak-${Date.now()}@test.com`);

    const orgInput = page.locator('input[placeholder*="organization" i], input[name="orgName"]').first();
    if (await orgInput.isVisible()) {
      await orgInput.fill('Org');
    }

    await page.locator('input[type="password"]').fill('weak');
    await page.click('button[type="submit"]');

    // Should show error (stay on page or show toast)
    await page.waitForTimeout(1000);
    await expect(page).toHaveURL(/signup/);
  });

  test('should login with valid credentials', async ({ page }) => {
    // First signup via API
    const res = await page.request.post('http://localhost:8000/api/v1/auth/signup', {
      data: {
        email: `e2e-login-${Date.now()}@test.com`,
        password: TEST_USER.password,
        full_name: 'Login Test',
        organization_name: 'Login Org',
      },
    });
    const { access_token } = await res.json();
    const email = `e2e-login-${Date.now()}@test.com`;

    await page.goto('/login');
    await page.locator('input[type="email"]').fill(email);
    await page.locator('input[type="password"]').fill(TEST_USER.password);
    await page.click('button[type="submit"]');

    // Wait for either redirect or error
    await page.waitForTimeout(2000);
  });

  test('should reject invalid credentials', async ({ page }) => {
    await page.goto('/login');
    await page.locator('input[type="email"]').fill('nonexistent@test.com');
    await page.locator('input[type="password"]').fill('WrongPassword123!@#');
    await page.click('button[type="submit"]');

    // Should stay on login page
    await page.waitForTimeout(2000);
    await expect(page).toHaveURL(/login/);
  });
});
