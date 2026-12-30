import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const checker = fileURLToPath(new URL('./check-blog-links.mjs', import.meta.url));

function check(t, html) {
  const dist = mkdtempSync(join(tmpdir(), 'seo-links-'));
  t.after(() => rmSync(dist, { recursive: true, force: true }));
  function write(path, content) {
    mkdirSync(dirname(join(dist, path)), { recursive: true });
    writeFileSync(join(dist, path), content);
  }

  // Keep the existing blog regression checks active even on this tiny build.
  const articles = ['chatgpt_bot', 'block_chatgpt_claude_gemini'];
  for (const slug of articles) {
    write(`hosting/scripts/${slug}.html`, '<a class="page-tag-item" href="/tag/chatgpt/">ChatGPT</a>');
  }
  write('tag/chatgpt/index.html', articles.map(slug =>
    `<article><a href="/hosting/scripts/${slug}.html">Post</a></article>`).join(''));
  write('index.html', '<a class="page-category-item" href="/category/blog/">Blog</a>');
  write('category/blog/index.html', '');
  write('docs/пример.html', '');
  write('files/sample.pdf', 'sample');
  write('docs/index.html', html);
  return spawnSync(process.execPath, [checker, dist], { encoding: 'utf8' });
}

test('resolves internal links from a page without blog labels', t => {
  const run = check(t, `
    <a href="/">Home</a><a href="../category/blog/?a=1#title">Category</a>
    <a href="./${encodeURIComponent('пример')}.html#title">Article</a>
    <a href="/docs/index.html">Index</a><a href="/files/sample.pdf">File</a>
    <a href="//example.org/absent/">External</a><a href="mailto:test@example.org">Mail</a>
    <a href="https://example.org/absent.html">Web</a><a href="#local">Anchor</a>`);
  assert.equal(run.status, 0, run.stderr);
});

test('reports broken page routes and downloads with the referring file', t => {
  const paths = ['/missing/', './gone.html?q=1#part', '../old-route',
    'https://seo-recipes.ru/lost/', '/files/missing.pdf', '/files/', '/bad%ZZ.html'];
  const run = check(t, paths.map(path => `<a href="${path}">link</a>`).join(''));
  assert.equal(run.status, 1);
  for (const path of paths) {
    const message = path === '/bad%ZZ.html' ? 'invalid link ' : '';
    assert.ok(run.stderr.includes(`docs/index.html: ${message}"${path}"`), run.stderr);
  }
});
