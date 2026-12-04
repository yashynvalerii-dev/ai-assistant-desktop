"""Default-deny static UI labels and versioned context policy. Pure, no native imports."""
import copy
import hashlib
import re
import unicodedata

from .data import dump, fail, label, snapshot

SEMANTIC_VERSION = '0.2.0'
MAX_CONTEXTS = 16
MAX_VISITS = 32
NAME_TYPES = {'MenuItem', 'MenuBar', 'Button', 'CheckBox', 'RadioButton', 'Text'}
STATUSES = {'not_requested', 'approved', 'unapproved', 'private_excluded', 'unavailable'}
KEY = re.compile(r'(?:(?:Ctrl|Control|Alt|Shift|Win)\+)*(?:[^\W_]|[+\-.,=/]|F(?:[1-9]|1[0-9]|2[0-4])|Enter|Delete|Insert|Backspace|Tab|Space|Home|End|PageUp|PageDown|Left|Right|Up|Down)\Z', re.UNICODE)


def static_string(value):
    if type(value) is not str or not 1 <= len(value) <= 160:
        return False
    if any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs') and c != '\t' for c in value):
        return False
    parts = value.split('\t')
    if len(parts) > 2 or not parts[0].strip():
        return False
    caption = parts[0]
    if len(parts) == 2 and (len(parts[1]) > 40 or not KEY.fullmatch(parts[1])):
        return False
    if any(x in caption for x in ('\\', '/', '://', '@')):
        return False
    if ':' in caption and (not caption.endswith(':') or caption.count(':') != 1 or re.fullmatch(r'[A-Za-z]:', caption)):
        return False
    return True


def normalize_name(raw, underscores=False):
    if not static_string(raw):
        fail('UNSAFE_LABEL')
    text, *tail = raw.split('\t')
    shortcut = tail[0] if tail else None
    if shortcut is not None and not KEY.fullmatch(shortcut):
        fail('UNSAFE_SHORTCUT')
    result, accelerators, index = [], [], 0
    while index < len(text):
        char = text[index]
        if char == '&' or underscores and char == '_':
            if index + 1 < len(text) and text[index + 1] == char:
                result.append(char)
                index += 2
                continue
            if index + 1 < len(text):
                accelerators.append(text[index + 1])
                index += 1
                continue
        result.append(char)
        index += 1
    author = unicodedata.normalize('NFC', ''.join(result))
    if not author.strip():
        fail('EMPTY_LABEL')
    return author, ''.join(accelerators) or None, shortcut


