import json
from pathlib import Path
import tempfile
import unittest

from compare import compare
from inventory import LOCKS, ROOT, decision, inventory, lock_rows, unresolved_aliases

HERE = Path(__file__).resolve().parent
BEFORE = (HERE / 'before.html').read_text(encoding='utf8')
AFTER = (HERE / 'after.html').read_text(encoding='utf8')


class InventoryTests(unittest.TestCase):
    def test_repository_inputs(self):
        report = inventory(ROOT)
        self.assertTrue(LOCKS.issubset(report['locks']))
        self.assertIn('vuepress.config.ts', report['inputs'])
        self.assertIn('scripts/recipe-checks/worker/vite.config.js', report['inputs'])
        self.assertFalse(any(report['locks'].values()), report['locks'])
        self.assertEqual(report['review'], [])

    def test_advisory_bounds(self):
        for name, old, newer, result in [
                ('html-minifier', '5.6.3', '5.6.4', 'AT_OR_ABOVE_5.6.4'),
                ('html-minifier-next', '9.1.4', '9.1.5', 'REVIEW'),
                ('html-minifier-terser', '8.0.0', '8.0.1', 'REVIEW')]:
            with self.subTest(name=name):
                self.assertEqual(decision(name, old), 'AFFECTED_RANGE')
                self.assertEqual(decision(name, newer), result)
                for unknown in (None, 'latest', '5.6.4-rc.1', '5.6'):
                    self.assertEqual(decision(name, unknown), 'REVIEW')

    def test_nested_copies_and_npm_alias(self):
        lock = {'lockfileVersion': 2, 'packages': {
            '': {},
            'node_modules/builder': {'devDependencies': {'compact': 'npm:html-minifier-next@9.1.4'}},
            'node_modules/terser': {'version': '5.51.4'},
            'node_modules/html-minifier': {'version': '5.8.3'},
            'node_modules/builder/node_modules/html-minifier': {'version': '5.6.3', 'dev': True},
            'node_modules/builder/node_modules/compact': {'name': 'html-minifier-next', 'version': '9.1.4'},
            'node_modules/html-minifier-terser': {'version': '8.0.0', 'optional': True},
        }}
        rows = list(lock_rows(lock))
        self.assertEqual([(r['name'], r['result']) for r in rows], [
            ('html-minifier', 'AT_OR_ABOVE_5.6.4'), ('html-minifier', 'AFFECTED_RANGE'),
            ('html-minifier-next', 'AFFECTED_RANGE'), ('html-minifier-terser', 'AFFECTED_RANGE')])
        self.assertEqual(list(unresolved_aliases(lock, rows)), [])
        del lock['packages']['node_modules/builder/node_modules/compact']['name']
        self.assertEqual(list(unresolved_aliases(lock, list(lock_rows(lock))))[0]['result'], 'REVIEW')

    def test_unrelated_alias_cannot_confirm_resolution(self):
        packages = {'': {}, 'node_modules/one': {'dependencies': {'min': 'npm:html-minifier'}},
                    'node_modules/two/node_modules/min': {'name': 'html-minifier', 'version': '5.6.4'}}
        lock = {'lockfileVersion': 3, 'packages': packages}

        def review():
            return list(unresolved_aliases(lock, list(lock_rows(lock))))

        self.assertEqual(review()[0]['path'], 'node_modules/one')
        packages['node_modules/min'] = packages['node_modules/two/node_modules/min']
        self.assertEqual(review(), [])
        packages['node_modules/one/node_modules/min'] = {'version': '1.0.0'}
        self.assertEqual(review()[0]['result'], 'REVIEW')

    def test_missing_lock_or_unknown_schema(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            inventory(Path(folder))
        for lock in ({'lockfileVersion': 1, 'packages': {'': {}}}, {'lockfileVersion': 3, 'packages': {}}):
            with self.assertRaises(ValueError):
                list(lock_rows(lock))

    def test_nuxt_config_and_manifest_without_executing_them(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for path in LOCKS:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(json.dumps({'lockfileVersion': 3, 'packages': {'': {}}}))
            (root / 'nuxt.config.ts').write_text('// review render:html and minifyJSON')
            (root / 'package.json').write_text('{"devDependencies":{"compact":"npm:html-minifier@5.6.3"}}')
            self.assertEqual({r['term'] for r in inventory(root)['review']},
                             {'render:html', 'minifyJSON', 'html-minifier'})


class StaticArticleTests(unittest.TestCase):
    def reject(self, old, new):
        self.assertIn(old, AFTER)
        with self.assertRaises(ValueError):
            compare(BEFORE, AFTER.replace(old, new, 1))

    def test_equivalent_encoding_attribute_order_and_json(self):
        compare(BEFORE, AFTER)

    def test_raw_delimiter_even_when_decoded_values_match(self):
        for encoded in ('&#x7b;&#x7b;', r'\u007b\u007b'):
            chunks = AFTER.split(encoded)
            self.assertGreater(len(chunks), 2)
            for position in range(1, len(chunks)):
                changed = encoded.join(chunks[:position]) + '{{' + encoded.join(chunks[position:])
                with self.subTest(encoded=encoded, position=position), self.assertRaisesRegex(ValueError, 'unescaped'):
                    compare(BEFORE, changed)

    def test_escaped_text_and_attribute(self):
        self.reject('>Гид &#38; обзор<', '>Гид &amp;amp; обзор<')
        self.reject('data-note="&#x7b;&#x7b; Образец"', 'data-note="Образец"')
        self.reject('>&#x7b;&#x7b; Образец</p>', '>Образец</p>')

    def test_head(self):
        self.reject('guide/', 'other/')
        self.reject('rel=canonical', 'rel=alternate')
        self.reject('og:title', 'og:type')
        self.reject('og:url', 'og:image')
        self.reject('Гид &amp; обзор', 'Другая статья')
        self.reject('</head>', '<link href="https://shop.test/guide/" rel=canonical></head>')

    def test_json_ld_and_ssr_array(self):
        self.reject('"Article"', '"Product"')
        self.reject('"headline":', '"headline":"test","headline":')
        self.reject('application/ld+json', 'text/plain')
        self.reject('"id":2', '"id":true')
        self.reject('17]', '18]')
        self.reject('17]', 'NaN]')
        self.reject('17]', '17')
        self.reject('data-ssr="true"', 'data-ssr="false"')
        self.reject('__NUXT_DATA__', 'other')

    def test_document_mode(self):
        compare(BEFORE, AFTER.replace('<!doctype html>', '<!DOCTYPE HTML>'))
        self.reject('<!doctype html>', '')
        self.reject('<!doctype html>', '<!doctype other>')
        self.reject('<!doctype html>', '<!doctype html><!doctype html>')
        self.reject('<!doctype html><html lang="ru">', '<html lang="ru"><!doctype html>')

    def test_fragment_whitespace_is_part_of_hydration(self):
        for marker in ('<!--[-->', '<!--]-->'):
            with self.subTest(marker=marker):
                self.reject(marker, ' ' + marker)
                with self.assertRaises(ValueError):
                    compare(BEFORE.replace(marker, ' ' + marker), AFTER)
                compare(BEFORE.replace(marker, ' ' + marker), AFTER.replace(marker, ' ' + marker))

    def test_fragment_markers(self):
        self.reject('<!--[-->', '')
        self.reject('<!--]-->', '')
        self.reject('</p><!--]-->', '<!--]--></p>')
        self.reject('<!--[-->', '<!--[--><!--[-->')
        self.reject('id=__nuxt', 'id=other')

    def test_invalid_baseline(self):
        page = AFTER.replace('og:title', 'other')
        with self.assertRaises(ValueError):
            compare(page, page)
