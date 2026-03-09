import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

const API_BASE = "http://localhost:8000";
const ARTIFACT_DIR = path.resolve(process.cwd(), "e2e-artifacts", "full-flow");
const PDF_FIXTURE = path.resolve(process.cwd(), "e2e", "fixtures", "sample-contract.pdf");
const PDF_DETAIL_FIXTURE = path.resolve(process.cwd(), "e2e", "fixtures", "sample-contract-detail.pdf");
const INVALID_FILE_FIXTURE = path.resolve(process.cwd(), "e2e", "fixtures", "not-a-pdf.txt");

const IGNORED_ERROR_PATTERNS = [
  "favicon.ico",
  "chrome-extension://",
  "net::err_aborted",
  "status of 401 (unauthorized)",
];

function isIgnoredBrowserError(value: string) {
  const normalized = value.toLowerCase();
  return IGNORED_ERROR_PATTERNS.some((pattern) => normalized.includes(pattern));
}

function assertNoNewBrowserErrors(errors: string[], startIndex: number, step: string) {
  const newErrors = errors.slice(startIndex).filter((entry) => !isIgnoredBrowserError(entry));
  expect(newErrors, `Browser errors detected during ${step}:\n${newErrors.join("\n")}`).toEqual([]);
}

async function capture(page: any, filename: string) {
  fs.mkdirSync(ARTIFACT_DIR, { recursive: true });
  await page.screenshot({
    path: path.join(ARTIFACT_DIR, filename),
    fullPage: true,
  });
}

