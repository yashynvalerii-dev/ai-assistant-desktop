"""Pure bounded structural view anchors; no GUI, content, labels or actions.

Descriptions are reviewed policy, never learned from a live tree. Empty IDs are
exact empty properties, not wildcards. Ambiguous candidates are unsupported.
"""
from .data import IDENTIFIER, PATTERNS, SENSITIVE, dump, fail

VERSION = 'structural-1'
TARGET_TYPES = frozenset(('Tab', 'TabItem', 'Group', 'ToolBar', 'Button',
                          'SplitButton', 'CheckBox', 'RadioButton', 'MenuItem'))
ANCESTOR_TYPES = TARGET_TYPES | {'Window', 'Pane'}
MAX_CHILDREN = 32


def is_structural(value):
    return type(value) is dict and value.get('locatorVersion') == VERSION


def validate_features(value, types):
    if (type(value) is not dict or set(value) != {'type', 'automationId', 'className', 'patterns'}
            or type(value['type']) is not str or value['type'] not in types):
        fail('INVALID_STRUCTURAL_FEATURES')
    for key in ('automationId', 'className'):
        text = value[key]
        if (type(text) is not str or not IDENTIFIER.fullmatch(text) or SENSITIVE.search(text)
                or text.startswith('Afx:')):
            fail('PRIVATE_STRUCTURAL_FEATURES')
    patterns = value['patterns']
    if (type(patterns) is not dict or set(patterns) - set(PATTERNS)
            or any(type(v) is not bool for v in patterns.values())):
        fail('INVALID_STRUCTURAL_PATTERNS')


def validate_locator(value):
    if (not is_structural(value) or set(value) != {'locatorVersion', 'ancestorChain', 'target', 'children'}
            or len(dump(value)) > 8192):
        fail('INVALID_STRUCTURAL_LOCATOR')
    chain = value['ancestorChain']
    if type(chain) is not list or not 1 <= len(chain) <= 12:
        fail('STRUCTURAL_CHAIN_LIMIT')
    for index, item in enumerate(chain):
        validate_features(item, {'Window'} if index == 0 else ANCESTOR_TYPES - {'Window'})
    validate_features(value['target'], TARGET_TYPES)
    children = value['children']
    if type(children) is not list or len(children) > MAX_CHILDREN:
        fail('STRUCTURAL_CHILD_LIMIT')
    seen, total = set(), 0
    for item in children:
        if type(item) is not dict or set(item) != {'features', 'count'}:
            fail('INVALID_STRUCTURAL_CHILDREN')
        validate_features(item['features'], TARGET_TYPES | {'Pane'})
        if type(item['count']) is not int or not 1 <= item['count'] <= MAX_CHILDREN:
            fail('STRUCTURAL_CHILD_LIMIT')
        key = dump(item['features'])
        if key in seen:
            fail('DUPLICATE_STRUCTURAL_CHILD')
        seen.add(key)
        total += item['count']
    if total > MAX_CHILDREN:
        fail('STRUCTURAL_CHILD_LIMIT')
    return value


def matches(features, node):
    return (all(node.get(k) == features[k] for k in ('type', 'automationId', 'className'))
            and all(type(node.get('patterns', {}).get(k)) is bool and node['patterns'][k] == v
                    for k, v in features['patterns'].items()))


def locate(snapshot, coverage, locator, check=lambda: None):
    """Return the one current anchor. Caller supplies binding/deadline guards.

    Tree shape/size must already be validated by Scanner collect/validate_visit.
    Completeness is checked across the entire bounded snapshot, including branches
    outside the prospective anchor. No first-match or position-based fallback.
    """
    validate_locator(locator)
    if (type(coverage) is not dict or set(coverage) != {'truncated', 'excludedPasswordBranches'}
            or coverage['truncated'] is not False
            or type(coverage['excludedPasswordBranches']) is not int
            or coverage['excludedPasswordBranches'] != 0):
        fail('VIEW_CONTEXT_INCOMPLETE')
    root = snapshot['windows'][0]['elements'][0]
    pending, count = [(root, 0)], 0
    while pending:
        check()
        node, depth = pending.pop()
        count += 1
        if count > 512 or depth > 12:
            fail('TREE_LIMIT')
        if node.get('childrenHidden'):
            fail('VIEW_CONTEXT_INCOMPLETE')
        pending.extend((child, depth + 1) for child in node['children'])
    current = root
    # Every direct ancestor segment must be independently unique and available.
    for index, features in enumerate(locator['ancestorChain']):
        check()
        candidates = [root] if index == 0 else current['children']
        hits = [n for n in candidates if matches(features, n)]
        if len(hits) != 1:
            fail('STRUCTURAL_ANCESTOR_NOT_UNIQUE_OR_MISSING')
        current = hits[0]
        if current['isOffscreen'] or not current['isEnabled']:
            fail('VIEW_ROOT_NOT_VISIBLE')
    hits = []
    for node in current['children']:
        check()
        if not matches(locator['target'], node):
            continue
        actual = [0] * len(locator['children'])
        valid = True
        for child in node['children']:
            check()
            groups = [i for i, group in enumerate(locator['children']) if matches(group['features'], child)]
            if len(groups) != 1:
                valid = False
                break
            actual[groups[0]] += 1
        if valid and actual == [group['count'] for group in locator['children']]:
            hits.append(node)
    if len(hits) != 1:
        fail('STRUCTURAL_TARGET_NOT_UNIQUE_OR_MISSING')
    result = hits[0]
    if result['isOffscreen'] or not result['isEnabled']:
        fail('VIEW_ROOT_NOT_VISIBLE')
    check()
    return result
