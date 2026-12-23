"""Read local evidence only. No account login, SDK invocation or HTTP requests."""
import argparse
import json
from pathlib import Path
import sys

import botid
import latency
from evidence import load_cdn, load_json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('botid', 'latency'))
    parser.add_argument('capture', type=Path)
    parser.add_argument('--cdn-manifest', type=Path)
    args = parser.parse_args(argv)
    try:
        bundle = load_json(args.capture)
        if args.kind == 'botid':
            report = botid.analyze(bundle, load_cdn(args.cdn_manifest) if args.cdn_manifest else None)
        else:
            if args.cdn_manifest:
                raise ValueError('CDN manifest is supported for BotID evidence only')
            report = latency.analyze(bundle)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, TypeError, OSError, UnicodeError, OverflowError):
        print('Invalid local evidence; no report was produced.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
