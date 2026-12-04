"""Pure bounded traversal over an injected provider. No actions, text or screenshots."""
import time

from .data import MAX_DEPTH, MAX_NODES, PATTERNS, fail


def collect(root, provider, guard, seconds=2.0, clock=time.monotonic, annotate=None):
    deadline = clock() + seconds
    count, excluded, truncated = 0, 0, False

    def check():
        if clock() >= deadline:
            fail('SCAN_DEADLINE')
        guard()

    def visit(control, depth, ancestors=()):
        nonlocal count, excluded, truncated
        check()
        if count >= MAX_NODES:
            truncated = True
            return None
        count += 1
        provider.check_owner(control)
        password = provider.password(control)
        if type(password) is not bool:
            fail('PASSWORD_STATUS_UNKNOWN')
        if password:
            excluded += 1
            return None
        node = provider.structure(control)
        if type(node) is not dict:
            fail('PROVIDER_STRUCTURE_INVALID')
        # A provider cannot inject accidental Name/Value or hidden action data.
        if set(node) != {'type', 'automationId', 'className', 'isEnabled', 'isOffscreen'}:
            fail('PROVIDER_STRUCTURE_FIELDS')
        if (any(type(node[k]) is not str or len(node[k]) > 200 for k in ('type', 'automationId', 'className'))
                or any(type(node[k]) is not bool for k in ('isEnabled', 'isOffscreen'))):
            fail('PROVIDER_STRUCTURE_TYPES')
        node['patterns'] = {}
        for name in PATTERNS:
            check()
            try:
                value = provider.available(control, name)
            except Exception:
                value = None
            node['patterns'][name] = value if type(value) is bool else None
        node['children'] = []
        if annotate is not None:
            check()
            node['label'] = annotate(control, node, ancestors)
            check()
        check()
        child = provider.first(control)
        if child is not None and depth >= MAX_DEPTH:
            node['childrenHidden'] = True
            truncated = True
            return node
        while child is not None:
            check()
            if count >= MAX_NODES:
                node['childrenHidden'] = True
                truncated = True
                break
            item = visit(child, depth + 1, ancestors + (node,))
            if item is not None:
                node['children'].append(item)
            else:
                node['childrenHidden'] = True
            child = provider.next(child)
        return node

    result = visit(root, 0)
    check()
    if result is None:
        fail('PASSWORD_ROOT_EXCLUDED')
    return {'windows': [{'elements': [result]}]}, {'truncated': truncated, 'excludedPasswordBranches': excluded}
