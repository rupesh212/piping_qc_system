import { expect, test } from "@playwright/test";

const USERNAME = process.env.E2E_USERNAME || "admin";
const PASSWORD = process.env.E2E_PASSWORD || "admin123";

test("login, navigate core QC views, and logout", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel(/username/i).fill(USERNAME);
  await page.getByLabel(/password/i).fill(PASSWORD);
  await page.getByRole("button", { name: /sign in|login/i }).click();

  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText(/Piping QA\/QC/i).first()).toBeVisible();

  await page.goto("/iso");
  await expect(page.getByRole("heading", { name: /ISO Upload/i })).toBeVisible();

  await page.goto("/linelist");
  await expect(page.getByRole("heading", { name: /Line List/i })).toBeVisible();

  await page.goto("/pms");
  await expect(page.getByRole("heading", { name: /^PMS Validation$/i })).toBeVisible();

  const logoutBtn = page.getByRole("button", { name: /^logout$/i });
  if (await logoutBtn.isVisible()) {
    await logoutBtn.click();
    await expect(page).toHaveURL(/\/login$/);
  }
});

test("mobile navigation drawer toggles cleanly", async ({ page, isMobile }) => {
  test.skip(!isMobile, "Mobile viewport check");
  await page.goto("/login");
  await page.getByLabel(/username/i).fill(USERNAME);
  await page.getByLabel(/password/i).fill(PASSWORD);
  await page.getByRole("button", { name: /sign in|login/i }).click();
  await expect(page).toHaveURL(/\/$/);

  const toggle = page.getByRole("button", { name: /Toggle navigation menu/i });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Escape");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
});
