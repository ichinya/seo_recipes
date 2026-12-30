import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const checker = fileURLToPath(new URL('./check-seo.mjs', import.meta.url));
const fallback = 'https://seo-recipes.ru/seo-recipes.png';
const external = 'https://example.org/illustrations/orig';

function check(t, { image = fallback, body = '', head = '', invalidFile = false } = {}) {
  const dist = mkdtempSync(join(tmpdir(), 'seo-meta-'));
  t.after(() => rmSync(dist, { recursive: true, force: true }));
  const file = join(dist, 'seo-recipes.png');
  if (invalidFile) writeFileSync(file, '<html>Not an image</html>');
  else copyFileSync(new URL('../public/seo-recipes.png', import.meta.url), file);
  writeFileSync(join(dist, 'sitemap.xml'), '<urlset><url><loc>https://seo-recipes.ru/</loc></url></urlset>');
  writeFileSync(join(dist, 'index.html'), `<head>
    <title>Home</title><link rel="canonical" href="https://seo-recipes.ru/">
    <meta property="og:url" content="https://seo-recipes.ru/">
    <meta property="og:title" content="Home">
    <meta name="description" content="Recipes">
    <meta property="og:description" content="Recipes">
    ${image ? `<meta property="og:image" content="${image}">` : ''}
    ${head}
  </head><body>${body}</body>`);
  return spawnSync(process.execPath, [checker, dist], { encoding: 'utf8' });
}

test('accepts a local card and an embedded image with an extensionless URL', t => {
  for (const options of [{}, { image: external, body: `<img src="${external}">` }]) {
    const result = check(t, options);
    assert.equal(result.status, 0, result.stderr);
  }
});

test('rejects missing, insecure and non-image cards', t => {
  for (const options of [{ image: '' }, { image: 'http://example.org/photo.jpg' }, { invalidFile: true }]) {
    const result = check(t, options);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /og:image/);
  }
});

test('an ordinary link cannot serve as the Open Graph or JSON-LD image', t => {
  const body = `<a href="${external}">Documentation</a>`;
  const head = `<script type="application/ld+json">{"@type":"Article","image":["${external}"]}</script>`;
  assert.match(check(t, { image: external, body }).stderr, /og:image is not a cover/);
  assert.match(check(t, { body, head }).stderr, /Article\.image is not a cover/);
});
