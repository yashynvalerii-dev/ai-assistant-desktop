"""Incremental context export: existing Builder keys plus versioned semantic candidates."""
import hashlib
from pathlib import Path
import re

from integrations.passport_builder.passport_builder import build
from .structural_locator import is_structural
from .data import IDENTIFIER, MAX_TOTAL, PATTERNS, SENSITIVE, dump, fail, read_json
from .export import BUILDER_SHA, filtered, verify_export
from .semantics import (MAX_CONTEXTS, MAX_VISITS, SEMANTIC_VERSION, projection,
                        normalize_name, validate_policy, validate_visit)


def signature(node, ancestors):
    return node['type'], node['automationId'], node['className'], tuple(tuple(a) for a in ancestors)


def load_visits(paths):
    if not 2 <= len(paths) <= MAX_VISITS:
        fail('VISIT_COUNT_LIMIT')
    if sum(Path(p).stat().st_size for p in paths) > MAX_TOTAL:
        fail('TOTAL_VISIT_BYTE_LIMIT')
    return [validate_visit(read_json(p)) for p in paths]


def export_contexts(visits, policy, out, baseline_dir=None, reviewed=False, unsupported=None):
    validate_policy(policy)
    if reviewed is not True:
        fail('LABEL_AND_IDENTIFIER_REVIEW_REQUIRED')
    if not 2 <= len(visits) <= MAX_VISITS or sum(len(dump(v)) for v in visits) > MAX_TOTAL:
        fail('VISIT_TOTAL_LIMIT')
    groups, visit_ids, session_ids = {}, set(), set()
    app, locale_evidence = None, []
    for value in visits:
        validate_visit(value)
        if value.get('purpose') == 'preliminary':
            fail('PRELIMINARY_NOT_FINAL_EVIDENCE')
        if value['visitId'] in visit_ids:
            fail('DUPLICATE_VISIT')
        visit_ids.add(value['visitId'])
        session_ids.add(value['sessionId'])
        if app is None:
            app = value['application']
        if any(value['application'][f] != app[f] for f in ('id', 'version', 'versionSource')):
            fail('APPLICATION_METADATA_CHANGED')
        locale_evidence.append((value['application']['locale'], value['application']['localeSource']))
        key = value['contextId']
        if key not in policy['contexts'] or value['context']['policyContexts'][key] != policy['contexts'][key]:
            fail('CONTEXT_POLICY_CHANGED')
        groups.setdefault(key, []).append(value)
    if len(session_ids) != 1 or len(groups) > MAX_CONTEXTS:
        fail('MIXED_WINDOW_SESSIONS')
    if len({v['policySha256'] for v in visits}) != 1:
        fail('MIXED_FINAL_POLICIES')
    for pair in groups.values():
        if len(pair) != 2 or pair[0]['policySha256'] != pair[1]['policySha256'] or [p['reopenedConfirmed'] for p in pair] != [False, True]:
            fail('TWO_VISITS_WITH_REOPEN_CONFIRMATION_REQUIRED')
    main = next(k for k, s in policy['contexts'].items() if s['kind'] == 'main')
    if main not in groups:
        fail('MAIN_PAIR_REQUIRED')
    unsupported = unsupported or {}
    reasons = {'OWNER_CHAIN_UNPROVEN', 'CONTEXT_NOT_AVAILABLE', 'NAME_SCOPE_UNPROVEN',
               'NOT_OPENED', 'OUT_OF_SCOPE', 'PROVIDER_UNSUPPORTED', 'TRUNCATED'}
    if type(unsupported) is not dict or any(k not in policy['contexts'] or v not in reasons for k, v in unsupported.items()):
        fail('INVALID_UNSUPPORTED_CONTEXT')
    kit = Path(__file__).resolve().parents[1] / 'integrations/passport_builder/passport_builder.py'
    if hashlib.sha256(kit.read_bytes()).hexdigest() != BUILDER_SHA:
        fail('BUILDER_PROVENANCE_MISMATCH')
    sources, excluded, records = {}, 0, []
    for context_id, pair in sorted(groups.items()):
        for index, value in enumerate(pair, 1):
            data, dropped = filtered(projection(value['snapshot']))
            excluded += dropped
            page = context_id + '__visit' + str(index)
            sources[page] = data
            records.append((context_id, index, page, value))
    legacy = build(sources)
    lookup = {signature(row, row['ancestorPath']): key for key, row in legacy['catalog'].items()}
    objects, contexts = {}, {}
    for context_id, index, page, value in records:
        context = contexts.setdefault(context_id, {'kind': policy['contexts'][context_id]['kind'],
            'parent': policy['contexts'][context_id]['parent'], 'trigger': policy['contexts'][context_id]['trigger'],
            'returnTo': policy['contexts'][context_id]['returnTo'], 'relationEvidence': 'human_confirmed',
            'samples': 2, 'reopenEvidence': 'human_confirmed', 'coverage': [], 'excludedLabels': {}})
        if policy['contexts'][context_id]['kind'] == 'view':
            context['viewRoot'] = policy['contexts'][context_id]['viewRoot']
            context['presenceEvidence'] = ('unique_visible_structural_anchor' if context['viewRoot'] is not None
                                           else 'human_declared_structural_only')
        if context['kind'] == 'view' and is_structural(context['viewRoot']):
            context['presenceEvidence'] = 'unique_reopened_structural_description'
            context['structuralEvidence'] = {'locatorVersion': 'structural-1', 'visits': 2,
                'samePolicy': True, 'sameSession': True, 'reopened': True,
                'semanticMeaningConfirmed': False, 'actionTested': False}
        context['coverage'].append(value['coverage'])
        context.setdefault('localeObservations', []).append({'value': value['application']['locale'], 'source': value['application']['localeSource']})
        stack = [(value['snapshot']['windows'][0]['elements'][0], (), (), False)]
        while stack:
            node, ancestors, semantic_ancestors, blocked = stack.pop()
            if any(not IDENTIFIER.fullmatch(node[f]) or SENSITIVE.search(node[f]) for f in ('automationId', 'className')):
                continue  # Exclude dependent paths too, exactly as baseline filtering.
            evidence = node['label']
            if evidence['status'] != 'approved':
                context['excludedLabels'][evidence['status']] = context['excludedLabels'].get(evidence['status'], 0) + 1
            denied = evidence['status'] in ('unapproved', 'private_excluded', 'unavailable')
            blocked = blocked or denied
            item = {f: node[f] for f in ('type', 'automationId', 'className')}
            item['approvedName'] = evidence['observedName']
            locator = dict(item, locatorVersion=1, context=context_id, ancestors=list(semantic_ancestors))
            object_id = 'sem1-' + hashlib.sha256(dump(locator)).hexdigest()
            structural = signature(node, ancestors)
            legacy_key = lookup.get(structural)
            if legacy_key is None:
                fail('LEGACY_STRUCTURAL_JOIN_FAILED')
            row = objects.setdefault(object_id, {'legacyStructuralKey': legacy_key, 'context': context_id, 'type': node['type'],
                'locator': None if blocked else locator, 'label': evidence, 'counts': {}, 'states': {},
                'labelObservations': [], 'patternObservations': [], 'reasons': ['UNAPPROVED_SELF_OR_ANCESTOR'] if blocked else [],
                '_signature': locator, 'actionTested': False})
            if row['legacyStructuralKey'] != legacy_key or row['_signature'] != locator:
                fail('SEMANTIC_KEY_COLLISION')
            row['counts'][page] = row['counts'].get(page, 0) + 1
            row['states'].setdefault(page, []).append({'enabled': node['isEnabled'], 'visible': not node['isOffscreen']})
            row['patternObservations'].append(node.get('patterns', {}))
            row['labelObservations'].append(evidence)
            if blocked:
                row['locator'] = None
                row['reasons'] = ['UNAPPROVED_SELF_OR_ANCESTOR']
            parent = (node['type'], node['automationId'], node['className'])
            stack.extend((child, ancestors + (parent,), semantic_ancestors + (item,), blocked) for child in node['children'])
    for row in objects.values():
        pages = [row['context'] + '__visit1', row['context'] + '__visit2']
        counts = [row['counts'].get(p, 0) for p in pages]
        row['repeatStable'] = counts[0] == counts[1] and counts[0] > 0
        complete = (all(not v['coverage']['truncated'] and not v['coverage']['excludedPasswordBranches'] for v in groups[row['context']])
                    and all(not legacy['pages'][p]['hiddenBranches'] for p in pages))
        row['observedCountUnique'] = counts == [1, 1]
        row['uniqueness'] = 'ambiguous' if any(c > 1 for c in counts) else 'unique' if complete and counts == [1, 1] else 'unknown'
        row['uniqueAcrossVisits'] = row['uniqueness'] == 'unique'
        row['labelRepeatStable'] = all(v == row['labelObservations'][0] for v in row['labelObservations'])
        row['labelStatuses'] = sorted({v['status'] for v in row['labelObservations']})
        if not row['labelRepeatStable']:
            row['reasons'].append('LABEL_EVIDENCE_CHANGED')
        row['locatorCandidate'] = row['locator'] is not None and row['uniqueAcrossVisits'] and row['labelRepeatStable']
        row['patterns'] = {}
        for name in PATTERNS:
            values = [o.get(name) for o in row['patternObservations']]
            available = values[0] if row['repeatStable'] and values and all(type(v) is bool and v == values[0] for v in values) else None
            row['patterns'][name] = {'available': available, 'evidence': 'observed' if available is not None else 'unknown', 'actionTested': False}
        row.pop('patternObservations')
        row.pop('labelObservations')
        row.pop('_signature')
    baseline = {'status': 'not_supplied'}
    if baseline_dir is not None:
        verify_export(baseline_dir)
        old = read_json(Path(baseline_dir) / 'passport.json')
        if old.get('schemaVersion') != '0.2' or type(old.get('catalog')) is not dict:
            fail('BASELINE_SCHEMA_REJECTED')
        if type(old.get('application')) is not dict or any(old['application'].get(f) != app[f] for f in ('id', 'version')):
            fail('BASELINE_APPLICATION_MISMATCH')
        old_keys = set(old['catalog'])
        if any(not re.fullmatch(r'[a-f0-9]{24}', k) for k in old_keys):
            fail('BASELINE_KEYS_INVALID')
        new_keys = {r['legacyStructuralKey'] for r in objects.values() if r['context'] == main}
        editors = [k for k, r in old['catalog'].items() if r['type'] in ('Edit', 'Document') and r.get('automationId')]
        baseline = {'status': 'compared_v02', 'passportSha256': hashlib.sha256((Path(baseline_dir) / 'passport.json').read_bytes()).hexdigest(),
                    'mainKeysPreserved': len(old_keys & new_keys), 'mainKeysAdded': len(new_keys - old_keys),
                    'mainKeysMissing': len(old_keys - new_keys),
                    'editorCandidates': {k: any(r['context'] == main and r['legacyStructuralKey'] == k and r['uniqueAcrossVisits'] for r in objects.values()) for k in editors}}
    unavailable = []
    for key, row in objects.items():
        if row['type'] not in ('MenuItem', 'Button', 'CheckBox', 'RadioButton'):
            continue
        codes = list(row['reasons'])
        if row['label']['status'] != 'approved': codes.append('LABEL_NOT_APPROVED')
        if row['uniqueness'] != 'unique': codes.append('UNIQUENESS_' + row['uniqueness'].upper())
        if not all(s['enabled'] and s['visible'] for states in row['states'].values() for s in states): codes.append('DISABLED_OR_OFFSCREEN')
        if codes:
            unavailable.append({'object': key, 'context': row['context'], 'reasons': codes})
    for key, context in contexts.items():
        rows = [r for r in objects.values() if r['context'] == key]
        expected = {normalize_name(n, rule['underscoreAccelerators'])[0]
                    for rule in policy['contexts'][key]['nameRules'] for n in rule['allowedNames']}
        observed = {r['label']['authorName'] for r in rows if r['label']['status'] == 'approved'}
        context['quality'] = {'unique': sum(r['uniqueAcrossVisits'] for r in rows),
            'ambiguous': sum(r['uniqueness'] == 'ambiguous' for r in rows),
            'unknownUniqueness': sum(r['uniqueness'] == 'unknown' for r in rows),
            'approvedNames': len(observed), 'plannedLabelsNotObserved': sorted(expected - observed),
            'mainMenuLabels': sorted({r['label']['authorName'] for r in rows if r['type'] == 'MenuItem'
                and r['label']['status'] == 'approved' and r['locator'] and r['locator']['ancestors']
                and r['locator']['ancestors'][-1]['type'] == 'MenuBar'})}
    coverage = {'contextsCaptured': len(groups), 'contextsPlanned': len(policy['contexts']),
                'missingContexts': {k: unsupported.get(k, 'NOT_OPENED') for k in policy['contexts'] if k not in groups},
                'privateNodesExcluded': excluded, 'uniqueCandidates': sum(r['locatorCandidate'] for r in objects.values()),
                'ambiguousGroups': sum(r['uniqueness'] == 'ambiguous' for r in objects.values()),
                'unknownUniqueness': sum(r['uniqueness'] == 'unknown' for r in objects.values()),
                'truncated': any(v['coverage']['truncated'] for _, _, _, v in records)}
    app = dict(app)
    if len(set(locale_evidence)) != 1:
        app.update(locale='und', localeSource='unknown')
    passport = dict(legacy, schemaVersion='0.3', semanticLocatorVersion=1, application=app,
                    source='Windows-MCP scoped UIA context visits',
                    contexts=contexts, objects=objects, coverage=coverage, baselineComparison=baseline,
                    unavailableCommands=unavailable)
    ref = ['# Context Object Repository (v0.3)', '', 'Observed labels are approved static strings; actionTested=false. No tested lesson actions.',
           'Navigation parent/trigger/return is human-confirmed, not an executable navigation plan.', '']
    for context_id, context in contexts.items():
        ref.extend([f'## {context_id}', f"kind={context['kind']}; parent={context['parent']}; trigger={context['trigger']}; return={context['returnTo']}"])
        for key, row in sorted(objects.items()):
            if row['context'] != context_id:
                continue
            ref.extend([f"- {key}: {row['label']['authorName'] or '(no approved label)'}; unique={row['uniqueAcrossVisits']}; stable={row['repeatStable']}; candidate={row['locatorCandidate']}",
                        '  locator=' + dump(row['locator']).decode('ascii').strip(),
                        '  patterns=' + dump(row['patterns']).decode('ascii').strip()])
    report = ('T-008A.2 static Object Repository; no actions tested.\n'
              + 'Coverage: ' + dump(coverage).decode('ascii')
              + 'Baseline comparison: ' + dump(baseline).decode('ascii')
              + 'Per-context coverage/excluded labels: ' + dump(contexts).decode('ascii')
              + 'Unavailable/blocked command candidates: ' + dump(unavailable).decode('ascii')
              + 'plannedLabelsNotObserved are policy expectations, not observed commands/translations.\n'
              + 'More objects is not acceptance. Review main editor uniqueness, five menu identities, commands and gaps before authoring.\n')
    files = {'passport.json': dump(passport), 'ai_reference.md': ('\n'.join(ref) + '\n').encode('utf-8'), 'REPORT.txt': report.encode('utf-8')}
    manifest = {'schemaVersion': '0.3', 'passportSha256': hashlib.sha256(files['passport.json']).hexdigest(),
                'files': {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
                'toolVersions': {'scanner': SEMANTIC_VERSION, 'windowsMCPRequired': '0.9.1', 'builderSourceSha256': BUILDER_SHA},
                'coverage': coverage, 'reviewedLabelsAndIdentifiers': True,
                'limitations': 'Integrity only, not authenticity. Locator candidates require fresh unique live validation; no automatic actions.'}
    files['manifest.json'] = dump(manifest)
    if sum(len(raw) for raw in files.values()) > MAX_TOTAL:
        fail('EXPORT_BYTE_LIMIT')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        with (out / name).open('xb') as stream:
            stream.write(raw)
    return manifest


def verify_context_export(path):
    path = Path(path)
    manifest = read_json(path / 'manifest.json')
    if type(manifest) is not dict or manifest.get('schemaVersion') != '0.3' or type(manifest.get('files')) is not dict or set(manifest['files']) != {'passport.json', 'ai_reference.md', 'REPORT.txt'}:
        fail('CONTEXT_MANIFEST_INVALID')
    for name, digest in manifest['files'].items():
        file = path / name
        if file.is_symlink() or file.stat().st_size > MAX_TOTAL or hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            fail('CONTEXT_HASH_MISMATCH')
    if manifest.get('passportSha256') != manifest['files']['passport.json']:
        fail('CONTEXT_HASH_MISMATCH')
    return manifest
