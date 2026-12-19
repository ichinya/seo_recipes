// Run in a separate qualified SSR fixture app, never against a production website.
import { test, expect } from '@playwright/test';

const base = new URL(process.env.BASE_URL || 'http://127.0.0.1:3000');
if (!['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname)) {
  throw new Error('BASE_URL must point to a local fixture server');
}

async function openDeferred(page, route) {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error' || /hydrat|mismatch/i.test(message.text())) errors.push(message.text());
  });
  expect((await page.goto(new URL('/fixtures/' + route, base).href))?.status()).toBe(200);
  await expect(page.getByTestId('hydrated')).toHaveText('no');
  expect(await page.evaluate(() => typeof window.startFixtureHydration)).toBe('function');
  return errors;
}

test('typed input survives the explicit hydration barrier', async ({ page }) => {
  const errors = await openDeferred(page, 'input-before-hydration');
  const input = page.getByTestId('input');
  await input.fill('typed-before');
  await expect(page.getByTestId('hydrated')).toHaveText('no');
  await page.evaluate(() => window.startFixtureHydration());
  await expect(page.getByTestId('hydrated')).toHaveText('yes');
  await expect(input).toHaveValue('typed-before');
  await expect(input).toBeFocused();
  await expect(page.getByTestId('model')).toHaveText('typed-before');
  expect(errors).toEqual([]);
});

test('matching v-html retains DOM identity', async ({ page }) => {
  const errors = await openDeferred(page, 'unchanged-html');
  await page.evaluate(() => {
    window.fixtureOriginal = document.querySelector('[data-testid="stable-child"]');
    window.fixtureMutations = [];
    window.fixtureObserver = new MutationObserver(records => window.fixtureMutations.push(...records));
    window.fixtureObserver.observe(document.querySelector('[data-testid="html-container"]'), { childList: true, subtree: true });
  });
  await page.evaluate(() => window.startFixtureHydration());
  await expect(page.getByTestId('hydrated')).toHaveText('yes');
  expect(await page.evaluate(() => {
    window.fixtureMutations.push(...window.fixtureObserver.takeRecords());
    window.fixtureObserver.disconnect();
    return {
      same: window.fixtureOriginal === document.querySelector('[data-testid="stable-child"]'),
      changes: window.fixtureMutations.length,
    };
  })).toEqual({ same: true, changes: 0 });
  expect(errors).toEqual([]);
});