def validate_policy(policy):
    if len(dump(policy)) > 64_000:
        fail('POLICY_BYTE_LIMIT')
    if type(policy) is not dict or set(policy) != {'schemaVersion', 'contexts'} or policy['schemaVersion'] != 'label-policy-1':
        fail('INVALID_LABEL_POLICY')
    contexts = policy['contexts']
    if type(contexts) is not dict or not 1 <= len(contexts) <= MAX_CONTEXTS:
        fail('CONTEXT_LIMIT')
    fields = {'kind', 'parent', 'trigger', 'returnTo', 'relationConfirmed', 'staticContextConfirmed', 'rootClass', 'nameRules'}
    for key, context in contexts.items():
        label(key)
        if type(context) is not dict or set(context) != fields:
            fail('INVALID_CONTEXT')
        if context['kind'] not in ('main', 'menu', 'dialog') or type(context['rootClass']) is not str or not 1 <= len(context['rootClass']) <= 100:
            fail('INVALID_CONTEXT_KIND')
        if context['relationConfirmed'] is not True or type(context['staticContextConfirmed']) is not bool:
            fail('HUMAN_CONTEXT_CONFIRMATION_REQUIRED')
        for field in ('parent', 'trigger', 'returnTo'):
            if context[field] is not None:
                label(context[field])
        if context['kind'] == 'main':
            if any(context[f] is not None for f in ('parent', 'trigger', 'returnTo')):
                fail('MAIN_RELATION_INVALID')
        elif context['parent'] not in contexts or context['returnTo'] not in contexts or context['trigger'] is None:
            fail('CONTEXT_RELATION_MISSING')
        rules = context['nameRules']
        if type(rules) is not list or len(rules) > 64:
            fail('RULE_LIMIT')
        for rule in rules:
            if type(rule) is not dict or set(rule) != {'selector', 'allowedNames', 'meaningConfirmed', 'underscoreAccelerators', 'readShortcut', 'staticLabelConfirmed', 'noDynamicCommandsConfirmed'}:
                fail('INVALID_NAME_RULE')
            sel = rule['selector']
            if type(sel) is not dict or set(sel) != {'type', 'automationId', 'className', 'parentType', 'parentAutomationId', 'directChildrenOnly'}:
                fail('INVALID_NAME_SELECTOR')
            if sel['type'] not in NAME_TYPES or type(sel['directChildrenOnly']) is not bool:
                fail('UNSAFE_NAME_TYPE')
            for f in ('automationId', 'className', 'parentType', 'parentAutomationId'):
                if sel[f] is not None and (type(sel[f]) is not str or len(sel[f]) > 200):
                    fail('INVALID_NAME_SELECTOR')
            for f in ('meaningConfirmed', 'underscoreAccelerators', 'readShortcut', 'staticLabelConfirmed', 'noDynamicCommandsConfirmed'):
                if type(rule[f]) is not bool:
                    fail('INVALID_NAME_CONFIRMATION')
            if not context['staticContextConfirmed']:
                fail('STATIC_CONTEXT_REQUIRED_FOR_NAMES')
            if sel['type'] == 'Text' and (not rule['staticLabelConfirmed'] or not sel['automationId']):
                fail('STATIC_LABEL_PROOF_REQUIRED')
            if not sel['automationId'] and not (sel['type'] == 'MenuItem' and sel['parentType'] == 'MenuBar' and sel['parentAutomationId']):
                if not (rule['noDynamicCommandsConfirmed'] and sel['directChildrenOnly'] and context['kind'] == 'menu'):
                    fail('NO_ID_NAME_SCOPE_UNPROVEN')
            names = rule['allowedNames']
            if type(names) is not list or not 1 <= len(names) <= 80 or any(type(n) is not str for n in names) or len(set(names)) != len(names):
                fail('INVALID_ALLOWED_NAMES')
            for name in names:
                normalize_name(name, rule['underscoreAccelerators'])
    if sum(c['kind'] == 'main' for c in contexts.values()) != 1:
        fail('ONE_MAIN_CONTEXT_REQUIRED')
    for key in contexts:
        chain, current = set(), key
        while current is not None:
            if current in chain:
                fail('CONTEXT_PARENT_CYCLE')
            chain.add(current)
            current = contexts[current]['parent']
    return policy


def empty_label(status='not_requested'):
    return {'status': status, 'observedName': None, 'authorName': None, 'accelerator': None,
            'shortcut': None, 'accessKey': None, 'meaningConfirmed': False}


def matching_rules(node, ancestors, context):
    parent = ancestors[-1] if ancestors else None
    matching = []
    for rule in context['nameRules']:
        sel = rule['selector']
        if sel['directChildrenOnly'] and len(ancestors) != 1:
            continue
        if any(sel[f] is not None and sel[f] != node[f] for f in ('type', 'automationId', 'className')):
            continue
        if any(sel[f] is not None and (parent is None or sel[f] != parent[g])
               for f, g in (('parentType', 'type'), ('parentAutomationId', 'automationId'))):
            continue
        matching.append(rule)
    return matching


def read_label(provider, control, node, ancestors, context):
    if node['type'] not in NAME_TYPES or node['isOffscreen']:
        return empty_label()
    if any(a.get('label', {}).get('status') in ('unapproved', 'private_excluded', 'unavailable') for a in ancestors):
        return empty_label('unapproved')
    matching = matching_rules(node, ancestors, context)
    if len(matching) != 1:
        return empty_label('unapproved' if matching else 'not_requested')
    rule = matching[0]
    try:
        raw = provider.static_name(control)
        if not static_string(raw):
            return empty_label('private_excluded')
        if raw not in rule['allowedNames']:
            return empty_label('unapproved')  # Never persist an unknown/private Name.
        author, accelerator, shortcut = normalize_name(raw, rule['underscoreAccelerators'])
        access = None
        if rule['readShortcut']:
            try:
                key, access = provider.command_keys(control)
                shortcut = shortcut or (key if type(key) is str and len(key) <= 40 and KEY.fullmatch(key) else None)
                access = access if type(access) is str and len(access) <= 40 and KEY.fullmatch(access) else None
            except Exception:
                access = None
        return {'status': 'approved', 'observedName': raw, 'authorName': author,
                'accelerator': accelerator, 'shortcut': shortcut, 'accessKey': access,
                'meaningConfirmed': rule['meaningConfirmed']}
    except Exception:
        return empty_label('unavailable')


