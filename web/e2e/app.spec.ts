import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => { throw error; });
});

test("a blocked claim leads to its receipt and stops the export", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: /Senior Backend Engineer/ }).click();
  await expect(page.locator(".slips")).toContainText("45% is not in your evidence");
  await expect(page.locator(".slips .receipt")).toContainText("38%");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await expect(page.getByRole("dialog", { name: /2 blocked, 2 to review/ })).toBeVisible();
});

test("fixing a sentence updates the verdict while typing and saves a version", async ({ page }) => {
  await page.goto("/#/jobs/3");
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await expect(page.locator(".mirror mark.blocked")).toHaveCount(2);
  const letter = page.getByRole("textbox", { name: "Letter" });
  await letter.fill("Dear Norrland Grid team,\n\nI reduced PostgreSQL storage cost by 38%.");
  await expect(page.locator(".counts")).toHaveText("1 verified");
  await page.getByRole("button", { name: "Save" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("Norrland-Grid-Senior-Backend-Engineer-letter.docx");
  await page.getByRole("button", { name: "Versions" }).click();
  await expect(page.getByText("Version 1")).toBeVisible();
});

test("the claim marks work from the keyboard", async ({ page }) => {
  await page.goto("/#/jobs/3");
  const claim = page.locator(".claim.verified").first();
  await claim.focus();
  await page.keyboard.press("Enter");
  await expect(claim).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".slips")).toContainText("Verified");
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

test("unsaved text survives leaving the page and is only discarded on request", async ({ page }) => {
  await page.goto("/#/jobs/1");
  await page.getByRole("button", { name: "Build CV" }).or(page.getByRole("button", { name: "Write letter" })).first().click();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const letter = page.getByRole("textbox", { name: "Letter" });
  await letter.fill("Dear team,\n\nHalf a thought");
  await page.getByRole("link", { name: "All jobs" }).click();
  await page.goBack();
  await expect(letter).toHaveValue(/Half a thought/);
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Discard" }).click();
  await page.reload();
  await expect(page.locator(".paper")).not.toContainText("Half a thought");
});

test("a missing fact is added next to the sentence that needs it", async ({ page }) => {
  await page.goto("/#/jobs/3");
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const letter = page.getByRole("textbox", { name: "Letter" });
  await letter.fill("I cut parser crashes by 37%.");
  await page.getByRole("button", { name: "Add evidence" }).click();
  await page.getByLabel("Where").selectOption({ index: 1 });
  await page.getByRole("dialog").getByRole("textbox", { name: "In English" }).fill("Cut parser crashes by 37%.");
  await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(page.locator(".counts")).toHaveText("1 verified");
  await expect(letter).toHaveValue("I cut parser crashes by 37%.");
});

test("a failed check does not keep an old verdict", async ({ page }) => {
  await page.goto("/#/jobs/3");
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const letter = page.getByRole("textbox", { name: "Letter" });
  await letter.fill("I reduced PostgreSQL storage cost by 38%.");
  await expect(page.locator(".counts")).toHaveText("1 verified");
  await page.route("**/api/check", (route) => route.abort());
  await letter.fill("I reduced PostgreSQL storage cost by 99%.");
  await expect(page.locator(".counts")).toHaveText("");
  await expect(page.locator(".editing-bar .error")).toBeVisible();
  await expect(page.locator(".mirror mark.verified", { hasText: "99%" })).toHaveCount(0);
  await page.unroute("**/api/check");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator(".mirror mark.blocked", { hasText: "99%" })).toHaveCount(1);
});

test("the reason stays in view while editing on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await page.goto("/#/jobs/3");
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByRole("textbox", { name: "Letter" }).fill(`${"I built CI/CD platforms.\n\n".repeat(12)}I cut cost by 45%.`);
  await expect(page.locator(".dock")).toBeInViewport();
  await expect(page.locator(".dock")).toContainText("45% is not in your evidence");
  await expect(page.getByRole("button", { name: "Save" })).toBeInViewport();
});

