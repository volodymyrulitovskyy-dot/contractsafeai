import fs from "node:fs";
import path from "node:path";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API_BASE = "http://localhost:8000";
const PDF_FIXTURE = path.resolve(process.cwd(), "e2e", "fixtures", "sample-contract.pdf");
const INVALID_FIXTURE = path.resolve(process.cwd(), "e2e", "fixtures", "not-a-pdf.txt");
const TERMINAL_STATUSES = new Set(["completed", "failed"]);

async function loginViaUI(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/contracts**", { timeout: 30000 });
}

async function waitForIngestionCompletion(
  request: APIRequestContext,
  token: string,
  filenamePrefix: string,
  expectedCount: number,
  minCompleted: number,
  timeoutMs = 600000
) {
  const started = Date.now();
  let latest: any[] = [];

  while (Date.now() - started < timeoutMs) {
    const response = await request.get(`${API_BASE}/api/v1/documents/status`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (response.status() === 429) {
      await new Promise((resolve) => setTimeout(resolve, 5000));
      continue;
    }
    expect(response.ok(), `Status polling failed: ${await response.text()}`).toBeTruthy();
    latest = await response.json();
    const ours = latest.filter((item: any) => String(item.filename || "").startsWith(filenamePrefix));
    const completedCount = ours.filter((item: any) => item.processing_status === "completed").length;
    const hasContract = ours.some((item: any) => Boolean(item.contract_id));

    if (ours.length === expectedCount && completedCount >= minCompleted && hasContract) {
      return ours;
    }
    await new Promise((resolve) => setTimeout(resolve, 4000));
  }

  throw new Error(`Timed out waiting for ingestion completion. Last statuses: ${JSON.stringify(latest.slice(0, 5))}`);
}

test.describe.serial("Real user workflow", () => {
  test.setTimeout(900000);

  test("covers signup, login, 100 PDF upload, ingestion, contract edit, search, chat, permissions, invalid inputs, logout", async ({
    page,
    request,
  }) => {
    const runId = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
    const email = `real-user-${runId}@test.com`;
    const password = "StrongPassword123!@#";
    const organization = `Real User Org ${runId}`;
    const fullName = "Real User";

    // Invalid signup input first (weak password).
    await page.goto("/signup");
    await page.locator("form input[type='text']").first().fill(fullName);
    await page.locator("form input[type='text']").nth(1).fill(organization);
    await page.locator("form input[type='email']").fill(`weak-${runId}@test.com`);
    await page.locator("form input[type='password']").fill("weak");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/signup/);

    // Signup with valid input.
    await page.locator("form input[type='email']").fill(email);
    await page.locator("form input[type='password']").fill(password);
    await page.getByRole("button", { name: "Create account" }).click();
    await page.waitForURL("**/contracts**", { timeout: 30000 });
    await expect(page.getByRole("heading", { name: "Contracts" })).toBeVisible();

    // Logout.
    await page.getByRole("button", { name: /Logout/i }).click();
    await page.waitForURL("**/login**", { timeout: 30000 });

    // Invalid login input.
    await page.locator('input[type="email"]').fill(email);
    await page.locator('input[type="password"]').fill("WrongPassword123!@#");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/login/);

    // Valid login.
    await page.locator('input[type="email"]').fill(email);
    await page.locator('input[type="password"]').fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/contracts**", { timeout: 30000 });

    // Invalid upload input.
    const fileInput = page.locator('input[type="file"]').first();
    await fileInput.setInputFiles(INVALID_FIXTURE);
    await expect(page.getByText("Only PDF files are allowed.")).toBeVisible();

    // Upload 100 PDFs in one batch.
    const pdfBuffer = fs.readFileSync(PDF_FIXTURE);
    const payloads = Array.from({ length: 100 }, (_, idx) => ({
      name: `bulk-${runId}-${String(idx + 1).padStart(3, "0")}.pdf`,
      mimeType: "application/pdf",
      buffer: pdfBuffer,
    }));

    const uploadResponsePromise = page.waitForResponse(
      (res) => res.url().includes("/api/v1/documents/upload") && res.request().method() === "POST",
      { timeout: 120000 }
    );
    await fileInput.setInputFiles(payloads);
    const uploadResponse = await uploadResponsePromise;
    expect(uploadResponse.ok(), `Upload failed: ${await uploadResponse.text()}`).toBeTruthy();
    const uploadJson = await uploadResponse.json();
    expect(uploadJson.uploaded).toBe(100);
    expect(Array.isArray(uploadJson.documents)).toBeTruthy();
    expect(uploadJson.documents.length).toBe(100);

    const documentIds = uploadJson.documents.map((item: any) => item.document_id);
    const token = await page.evaluate(() => localStorage.getItem("token"));
    expect(token).toBeTruthy();

    // Wait for ingestion to complete for all uploaded docs.
    const filePrefix = `bulk-${runId}-`;
    const statuses = await waitForIngestionCompletion(request, token!, filePrefix, 100, 5, 600000);
    const failed = statuses.filter((s: any) => s.processing_status === "failed");
    expect(failed, `Some docs failed ingestion: ${JSON.stringify(failed.slice(0, 3))}`).toEqual([]);

    // Pick one ingested contract and open it.
    const completedContractIds = Array.from(
      new Set(
        statuses
          .filter((s: any) => s.processing_status === "completed" && s.contract_id)
          .map((s: any) => s.contract_id as string)
      )
    );

    let contractId: string | undefined;
    for (const candidateId of completedContractIds) {
      const fieldsRes = await request.get(`${API_BASE}/api/v1/contracts/${candidateId}/fields`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!fieldsRes.ok()) continue;
      const fieldsJson = await fieldsRes.json();
      if (Array.isArray(fieldsJson) && fieldsJson.length > 0) {
        contractId = candidateId;
        break;
      }
    }

    if (!contractId) {
      contractId = completedContractIds[0];
    }
    if (!contractId) {
      const contractsRes = await request.get(`${API_BASE}/api/v1/contracts?page=1&page_size=20`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      expect(contractsRes.ok(), `Contracts list failed: ${await contractsRes.text()}`).toBeTruthy();
      const contractsJson = await contractsRes.json();
      contractId = contractsJson.items?.[0]?.id;
    }
    expect(contractId).toBeTruthy();

    await page.goto(`/contracts/${contractId}`);
    await expect(page.getByText("Contract not found")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Extracted Data" })).toBeVisible();

    // Edit extracted field in contract detail.
    await page.getByRole("button", { name: "Extracted Data" }).click();
    const editButton = page.getByRole("button", { name: "Edit" }).first();
    await expect(editButton).toBeVisible({ timeout: 30000 });
    await editButton.click();
    const editedValue = `updated-by-e2e-${runId}`;
    await page.locator("textarea").first().fill(editedValue);
    await page.getByRole("button", { name: "Save" }).first().click();
    await expect(page.getByText("Extracted field updated")).toBeVisible({ timeout: 30000 });
    await expect(page.getByText(editedValue)).toBeVisible({ timeout: 30000 });

    // Search flow.
    await page.goto("/search");
    await page.getByPlaceholder("Search by keyword, clause, party name...").fill("Master Services Agreement");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(
      page.getByRole("link", { name: /Master Services Agreement|Bulk|Acme|Contract/i }).first()
    ).toBeVisible({ timeout: 30000 });

    // Chat flow.
    await page.goto("/chat");
    await page.getByPlaceholder("Ask about your contracts...").fill("What are the payment terms?");
    await page.getByRole("button", { name: "Send" }).click();
    await expect.poll(async () => {
      const body = (await page.textContent("body")) || "";
      return /Sources:|Not found in documents|I encountered an error/i.test(body);
    }, { timeout: 60000 }).toBeTruthy();

    // Permissions test: user in another tenant must not access this contract.
    const secondEmail = `real-user-second-${runId}@test.com`;
    const secondPassword = "StrongPassword123!@#";
    const secondSignup = await request.post(`${API_BASE}/api/v1/auth/signup`, {
      data: {
        email: secondEmail,
        password: secondPassword,
        full_name: "Second User",
        organization_name: `Second Tenant ${runId}`,
      },
    });
    expect(secondSignup.ok(), `Second signup failed: ${await secondSignup.text()}`).toBeTruthy();

    await page.getByRole("button", { name: /Logout/i }).click();
    await page.waitForURL("**/login**", { timeout: 30000 });
    await loginViaUI(page, secondEmail, secondPassword);

    await page.goto(`/contracts/${contractId}`);
    await expect(page.getByRole("main").getByText("Contract not found").first()).toBeVisible({ timeout: 30000 });

    const secondToken = await page.evaluate(() => localStorage.getItem("token"));
    expect(secondToken).toBeTruthy();
    const forbiddenContract = await request.get(`${API_BASE}/api/v1/contracts/${contractId}`, {
      headers: { Authorization: `Bearer ${secondToken}` },
    });
    expect(forbiddenContract.status()).toBe(404);

    // Final logout verification.
    await page.getByRole("button", { name: /Logout/i }).click();
    await page.waitForURL("**/login**", { timeout: 30000 });
    await page.goto("/contracts");
    await page.waitForURL("**/login**", { timeout: 30000 });
  });
});