def projection(data):
    result = copy.deepcopy(data)
    try:
        if set(result) != {'windows'} or len(result['windows']) != 1 or set(result['windows'][0]) != {'elements'} or len(result['windows'][0]['elements']) != 1:
            fail('ONE_ROOT_REQUIRED')
        stack = [(result['windows'][0]['elements'][0], 0)]
    except (TypeError, KeyError):
        fail('INVALID_VISIT_TREE')
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > 512 or depth > 12 or type(node) is not dict or type(node.get('children')) is not list or len(node['children']) > 512:
            fail('TREE_LIMIT')
        node.pop('label', None)
        stack.extend((child, depth + 1) for child in node['children'])
    snapshot(result)
    return result


def validate_visit(value):
    fields = {'schemaVersion', 'contextId', 'context', 'application', 'snapshot', 'coverage',
              'visitId', 'sessionId', 'reopenedConfirmed', 'policySha256', 'scannerVersion'}
    if type(value) is not dict or set(value) != fields or value['schemaVersion'] != 'context-visit-1':
        fail('UNSUPPORTED_VISIT_SCHEMA')
    label(value['contextId'])
    if value['scannerVersion'] != SEMANTIC_VERSION or type(value['reopenedConfirmed']) is not bool:
        fail('INVALID_VISIT_EVIDENCE')
    if (any(type(value[k]) is not str for k in ('visitId', 'sessionId', 'policySha256'))
            or not re.fullmatch(r'[0-9a-f]{32}', value['visitId']) or not re.fullmatch(r'[0-9a-f]{32}', value['sessionId'])
            or not re.fullmatch(r'[0-9a-f]{64}', value['policySha256'])):
        fail('INVALID_VISIT_ID')
    if type(value['context']) is not dict or set(value['context']) != {'policyContexts'}:
        fail('INVALID_CONTEXT_EVIDENCE')
    validate_policy({'schemaVersion': 'label-policy-1', 'contexts': value['context']['policyContexts']})
    policy_context = value['context']['policyContexts'].get(value['contextId'])
    if policy_context is None:
        fail('CONTEXT_NOT_IN_POLICY')
    from .export import validate_capture
    projected = projection(value['snapshot'])
    # Reuse the baseline's strict application/state/coverage validation.
    validate_capture({'schemaVersion': 'capture-1', 'application': value['application'], 'context': value['contextId'],
                      'samples': [projected, projected], 'coverage': [value['coverage'], value['coverage']],
                      'tools': {'scannerVersion': '0.1.0', 'backend': 'offline-projection', 'backendVersion': 'unknown'}})
    if value['policySha256'] != policy_hash({'schemaVersion': 'label-policy-1', 'contexts': value['context']['policyContexts']}):
        fail('POLICY_HASH_MISMATCH')
    stack = [(value['snapshot']['windows'][0]['elements'][0], ())]
    approved = {name for rule in policy_context['nameRules'] for name in rule['allowedNames']}
    while stack:
        node, ancestors = stack.pop()
        evidence = node.get('label')
        if type(evidence) is not dict or set(evidence) != set(empty_label()) or evidence['status'] not in STATUSES:
            fail('INVALID_LABEL_EVIDENCE')
        if type(evidence['meaningConfirmed']) is not bool:
            fail('INVALID_MEANING_EVIDENCE')
        if evidence['status'] == 'approved':
            if node['type'] not in NAME_TYPES or evidence['observedName'] not in approved:
                fail('UNAPPROVED_EXPORTED_LABEL')
            if not static_string(evidence['observedName']) or not static_string(evidence['authorName']):
                fail('PRIVATE_LABEL')
            for field in ('accelerator', 'shortcut', 'accessKey'):
                if evidence[field] is not None and (type(evidence[field]) is not str or len(evidence[field]) > 40):
                    fail('INVALID_SHORTCUT')
            class EvidenceProvider:
                def static_name(self, _):
                    return evidence['observedName']
                def command_keys(self, _):
                    return evidence['shortcut'] or '', evidence['accessKey'] or ''
            if evidence != read_label(EvidenceProvider(), None, node, ancestors, policy_context):
                fail('LABEL_RULE_EVIDENCE_MISMATCH')
        elif evidence != empty_label(evidence['status']):
            fail('DENIED_LABEL_HAS_DATA')
        stack.extend((child, ancestors + (node,)) for child in node['children'])
    return value


def policy_hash(policy):
    return hashlib.sha256(dump(validate_policy(policy))).hexdigest()
