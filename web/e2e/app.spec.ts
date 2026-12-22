import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

test("a blocked claim leads to its receipt and stops the export", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: /Senior Backend Engineer/ }).click();
  await expect(page.locator(".slip")).toContainText("45% is not in your evidence");
  await expect(page.locator(".slip .receipt")).toContainText("38%");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "This draft has blocked claims" })).toBeVisible();
});

test("fixing a sentence updates the verdict while typing and saves a version", async ({ page }) => {
  await page.goto("/#/jobs/3");
  await page.getByRole("button", { name: "Edit" }).click();
  const letter = page.getByRole("textbox", { name: "Letter" });
  await letter.fill("Dear Norrland Grid team,\n\nI reduced PostgreSQL storage cost by 38%.");
  await expect(page.locator(".editor .counts")).toHaveText("1 verified");
  await page.getByRole("button", { name: "Save" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("letter-3.docx");
  await page.getByRole("button", { name: "Versions" }).click();
  await expect(page.getByText("Version 1")).toBeVisible();
});

test("the claim marks work from the keyboard", async ({ page }) => {
  await page.goto("/#/jobs/3");
  const claim = page.locator(".claim.verified").first();
  await claim.focus();
  await page.keyboard.press("Enter");
  await expect(claim).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".slip")).toContainText("Verified");
});

test("a pasted posting becomes a Chinese letter with nothing blocked", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Add posting" }).click();
  await page.getByLabel("Job posting").fill("任职要求\n- 有 CI/CD 平台建设经验\n- 用 Kafka 搭建过数据管道");
  await page.getByLabel("Employer").fill("青禾科技");
  await page.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Write letter" }).click();
  await expect(page.locator(".paper")).toContainText("青禾科技");
  await expect(page.locator(".counts .blocked")).toHaveCount(0);
});

test("language and theme are remembered", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "中文" }).click();
  await page.getByRole("button", { name: "深色模式" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: "职位" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
});

test("an invalid evidence file names the line and keeps the text", async ({ page }) => {
  await page.goto("/#/evidence");
  await page.getByRole("button", { name: "Source" }).click();
  await page.getByRole("textbox").fill("name: A\nitems: [");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("Line");
  await expect(page.getByRole("textbox")).toHaveValue("name: A\nitems: [");
});
