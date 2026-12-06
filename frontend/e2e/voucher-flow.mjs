import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, readFile, rm } from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

const frontendDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(frontendDir, "..");
const backendDir = path.join(repoRoot, "backend");
const databaseUrl = process.env.E2E_DATABASE_URL;
const screenshotDir = process.env.E2E_SCREENSHOT_DIR;
const backendPort = 8000;
const frontendPort = 3000;
const fixedExpiryDate = "2027-12-31";

function databaseName(value) {
  return new URL(value.replace(/^postgresql\+\w+:\/\//, "postgresql://")).pathname.slice(1);
}

function assertSafeDatabase() {
  if (!databaseUrl || databaseName(databaseUrl) !== "coffee_voucher_test") {
    throw new Error("E2E_DATABASE_URL must target coffee_voucher_test");
  }
}

function startProcess(command, args, cwd, env) {
  const child = spawn(command, args, {
    cwd,
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  child.stdout.on("data", (chunk) => {
    output += chunk.toString();
  });
  child.stderr.on("data", (chunk) => {
    output += chunk.toString();
  });
  child.getOutput = () => output;
  return child;
}

function wait(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

async function assertPortFree(port) {
  await new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", (error) => {
      if (error.code === "EADDRINUSE") {
        reject(new Error(`Port ${port} is already in use; refusing to reuse an existing server`));
      } else {
        reject(error);
      }
    });
    server.listen(port, "127.0.0.1", () => server.close(resolve));
  });
}

async function waitForHttp(url, child, label) {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw new Error(`${label} exited early:\n${child.getOutput()}`);
    }
    try {
      const response = await fetch(url);
      if (response.status === 200) return;
    } catch {
      // The service is still starting.
    }
    await wait(250);
  }
  throw new Error(`${label} did not become ready:\n${child.getOutput()}`);
}

async function waitForExit(child, label) {
  const exitCode = await new Promise((resolve) => child.once("exit", resolve));
  if (exitCode !== 0) {
    throw new Error(`${label} failed:\n${child.getOutput()}`);
  }
}

async function stopProcess(child) {
  if (!child || child.exitCode !== null) return;
  child.kill("SIGTERM");
  await Promise.race([
    new Promise((resolve) => child.once("exit", resolve)),
    wait(5_000),
  ]);
  if (child.exitCode === null) child.kill("SIGKILL");
}

async function expectRemaining(card, expected) {
  const text = await card.textContent();
  assert.match(text ?? "", new RegExp(`${expected}\\s*杯剩餘`));
}

function waitForApiResponse(page, pathname, method) {
  return page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname === pathname && response.request().method() === method;
  });
}

function waitForApiRequest(page, pathname, method) {
  return page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === pathname && request.method() === method;
  });
}

async function saveScreenshot(page, filename) {
  if (!screenshotDir) return;
  await mkdir(screenshotDir, { recursive: true });
  await page.screenshot({
    path: path.join(screenshotDir, filename),
    fullPage: true,
  });
}

