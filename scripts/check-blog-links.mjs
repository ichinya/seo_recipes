import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { load } from 'cheerio';

// Run after docs:build. A custom build directory can be passed as the first argument.
const dist = process.argv[2] ?? 'docs/.vuepress/dist';
const site = new URL('https://seo-recipes.ru/');
const output = new Set(readdirSync(dist, { recursive: true, withFileTypes: true })
  .filter(entry => entry.isFile())
  .map(entry => relative(dist, join(entry.parentPath, entry.name)).split(sep).join('/')));
const files = [...output].filter(file => file.endsWith('.html'));
const routes = new Set(files.map(file => ('/' + file).replace(/\/index\.html$/, '/')));
const failures = [];
const counts = { tag: 0, category: 0 };
let internal = 0;

function checkDestination(file, base, href) {
  // VuePress handles Markdown anchors. Here we check the actual page or download.
  if (!href || href.startsWith('#')) return;
  let path;
  try {
    const url = new URL(href, base);
    if (!['http:', 'https:'].includes(url.protocol) || url.host !== site.host) return;
    path = decodeURIComponent(url.pathname.slice(1));
  } catch {
    failures.push(`${file}: invalid link "${href}"`);
    return;
  }
  internal++;
  if (!path || path.endsWith('/')) path += 'index.html';
  if (!output.has(path)) failures.push(`${file}: "${href}" -> missing ${path}`);
}

for (const file of files) {
  const $ = load(readFileSync(join(dist, file), 'utf8'));
  const base = new URL(file.split('/').map(encodeURIComponent).join('/'), site);
  $('a[href]').each((_, element) => checkDestination(file, base, $(element).attr('href')));

  // A label with a missing blog-map entry is rendered as a span instead of a link.
  for (const kind of Object.keys(counts)) {
    $(`.page-${kind}-item`).each((_, element) => {
      const label = $(element);
      const href = decodeURIComponent(label.attr('href') ?? '');
      counts[kind]++;
      const prefix = `/${kind}/`;
      if (!label.is('a') || !href.startsWith(prefix) || href === prefix || !routes.has(href)) {
        failures.push(`${file}: ${kind} "${label.text()}" -> ${href || 'missing link'}`);
      }
    });
  }
}

assert.ok(counts.tag && counts.category, 'Expected both tag and category labels in the build');
assert.equal(failures.length, 0, failures.slice(0, 20).join('\n'));

// Both spellings formerly shared a URL but only one article linked back to it.
const archive = load(readFileSync(join(dist, 'tag/chatgpt/index.html'), 'utf8'));
for (const article of ['chatgpt_bot', 'block_chatgpt_claude_gemini']) {
  const path = `hosting/scripts/${article}.html`;
  const page = load(readFileSync(join(dist, path), 'utf8'));
  assert.ok(page('a.page-tag-item[href="/tag/chatgpt/"]').length, `Missing ChatGPT link in ${path}`);
  assert.ok(archive(`article a[href="/${path}"]`).length, `Missing ${path} in ChatGPT archive`);
}

console.log(`Checked ${counts.tag} tag and ${counts.category} category links across ${files.length} HTML files.`);
console.log(`Checked ${internal} internal links against the build output.`);
