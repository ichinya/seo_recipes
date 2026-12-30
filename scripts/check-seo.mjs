import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { load } from 'cheerio';

// Check the public URLs in the built sitemap, excluding generated blog archives.
const dist = process.argv[2] ?? 'docs/.vuepress/dist';
const sitemap = load(readFileSync(join(dist, 'sitemap.xml'), 'utf8'), { xml: true });
const locations = sitemap('urlset > url > loc').toArray();
const descriptions = new Map();
const titles = new Map();
const checkedImages = new Set();

function outputPath(url) {
  const path = decodeURIComponent(url.pathname);
  assert.ok(!path.includes('\\') && !path.split('/').includes('..'), `Unexpected asset or page path: ${path}`);
  return path;
}

function checkImage(src, page, $, field) {
  const image = new URL(src);
  assert.equal(image.protocol, 'https:', `${page.pathname}: ${field} must use HTTPS`);
  if (image.origin !== page.origin) {
    // The SEO plugin also exposes explicit covers as twitter:image:src.
    // Check extensionless illustrations offline without fetching external URLs.
    const cover = $('meta[name="twitter:image:src"]').attr('content');
    const embedded = $('img[src]').toArray().some(el => $(el).attr('src') === src);
    assert.ok(embedded || cover === src, `${page.pathname}: ${field} is not a cover or embedded image: ${src}`);
    return;
  }

  const path = outputPath(image);
  if (checkedImages.has(path)) return;
  const bytes = readFileSync(join(dist, path));
  const signature = bytes.subarray(0, 12).toString('hex');
  // PNG, JPEG, GIF, WebP. A missing page can otherwise be served as HTML.
  assert.match(signature, /^(89504e470d0a1a0a|ffd8ff|47494638|52494646.{8}57454250)/,
    `${page.pathname}: invalid ${field} file: ${path}`);
  checkedImages.add(path);
}

function uniqueText(values, text, path, field) {
  const key = text.replace(/\s+/gu, ' ').trim();
  assert.ok(key, `${path}: empty ${field}`);
  assert.ok(!values.has(key), `${path}: same ${field} as ${values.get(key)}`);
  values.set(key, path);
}

assert.ok(locations.length, 'Expected page URLs in sitemap.xml');
for (const loc of locations) {
  const url = new URL(sitemap(loc).text().trim());
  assert.equal(url.origin, 'https://seo-recipes.ru');
  const path = outputPath(url);
  const file = path.endsWith('/') ? path + 'index.html' : path;
  const $ = load(readFileSync(join(dist, file), 'utf8'));

  function value(selector, attribute) {
    const element = $('head').find(selector);
    assert.equal(element.length, 1, `${path}: expected one ${selector}`);
    const text = attribute ? element.attr(attribute) : element.text();
    assert.ok(text?.trim(), `${path}: missing value for ${selector}`);
    return text;
  }

  const canonical = value('link[rel="canonical"]', 'href');
  const ogUrl = value('meta[property="og:url"]', 'content');
  assert.equal(new URL(canonical).href, url.href, `${path}: canonical differs from sitemap`);
  assert.equal(new URL(ogUrl).href, url.href, `${path}: og:url differs from sitemap`);
  value('meta[property="og:title"]', 'content');
  checkImage(value('meta[property="og:image"]', 'content'), url, $, 'og:image');
  $('head script[type="application/ld+json"]').each((_, script) => {
    const schema = JSON.parse($(script).text());
    if (schema['@type'] !== 'Article' || !Array.isArray(schema.image)) return;
    for (const src of schema.image) checkImage(src, url, $, 'Article.image');
  });
  const description = value('meta[name="description"]', 'content');
  assert.equal(value('meta[property="og:description"]', 'content'), description, `${path}: og:description`);
  uniqueText(titles, value('title'), path, 'title');
  uniqueText(descriptions, description, path, 'description');
}

console.log(`Checked metadata for ${locations.length} sitemap URLs.`);
