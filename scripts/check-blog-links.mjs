import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join, sep } from 'node:path';
import { load } from 'cheerio';

// Run after docs:build. A custom build directory can be passed as the first argument.
const dist = process.argv[2] ?? 'docs/.vuepress/dist';
const files = readdirSync(dist, { recursive: true }).filter(file => file.endsWith('.html'));
const routes = new Set(files.map(file => ('/' + file.split(sep).join('/')).replace(/\/index\.html$/, '/')));
const failures = [];
const counts = { tag: 0, category: 0 };

// A label with a missing blog-map entry is rendered as a span instead of a link.
for (const file of files) {
  const html = readFileSync(join(dist, file), 'utf8');
  if (!html.includes('page-tag-item') && !html.includes('page-category-item')) continue;
  const $ = load(html);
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
