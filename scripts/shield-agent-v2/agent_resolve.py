"""Resolve IMDb IDs on the PC. Pipe stdout straight to the playback host."""
import argparse
import json
import re
import sys

from search import ResolveError, Resolver


def validate_specs(specs):
    if not isinstance(specs, list) or not 1 <= len(specs) <= 100:
        raise ResolveError('input', 'Expected one to 100 items.')
    for row in specs:
        key = row.get('media_id') if isinstance(row, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r'tt[0-9]+(?::[0-9]+:[0-9]+)?', key):
            raise ResolveError('input', 'Expected a valid IMDb ID for each item.')
        title, duration = row.get('title'), row.get('duration_ms')
        if title is not None and (not isinstance(title, str) or not title.strip()):
            raise ResolveError('input', 'Expected a nonempty title.')
        if duration is not None and (type(duration) is not int or duration <= 0):
            raise ResolveError('input', 'Expected a positive integer duration in milliseconds.')


def build_manifest(resolver, specs, quality):
    validate_specs(specs)
    if quality != 'direct' and len(specs) != 1:
        raise ResolveError('input', 'Remux mode accepts one item.')
    resolved = resolver.resolve_playlist([r['media_id'] for r in specs], quality=quality)
    items = []
    for index, (spec, result) in enumerate(zip(specs, resolved, strict=True), 1):
        stream = result.stream
        if stream is None:
            code = result.error.code if result.error else 'unknown'
            raise ResolveError('resolve', f'Item {index} ({spec["media_id"]}): {code}.')
        items.append(dict(media_id=stream.media_id, url=stream.url,
                          title=spec.get('title'), duration_ms=spec.get('duration_ms')))
    manifest = {'items': items}
    if quality != 'direct':
        manifest.update(size_bytes=stream.size_bytes, bitrate_bps=stream.bitrate_bps)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('quality', choices=('direct', 'remux', '1080p-remux', '2160p-remux'))
    parser.add_argument('media_ids', nargs='*', help='Leave empty to read a JSON array of item specs on stdin.')
    args = parser.parse_args()
    try:
        specs = ([{'media_id': key} for key in args.media_ids] if args.media_ids else
                 json.loads(sys.stdin.buffer.read(65537)))
        print(json.dumps(build_manifest(Resolver(), specs, args.quality)))
    except ResolveError as error:
        print(json.dumps({'ok': False, 'code': error.code, 'message': str(error)}), file=sys.stderr)
        return 1
    except (ValueError, OSError, RecursionError):
        print('{"ok":false,"code":"input"}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
