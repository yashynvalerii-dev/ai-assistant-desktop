"""Strict offline input limits. No extraction, actions or provider imports."""
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

MAX_FILE = 2_000_000
MAX_TOTAL = 8_000_000
MAX_NODES = 512
MAX_DEPTH = 12
MAX_SAMPLES = 16
PATTERNS = ('Invoke', 'Text', 'Value', 'Selection', 'SelectionItem',
            'ExpandCollapse', 'Toggle', 'Scroll', 'Window', 'RangeValue')
LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z')
IDENTIFIER = re.compile(r'[A-Za-z0-9_.:#-]{0,100}\Z')
SENSITIVE = re.compile(r'password|passwd|secret|token|authorization|api[_-]?key', re.I)


def fail(code):
    raise ValueError(code)


def pairs(values):
    result = {}
    for key, value in values:
        if key in result:
            fail('DUPLICATE_KEY')
        result[key] = value
    return result


def loads(raw):
    if len(raw) > MAX_TOTAL:
        fail('JSON_BYTE_LIMIT')
    try:
        return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs,
                          parse_constant=lambda _: fail('NONFINITE_JSON'))
    except (UnicodeError, RecursionError, json.JSONDecodeError):
        fail('INVALID_JSON')


def read_json(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_TOTAL + 1)
    return loads(raw)


def dump(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                       separators=(',', ':')) + '\n').encode('utf-8')


def label(value):
    if type(value) is not str or not LABEL.fullmatch(value):
        fail('INVALID_LABEL')
    return value


def snapshot(value):
    """Accept only structural projection; names/values never reach Builder."""
    if type(value) is not dict or set(value) != {'windows'} or type(value['windows']) is not list or len(value['windows']) != 1:
        fail('ONE_WINDOW_REQUIRED')
    window = value['windows'][0]
    if type(window) is not dict or set(window) != {'elements'} or type(window['elements']) is not list or len(window['elements']) != 1:
        fail('ONE_ROOT_REQUIRED')
    stack = [(window['elements'][0], 0)]
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_NODES or depth > MAX_DEPTH:
            fail('TREE_LIMIT')
        required = {'type', 'automationId', 'className', 'isEnabled', 'isOffscreen', 'children'}
        if type(node) is not dict or not required <= set(node) or set(node) - required - {'childrenHidden', 'patterns'}:
            fail('INVALID_NODE_FIELDS')
        for key in ('type', 'automationId', 'className'):
            if type(node[key]) is not str or len(node[key]) > 200:
                fail('INVALID_NODE_STRING')
        if not LABEL.fullmatch(node['type']):
            fail('INVALID_CONTROL_TYPE')
        for key in ('isEnabled', 'isOffscreen'):
            if type(node[key]) is not bool:
                fail('INVALID_NODE_STATE')
        if 'childrenHidden' in node and type(node['childrenHidden']) is not bool:
            fail('INVALID_COVERAGE')
        if type(node['children']) is not list or len(node['children']) > MAX_NODES:
            fail('INVALID_CHILDREN')
        patterns = node.get('patterns', {})
        if type(patterns) is not dict or set(patterns) - set(PATTERNS) or any(v is not None and type(v) is not bool for v in patterns.values()):
            fail('INVALID_PATTERN_EVIDENCE')
        stack.extend((child, depth + 1) for child in node['children'])
    return count


def load_sources(path):
    """Hardened replacement for upstream load, preserving its file convention."""
    path = Path(path)
    result, total = {}, 0

    def add(name, raw):
        nonlocal total
        total += len(raw)
        if len(raw) > MAX_FILE or total > MAX_TOTAL or len(result) >= MAX_SAMPLES:
            fail('SNAPSHOT_BYTE_OR_COUNT_LIMIT')
        key = label(PurePosixPath(name).name[:-10])
        if key in result:
            fail('DUPLICATE_CONTEXT')
        data = loads(raw)
        snapshot(data)
        result[key] = data

    if path.is_dir() and not path.is_symlink():
        files = sorted(path.glob('*-full.json'))
        if len(files) > MAX_SAMPLES:
            fail('SNAPSHOT_COUNT_LIMIT')
        for item in files:
            if item.is_symlink() or item.stat().st_size > MAX_FILE:
                fail('UNSAFE_SNAPSHOT_FILE')
            with item.open('rb') as stream:
                add(item.name, stream.read(MAX_FILE + 1))
    elif path.is_file() and not path.is_symlink():
        if path.stat().st_size > MAX_TOTAL:
            fail('ZIP_BYTE_LIMIT')
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > 64:
                fail('ZIP_MEMBER_LIMIT')
            for item in members:
                name = PurePosixPath(item.filename)
                if name.is_absolute() or '..' in name.parts or '\\' in item.filename or ':' in item.filename:
                    fail('UNSAFE_ZIP_NAME')
                if not item.filename.endswith('-full.json'):
                    continue
                if (item.flag_bits & 1 or item.file_size > MAX_FILE
                        or item.file_size > 100 * max(1, item.compress_size)
                        or total + item.file_size > MAX_TOTAL):
                    fail('ZIP_RESOURCE_LIMIT')
                with archive.open(item) as stream:
                    add(item.filename, stream.read(MAX_FILE + 1))
    else:
        fail('SOURCE_DIRECTORY_OR_ZIP_REQUIRED')
    if not result:
        fail('NO_SNAPSHOTS')
    return result