test("one fact is corrected on its own card, and a stale translation is pointed out", async ({ page }) => {
  await page.goto("/#/evidence");
  const card = page.locator(".receipt", { hasText: "38%" }).first();
  await card.getByRole("button", { name: /Edit fact/ }).click();
  const english = page.getByRole("dialog").getByRole("textbox", { name: "In English" });
  await english.fill((await english.inputValue()).replace("38%", "36%"));
  await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(page.locator(".receipt", { hasText: "36%" })).toContainText("The figures differ between the two languages");
});

test("the name and employer of a job can be corrected", async ({ page }) => {
  await page.goto("/#/jobs/1");
  await page.getByRole("button", { name: "Edit job" }).click();
  await page.getByLabel("Employer").fill("Renamed Ltd");
  await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(page.locator(".summary")).toContainText("Renamed Ltd");
});

test("an experience is added, corrected and deleted without a source file", async ({ page }) => {
  await page.goto("/#/evidence");
  await page.getByRole("button", { name: "Add experience" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Role, project or degree").fill("Lighthouse keeper");
  await dialog.getByLabel("Start").fill("soon");
  await dialog.getByRole("checkbox").check();
  await dialog.getByLabel("Skills").fill("Radio, First aid");
  await dialog.getByLabel(/^Fact/).fill("- Kept 3 lamps lit\n  through the winter.\n- Logged 40 ships.");
  await dialog.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Keep editing" }).click();
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByRole("alert")).toContainText("2022-03");
  await dialog.getByLabel("Start").fill("April 2019");
  await dialog.getByRole("button", { name: "Save" }).click();
  const item = page.locator(".item", { hasText: "Lighthouse keeper" });
  await expect(item).toContainText("2019-04 – present");
  await expect(item.locator(".receipt")).toHaveText([/Kept 3 lamps lit through the winter\./, /Logged 40 ships\./]);
  await item.getByRole("button", { name: /Edit fact/ }).first().click();
  await dialog.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog", { name: "Delete this fact?" }).getByRole("button", { name: "Delete" }).click();
  await expect(item.locator(".receipt")).toHaveCount(1);
  await item.getByRole("button", { name: /Edit experience/ }).click();
  await dialog.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog", { name: /and its facts/ }).getByRole("button", { name: "Delete" }).click();
  await expect(item).toHaveCount(0);
});

test("the head of a pasted posting is filled in and can be corrected before saving", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Add posting" }).click();
  await page.getByLabel("Job posting").fill("Data Analyst\nFjordline Analytics\n\nRequirements\n- Python");
  await expect(page.getByLabel("Employer")).toHaveValue("Fjordline Analytics");
  await page.getByLabel("Title").fill("Senior Analyst");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Senior Analyst");
  await expect(page.locator(".summary")).toContainText("Fjordline Analytics");
});

test("a corrected fact names the letters that rest on it", async ({ page }) => {
  await page.goto("/#/evidence");
  const slip = page.locator(".receipt").filter({ hasText: "PostgreSQL storage" });
  await expect(slip.getByRole("link", { name: "Norrland Grid" })).toBeVisible();
  await slip.getByRole("button", { name: /Edit/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(page.getByRole("dialog", { name: "Delete this fact?" })).toContainText("PostgreSQL storage");
  await page.getByRole("dialog", { name: "Delete this fact?" }).getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await page.locator(".affected").getByRole("link", { name: /Norrland Grid/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Senior Backend Engineer");
});

test("a failed export says so where the person is", async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 917 });
  await page.route("**/export**", (route) => route.abort());
  await page.goto("/#/jobs/3");
  await page.locator(".draft-foot").getByRole("button", { name: "Export" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Export/ }).click();
  await expect(page.getByRole("alert")).toBeInViewport();
  await page.getByRole("alert").getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("an experience without an end is not shown as going on", async ({ page }) => {
  await page.goto("/#/evidence");
  await page.getByRole("button", { name: "Add experience" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Education" }).click();
  await dialog.getByLabel("Role, project or degree").fill("Night school");
  await dialog.getByLabel("Start").fill("2020-09");
  await dialog.getByRole("button", { name: "Save" }).click();
  const head = page.locator(".item", { hasText: "Night school" }).locator(".item-head");
  await expect(head).toContainText("2020-09");
  await expect(head).not.toContainText("present");
});