test.describe.serial("Full portal user flows", () => {
  test.setTimeout(240000);

  test("validates login, contracts, upload, ingestion, detail, search, chat, admin, and review flows", async ({
    page,
    request,
  }) => {
    const browserErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") {
        browserErrors.push(`console(${page.url()}): ${message.text()}`);
      }
    });
    page.on("pageerror", (error) => {
      browserErrors.push(`pageerror(${page.url()}): ${error.message}`);
    });
    page.on("requestfailed", (req) => {
      browserErrors.push(
        `requestfailed(${page.url()}): ${req.method()} ${req.url()} :: ${req.failure()?.errorText || "unknown"}`
      );
    });

    const unique = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
    const email = `e2e-full-${unique}@test.com`;
    const password = "TestPassword123!@#";
    const fullName = "E2E Full Flow User";
    const organizationName = `E2E Flow Org ${unique}`;

    const signupResponse = await request.post(`${API_BASE}/api/v1/auth/signup`, {
      data: {
        email,
        password,
        full_name: fullName,
        organization_name: organizationName,
      },
    });
    expect(signupResponse.ok(), `Signup failed: ${await signupResponse.text()}`).toBeTruthy();

    let errorMarker = browserErrors.length;
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: /contract\.AI/i })).toBeVisible();
    await expect(page.getByLabel("Email")).toBeVisible();
    await expect(page.getByLabel("Password")).toBeVisible();
    await capture(page, "01-login.png");

    await page.getByLabel("Email").fill(`invalid-${unique}@test.com`);
    await page.getByLabel("Password").fill("WrongPassword123!@#");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/login/);
    await capture(page, "02-login-invalid.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "login page");

    errorMarker = browserErrors.length;
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/contracts**", { timeout: 20000 });
    await expect(page.getByRole("heading", { name: "Contracts" })).toBeVisible();
    await capture(page, "03-contracts-list.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "contracts list load");

    const token = await page.evaluate(() => localStorage.getItem("token"));
    expect(token).toBeTruthy();

    const createContractResponse = await request.post(`${API_BASE}/api/v1/contracts`, {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        title: `E2E Flow Contract ${unique}`,
        party_a: "contract.AI",
        party_b: "Acme Corp",
        total_value: 100000,
      },
    });
    expect(
      createContractResponse.ok(),
      `Contract creation failed: ${await createContractResponse.text()}`
    ).toBeTruthy();
    const contract = await createContractResponse.json();
    const contractId = contract.id as string;

    errorMarker = browserErrors.length;
    await page.getByRole("button", { name: "Start Source Sync" }).click();
    await expect(page.getByText("Enter a Google Drive folder URL/ID or desktop path.")).toBeVisible();

    const contractsUploadInput = page.locator('input[type="file"]').first();
    await contractsUploadInput.setInputFiles(INVALID_FILE_FIXTURE);
    await expect(page.getByText("Only PDF files are allowed.")).toBeVisible();

    await contractsUploadInput.setInputFiles(PDF_FIXTURE);
    await expect(page.getByText(/Uploaded \d+ file\(s\)/)).toBeVisible({ timeout: 20000 });
    await capture(page, "04-upload.png");

    await expect(page.getByRole("heading", { name: "Ingestion Status" })).toBeVisible();
    await expect(page.getByText("sample-contract.pdf")).toBeVisible({ timeout: 30000 });
    await capture(page, "05-ingestion-status.png");

    // Edge case: repeated upload should not crash the page.
    await contractsUploadInput.setInputFiles(PDF_FIXTURE);
    await page.waitForTimeout(1200);
    assertNoNewBrowserErrors(browserErrors, errorMarker, "contracts upload and ingestion flow");

    errorMarker = browserErrors.length;
    await page.goto(`/contracts/${contractId}`);
    await expect(page.getByRole("heading", { name: /E2E Flow Contract/i })).toBeVisible();
    await capture(page, "06-contract-detail-overview.png");

    await page.getByRole("button", { name: /Documents \(/i }).click();
    const detailUploadInput = page.locator('input[type="file"]').first();
    await detailUploadInput.setInputFiles(PDF_DETAIL_FIXTURE);
    await expect(page.getByText("Documents uploaded")).toBeVisible({ timeout: 20000 });
    await expect(page.getByText("sample-contract-detail.pdf")).toBeVisible({ timeout: 30000 });
    await capture(page, "07-contract-detail-documents.png");

    await page.getByRole("button", { name: "Capture Form" }).click();
    await expect(page.getByText("Customer Name")).toBeVisible();
    await page.getByRole("button", { name: "Extracted Data" }).click();
    await capture(page, "08-contract-detail-extraction.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "contract detail flow");

    errorMarker = browserErrors.length;
    await page.goto("/search");
    await expect(page.getByRole("heading", { name: "Search Contracts" })).toBeVisible();
    await page.getByRole("button", { name: "Search" }).click(); // invalid/empty input edge case
    await page.getByPlaceholder("Search by keyword, clause, party name...").fill("Acme");
    await page.getByRole("button", { name: "Search" }).click();
    await page.waitForTimeout(1500);
    await capture(page, "09-search.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "search flow");

    errorMarker = browserErrors.length;
    await page.goto("/chat");
    await expect(page.getByRole("heading", { name: "Contract Chat" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Send" })).toBeDisabled(); // empty input edge case
    await page.getByPlaceholder("Ask about your contracts...").fill("What are the payment terms?");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(
      page.getByText(/Not found in documents|Sources:|I encountered an error while processing your question/i)
    ).toBeVisible({ timeout: 30000 });
    await capture(page, "10-chat.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "chat flow");

    errorMarker = browserErrors.length;
    await page.goto("/admin");
    await page.waitForURL("**/settings");
    await expect(page.getByRole("heading", { name: /Settings & User Access/i })).toBeVisible();
    await page.getByRole("button", { name: "Add Field" }).click();
    const fieldLabelInput = page.getByPlaceholder("Field label").last();
    const fieldKeyInput = page.getByPlaceholder("field_key").last();
    await fieldLabelInput.fill("Customer Region");
    await fieldKeyInput.fill("customer_region");
    await page.getByRole("button", { name: "Save Extraction Template" }).click();
    await expect(page.getByText("Extraction profile saved")).toBeVisible({ timeout: 20000 });
    await capture(page, "11-admin-settings.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "admin flow");

    errorMarker = browserErrors.length;
    await page.goto("/review");
    await expect(page.getByRole("heading", { name: "Review Queue" })).toBeVisible();
    await page.getByRole("button", { name: "Approved" }).click();
    await page.getByRole("button", { name: "Rejected" }).click();
    await page.getByRole("button", { name: "Pending" }).click();
    await capture(page, "12-review-queue.png");
    assertNoNewBrowserErrors(browserErrors, errorMarker, "review queue flow");
  });
});
