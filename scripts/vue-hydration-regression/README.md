# Vue 3.5.48 / 3.6 RC19–RC21 regression fixtures

Run offline result-contract tests from the repository root:

```bash
node --test scripts/vue-hydration-regression/contracts.test.mjs
```

The JSON observations are synthetic. PASS means a synthetic observation meets
the comparator contract; it does not mean Vue, a browser, or an SSR adapter ran.
The live qualification field remains NOTRUN. No site dependencies are changed.

## RC19 local Chromium run

For each of 3.5.48, 3.6.0-rc.18 and 3.6.0-rc.19, create a separate empty npm project. Install exact matching versions of vue, @vue/compiler-sfc and @vue/server-renderer and playwright-core 1.61.1 with --save-exact. Keep package-lock.json and use npm ci for repeats. Copy rc19.browser.mjs beside package.json. Set CHROMIUM to a local Chrome executable and run node rc19.browser.mjs. Archive JSON and compare the input, identity, lifecycle, cleanup and seo fields. Exit zero means the measurement finished, not that every observation passed. Only the input and markup component use Vapor on RC builds. Stable uses VDOM. All HTTP responses are local fixtures.

## Isolated SSR adapter contract

For every profile in `fixtures.json`, create an isolated fixture app with exact
matching `vue`, `@vue/compiler-sfc`, and `@vue/server-renderer` versions. Pin the
compatible build adapter and Playwright version, create and retain each lockfile,
and record compiler settings. This repository does not include that host app or
an installed lockfile for the matrix; browser execution is NOTRUN until it exists.

Use the provided SFCs for routes `/fixtures/input-before-hydration` and
`/fixtures/unchanged-html`. Return SSR HTML with the SEO fields from the JSON
baseline and a `[data-testid="hydrated"]` marker outside main, initially `no`.
Expose `window.startFixtureHydration()` before tests interact with the page.
That function must perform the actual hydration of the tested component once,
then set the marker to `yes` after its own mounted/settled point. Do not mount
early, clone the input, copy the DOM value manually, or suppress mismatch.
Those workarounds would invalidate the regression experiment.

The SFCs are ordinary VDOM input to the selected compiler. Vapor/interop requires
a separately qualified adapter for the RC version. Unsupported stable Vapor is
N/A; missing RC adapter or a route is NOTRUN, not a successful result.

Copy `browser.spec.mjs` into the isolated app's Playwright test directory and run
it against localhost. The existing recipe supplies general SSR/head/DOM checks;
run those too. Capture original HTTP HTML, trace, console, DOM observation and
the resolved dependency versions. The checked-in browser spec adds the explicit
hydration barrier and node-identity observation; it is not the whole browser matrix.

Implement the remaining seven scenario routes from `fixtures.json` in the same
host app. For KeepAlive observe A→B→A plus pruning; for Suspense observe both
successful resolve and cleanup of a discarded timeout branch. Do not replace
those two runs with one ready marker. Keep browser/build/profile/mode results
separate. Chromium, Firefox, WebKit and Safari are distinct qualification targets;
WebKit success alone is not proof of a Safari JIT fix.

Sources and release-specific reasoning are in
`docs/cookbook/vue/vue-3-6-ssr-hydration-testing.md`. Issue #266 is the existing
tracking task. No new issue or duplicate recipe is needed.

## RC21 isolated browser regression

From the repository root, with Node 24, npm and a local Chromium executable:

```bash
lab=$(mktemp -d)
cp scripts/vue-hydration-regression/rc21.browser.mjs "$lab/"
(
  cd "$lab" || exit 1
  npm init -y
  npm install --ignore-scripts --save-exact vue@3.6.0-rc.21 @vue/compiler-sfc@3.6.0-rc.21 @vue/server-renderer@3.6.0-rc.21 playwright-core@1.58.2
  CHROMIUM=/usr/bin/chromium node --test rc21.browser.mjs
)
```

Set CHROMIUM to the actual binary. Keep the temporary lockfile for repeat runs with npm ci.
The SSR input uses explicit VDOM vnodes. The client compiles inline Vapor SFCs and
hydrates that HTML with both browser runtime builds. All page requests are intercepted.
These four test cases cover two specific scenarios. The full application matrix
in fixtures.json remains synthetic. Nuxt checks run separately with
`node --test scripts/vue-hydration-regression/nuxt5.test.mjs`.