async function main() {
  assertSafeDatabase();
  await assertPortFree(backendPort);
  await assertPortFree(frontendPort);

  const tempDir = await mkdtemp(path.join(os.tmpdir(), "coffee-voucher-m3-"));
  const contextPath = path.join(tempDir, "context.json");
  const diagnosticsPath = path.join(tempDir, "failure.zip");
  const commonEnv = { ...process.env, E2E_DATABASE_URL: databaseUrl };
  const setup = startProcess(
    "uv",
    ["run", "python", "e2e/prepare_playwright_db.py"],
    backendDir,
    { ...commonEnv, E2E_CONTEXT_PATH: contextPath, PYTHONPATH: backendDir },
  );
  let backend;
  let frontend;
  let browser;
  let context;
  try {
    await waitForExit(setup, "E2E database setup");
    const seed = JSON.parse(await readFile(contextPath, "utf8"));

    backend = startProcess(
      "uv",
      ["run", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(backendPort)],
      backendDir,
      { ...commonEnv, DATABASE_URL: databaseUrl },
    );
    await waitForHttp(`http://127.0.0.1:${backendPort}/health`, backend, "Backend");

    frontend = startProcess(
      process.execPath,
      [path.join(frontendDir, "node_modules/next/dist/bin/next"), "dev", "--hostname", "127.0.0.1", "--port", String(frontendPort)],
      frontendDir,
      {
        ...process.env,
        CI: "1",
        NEXT_PUBLIC_API_BASE_URL: `http://127.0.0.1:${backendPort}`,
        NEXT_TELEMETRY_DISABLED: "1",
      },
    );
    await waitForHttp(`http://127.0.0.1:${frontendPort}/`, frontend, "Frontend");

    browser = await chromium.launch({ channel: "chrome", headless: true });
    context = await browser.newContext();
    await context.tracing.start({ screenshots: true, snapshots: true });
    const page = await context.newPage();
    const productName = `M3 Playwright Coffee ${Date.now()}`;

    await page.goto(`http://127.0.0.1:${frontendPort}/`);
    await page.getByLabel("店家 ID").fill(String(seed.merchant_id));
    await page.getByLabel("消費者 ID").fill(String(seed.user_id));
    await page.getByLabel("商品名稱").fill(productName);
    await page.getByLabel("購買杯數").fill("10");
    await page.getByLabel("到期日").fill(fixedExpiryDate);
    const purchaseRequestPromise = waitForApiRequest(
      page,
      `/merchants/${seed.merchant_id}/purchases`,
      "POST",
    );
    const purchaseResponsePromise = waitForApiResponse(
      page,
      `/merchants/${seed.merchant_id}/purchases`,
      "POST",
    );
    const initialListResponsePromise = waitForApiResponse(
      page,
      `/users/${seed.user_id}/vouchers`,
      "GET",
    );
    await page.getByRole("button", { name: "建立寄杯並查詢" }).click();
    const purchaseRequest = await purchaseRequestPromise;
    const purchaseResponse = await purchaseResponsePromise;
    const initialListResponse = await initialListResponsePromise;
    const purchaseBody = JSON.parse(purchaseRequest.postData() ?? "{}");
    assert.equal(purchaseBody.expires_at, "2027-12-31T16:00:00Z");
    assert.equal(purchaseResponse.status(), 201);
    assert.equal(initialListResponse.status(), 200);
    const createdVoucher = await purchaseResponse.json();
    await page.getByText(/已建立 Purchase/).waitFor();

    const card = page.locator("article").filter({ hasText: productName }).first();
    await expectRemaining(card, 10);
    assert.match((await card.textContent()) ?? "", /2027\/12\/31/);
    await saveScreenshot(page, "01-create-success.png");

    const lookupResponsePromise = waitForApiResponse(
      page,
      `/users/${seed.user_id}/vouchers`,
      "GET",
    );
    await page.getByRole("button", { name: "查詢寄杯" }).click();
    const lookupResponse = await lookupResponsePromise;
    assert.equal(lookupResponse.status(), 200);
    await page.getByText("已查詢 1 張寄杯").waitFor();
    await expectRemaining(card, 10);
    assert.match((await card.textContent()) ?? "", /2027\/12\/31/);
    await saveScreenshot(page, "02-query-10-cups.png");

    const redemptionPath =
      `/merchants/${seed.merchant_id}/vouchers/${createdVoucher.voucher_id}/redemptions`;
    const expectedRemaining = [9, 8, 7];
    const idempotencyKeys = new Set();

    for (const remaining of expectedRemaining) {
      const redemptionRequestPromise = waitForApiRequest(page, redemptionPath, "POST");
      const redemptionResponsePromise = waitForApiResponse(page, redemptionPath, "POST");
      const redemptionListResponsePromise = waitForApiResponse(
        page,
        `/users/${seed.user_id}/vouchers`,
        "GET",
      );
      await card.getByRole("button", { name: "確認核銷 1 杯" }).click();
      const redemptionRequest = await redemptionRequestPromise;
      const redemptionResponse = await redemptionResponsePromise;
      const redemptionListResponse = await redemptionListResponsePromise;
      const idempotencyKey = redemptionRequest.headers()["idempotency-key"];
      assert.ok(idempotencyKey);
      assert.equal(idempotencyKeys.has(idempotencyKey), false);
      idempotencyKeys.add(idempotencyKey);
      assert.equal(redemptionResponse.status(), 201);
      assert.equal(redemptionListResponse.status(), 200);
      const redemption = await redemptionResponse.json();
      assert.equal(redemption.redeemed_cups, 1);
      assert.equal(redemption.remaining_cups, remaining);
      await page.getByText(`已核銷 1 杯，剩餘 ${remaining} 杯`).waitFor();
      await expectRemaining(card, remaining);
      assert.match((await card.textContent()) ?? "", /2027\/12\/31/);
      if (remaining === 9) {
        await saveScreenshot(page, "03-after-one-redemption-9-cups.png");
      }

      const lookupResponsePromise = waitForApiResponse(
        page,
        `/users/${seed.user_id}/vouchers`,
        "GET",
      );
      await page.getByRole("button", { name: "查詢寄杯" }).click();
      const lookupResponse = await lookupResponsePromise;
      assert.equal(lookupResponse.status(), 200);
      await page.getByText("已查詢 1 張寄杯").waitFor();
      await expectRemaining(card, remaining);
    }

    assert.equal(idempotencyKeys.size, 3);
    await saveScreenshot(page, "04-after-three-redemptions-7-cups.png");

    await context.tracing.stop();
    console.log("M3 Playwright smoke test passed: 10 cups -> 9 cups -> 8 cups -> 7 cups");
  } catch (error) {
    if (context) {
      await context.tracing.stop({ path: diagnosticsPath }).catch(() => undefined);
    }
    console.error(error instanceof Error ? error.message : error);
    if (existsSync(diagnosticsPath)) console.error(`Diagnostics: ${diagnosticsPath}`);
    process.exitCode = 1;
  } finally {
    await browser?.close();
    await stopProcess(frontend);
    await stopProcess(backend);
    await stopProcess(setup);
    await rm(tempDir, { recursive: true, force: true });
  }
}

await main();
