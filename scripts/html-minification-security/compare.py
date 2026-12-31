"""Static check for the controlled article fixture. Never render templates or run scripts."""
from html.parser import HTMLParser
import json
from pathlib import Path
import sys

LABEL = '{{ Образец'  # inert opening marker, no expression or closing delimiter
URL = 'https://shop.test/guide/'
TITLE = 'Гид & обзор'


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate JSON key or HTML attribute')
    return dict(pairs)


def reject_constant(_):
    raise ValueError('invalid JSON constant')


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.events = []
        self.fields = {}

    def record(self, name, value):
        if name in self.fields:
            raise ValueError('duplicate ' + name)
        self.fields[name] = value

    def handle_decl(self, decl):
        if self.events or decl.lower().split() != ['doctype', 'html']:
            raise ValueError('expected initial HTML5 doctype')
        self.record('doctype', 'html')
        self.events.append(('doctype', 'html'))

    def handle_starttag(self, tag, attrs):
        values = unique(attrs)
        self.events.append(('start', tag, values))
        if any(value is None for value in values.values()):
            raise ValueError('missing attribute value')
        if tag == 'div':
            self.record('root', values.get('id'))
        if tag in ('meta', 'link', 'title') and self.stack != ['html', 'head']:
            raise ValueError('outside head: ' + tag)
        if tag == 'link' and 'canonical' in values.get('rel', '').lower().split():
            self.record('canonical', values.get('href'))
        if tag == 'meta' and values.get('property', '').startswith('og:'):
            self.record(values['property'], values.get('content'))
        if tag == 'script':
            self.script = values
            self.raw = []
        if tag == 'p':
            self.record('attribute', values.get('data-note'))
        if tag not in ('link', 'meta'):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError('unbalanced ' + tag)
        if tag == 'script':
            data = json.loads(''.join(self.raw), object_pairs_hook=unique, parse_constant=reject_constant)
            if self.script.get('type') == 'application/ld+json' and self.stack == ['html', 'head']:
                if (not isinstance(data, dict) or data.get('@type') != 'Article'
                        or data.get('@context') != 'https://schema.org' or data.get('headline') != TITLE):
                    raise ValueError('JSON-LD article')
                self.record('json-ld', data.get('description'))
            elif (self.script.get('type') == 'application/json' and self.stack == ['html', 'body']
                  and self.script.get('id') == '__NUXT_DATA__' and self.script.get('data-ssr') == 'true'
                  and self.script.get('data-nuxt-data') == 'nuxt-app'):
                if not isinstance(data, list) or len(data) != 3 or data[1] != LABEL:
                    raise ValueError('expected SSR array')
                self.record('payload', True)
            else:
                raise ValueError('unexpected script')
            # Keep array order and JSON types, allow object key order and formatting changes.
            self.events.append(('json', json.dumps(data, sort_keys=True, allow_nan=False)))
        self.events.append(('end', tag))

    def handle_data(self, data):
        tag = self.stack[-1] if self.stack else None
        if tag == 'script':
            self.raw.append(data)
        elif data.strip() or 'div' in self.stack:
            # Whitespace inside the hydration root is part of the node sequence.
            if tag in ('title', 'p'):
                self.record(tag, data)
            self.events.append(('text', data))

    def handle_comment(self, data):
        if data in ('[', ']'):
            self.record(data, self.stack.copy())
            self.events.append(('marker', data))


def snapshot(source):
    # HTMLParser decodes character references in attributes. Check the source first.
    if '{{' in source:
        raise ValueError('unescaped opening delimiter')
    parser = Article()
    parser.feed(source)
    parser.close()
    expected = {'doctype': 'html', 'title': TITLE, 'canonical': URL, 'og:title': TITLE, 'og:url': URL,
                'og:type': 'article', 'og:description': LABEL, 'attribute': LABEL, 'p': LABEL,
                'json-ld': LABEL, 'root': '__nuxt', 'payload': True,
                '[': ['html', 'body', 'div'], ']': ['html', 'body', 'div']}
    if parser.stack or parser.fields != expected:
        raise ValueError('incomplete or changed article, metadata or SSR fields')
    return parser.events


def compare(before, after):
    if snapshot(before) != snapshot(after):
        raise ValueError('changed element, attribute, JSON, text or marker position')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(2)
    try:
        compare(*(Path(p).read_text(encoding='utf8') for p in sys.argv[1:]))
    except OSError as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    except ValueError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
