"""Static discovery of the standby/emergency contract actually present in source.

Avoids hard-coding routes that are not agreed yet: tests ask the source
tree which standby/emergency routes and migrations exist, then check
them generically (default OFF, no writes). Run as a script to print a
draft binding:  python tests/standby_qa/discover.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERN = re.compile(r'(standby|emergency)', re.I)
BP_RE = re.compile(r"""(\w+)\s*=\s*Blueprint\([^)]*?url_prefix\s*=\s*['"]([^'"]*)['"]""")
ROUTE_RE = re.compile(r"""@(\w+)\.(get|post|put|patch|delete|route)\(\s*['"]([^'"]+)['"]([^)]*)\)""")


def routes(root: Path = ROOT) -> list[dict]:
    found = []
    for py in sorted((root / 'app').rglob('*.py')):
        if 'migrations' in py.parts:
            continue
        src = py.read_text(encoding='utf-8', errors='replace')
        prefixes = {m.group(1): m.group(2) for m in BP_RE.finditer(src)}
        for m in ROUTE_RE.finditer(src):
            bp, verb, path, rest = m.groups()
            full = (prefixes.get(bp, '') + path).replace('//', '/')
            if not PATTERN.search(full):
                continue
            if verb == 'route':
                meth = re.findall(r"['\"](GET|POST|PUT|PATCH|DELETE)['\"]", rest) or ['GET']
            else:
                meth = [verb.upper()]
            for x in meth:
                found.append({'method': x, 'path': full, 'file': str(py.relative_to(root)),
                              'line': src[:m.start()].count('\n') + 1})
    return found


def migrations(root: Path = ROOT) -> list[str]:
    vdir = root / 'app' / 'migrations' / 'versions'
    return sorted(p.name for p in vdir.glob('*.py') if PATTERN.search(p.name) or p.name.startswith('0064'))


def concrete(path: str) -> str:
    """Fill <converters> with harmless synthetic values for probing."""
    return re.sub(r'<(?:(\w+):)?(\w+)>', lambda m: '999999' if m.group(1) == 'int' else 'QA-PROBE-NONEXISTENT', path)


if __name__ == '__main__':
    json.dump({'routes': routes(), 'migrations': migrations()}, sys.stdout, indent=2)
    print()
