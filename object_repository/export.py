"""Reuse the owner's Builder after validation; author export never executes a lesson."""
import copy
import hashlib
import json
from pathlib import Path
import re

from integrations.passport_builder.passport_builder import build
from . import VERSION
from .data import (IDENTIFIER, PATTERNS, SENSITIVE, dump, fail, label,
                   read_json, snapshot)

BUILDER_SHA = 'e35b3a9bb324665efa97d8d2ad2bdd2fb91232996fe205ac41b44236ae5ea983'


def validate_capture(value):
    if type(value) is not dict or set(value) != {'schemaVersion', 'application', 'context', 'samples', 'coverage', 'tools'} or value['schemaVersion'] != 'capture-1':
        fail('UNSUPPORTED_CAPTURE')
    label(value['context'])
    tools = value['tools']
    if (type(tools) is not dict or set(tools) != {'scannerVersion', 'backend', 'backendVersion'}
            or tools['scannerVersion'] != VERSION
            or (tools['backend'], tools['backendVersion']) not in
            (('windows-mcp-uia', '0.9.1'), ('offline-projection', 'unknown'))):
        fail('INVALID_TOOL_EVIDENCE')
    app = value['application']
    if type(app) is not dict or set(app) != {'id', 'version', 'locale', 'versionSource', 'localeSource'}:
        fail('INVALID_APPLICATION')
    label(app['id'])
    if type(app['version']) is not str or not re.fullmatch(r'unknown|[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}', app['version']):
        fail('INVALID_VERSION')
    if type(app['locale']) is not str or not re.fullmatch(r'und|[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}', app['locale']):
        fail('INVALID_LOCALE')
    if app['versionSource'] not in ('file_version', 'user_supplied', 'unknown') or app['localeSource'] not in ('UIA.Culture', 'user_supplied', 'unknown'):
        fail('INVALID_METADATA_EVIDENCE')
    samples, coverage = value['samples'], value['coverage']
    if type(samples) is not list or not 2 <= len(samples) <= 16 or type(coverage) is not list or len(coverage) != len(samples):
        fail('TWO_BOUNDED_SAMPLES_REQUIRED')
    for data, evidence in zip(samples, coverage):
        snapshot(data)
        if type(evidence) is not dict or set(evidence) != {'truncated', 'excludedPasswordBranches'}:
            fail('INVALID_COVERAGE')
        if type(evidence['truncated']) is not bool or type(evidence['excludedPasswordBranches']) is not int or not 0 <= evidence['excludedPasswordBranches'] <= 512:
            fail('INVALID_COVERAGE')
    return value


def nodes(data):
    stack = list(data['windows'][0]['elements'])
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node['children']))


def preview(capture):
    validate_capture(capture)
    identities = sorted({(n['type'], n['automationId'], n['className'])
                         for s in capture['samples'] for n in nodes(s)})
    return ('PRIVATE LOCAL REVIEW — do not upload this file.\n'
            'Check EVERY identifier/class for names, paths, secrets and project data.\n'
            'Names/values/document text were not collected. Identifiers can still be private.\n'
            + 'Also review application/context labels: ' + json.dumps([capture['application'], capture['context']], ensure_ascii=True) + '\n'
            + '\n'.join(json.dumps(row, ensure_ascii=True) for row in identities) + '\n')


def filtered(data):
    result = copy.deepcopy(data)
    dropped = 0

    def clean(node):
        nonlocal dropped
        values = (node['automationId'], node['className'])
        if any(not IDENTIFIER.fullmatch(v) or SENSITIVE.search(v) for v in values):
            dropped += sum(1 for _ in nodes({'windows': [{'elements': [node]}]}))
            return None
        children = [clean(child) for child in node['children']]
        node['children'] = [child for child in children if child is not None]
        if len(node['children']) != len(children):
            node['childrenHidden'] = True
        return node

    root = clean(result['windows'][0]['elements'][0])
    if root is None:
        fail('PRIVATE_ROOT_IDENTIFIER')
    result['windows'][0]['elements'] = [root]
    return result, dropped


def export_capture(capture, out, reviewed=False):
    validate_capture(capture)
    if reviewed is not True:
        fail('IDENTIFIER_REVIEW_REQUIRED')
    kit = Path(__file__).resolve().parents[1] / 'integrations/passport_builder/passport_builder.py'
    if hashlib.sha256(kit.read_bytes()).hexdigest() != BUILDER_SHA:
        fail('BUILDER_PROVENANCE_MISMATCH')
    sources, excluded = {}, 0
    for index, data in enumerate(capture['samples'], 1):
        data, dropped = filtered(data)
        sources[f'sample-{index:02}'] = data
        excluded += dropped
    passport = build(sources)  # Existing structural key/count/ambiguity algorithm.
    passport.update(schemaVersion='0.2', application=capture['application'], context=capture['context'])
    # Join annotations to the existing catalog by its exact structural tuple;
    # do not implement a second structural-ID/hash algorithm.
    annotations = {}
    for data in sources.values():
        stack = [(data['windows'][0]['elements'][0], ())]
        while stack:
            node, ancestors = stack.pop()
            identity = (node['type'], node['automationId'], node['className'], ancestors)
            annotations.setdefault(identity, []).append(node.get('patterns', {}))
            parent = (node['type'], node['automationId'], node['className'])
            stack.extend((child, ancestors + (parent,)) for child in node['children'])
    for key, row in passport['catalog'].items():
        states = row['pages']
        counts = [states.get(page, {}).get('count', 0) for page in sources]
        row['repeatStable'] = len(set(counts)) == 1 and counts[0] > 0
        identity = (row['type'], row['automationId'], row['className'], tuple(tuple(a) for a in row['ancestorPath']))
        evidence = annotations[identity]
        if sum(counts) != len(evidence):
            fail('STRUCTURAL_KEY_COLLISION')
        row['patterns'] = {}
        for name in PATTERNS:
            observations = [item.get(name) for item in evidence]
            value = observations[0] if row['repeatStable'] and observations and all(type(v) is bool and v == observations[0] for v in observations) else None
            row['patterns'][name] = {'available': value, 'evidence': 'observed' if value is not None else 'unknown', 'actionTested': False}
    stable = sum(row['repeatStable'] for row in passport['catalog'].values())
    coverage = {'samples': len(sources), 'stableStructuralGroups': stable,
                'unstableStructuralGroups': len(passport['catalog']) - stable,
                'excludedPrivateNodes': excluded,
                'excludedPasswordBranches': sum(c['excludedPasswordBranches'] for c in capture['coverage']),
                'truncated': any(c['truncated'] for c in capture['coverage']) or any(p['hiddenBranches'] for p in passport['pages'].values()) > 0}
    passport['coverage'] = coverage
    passport['limitations'] += ' Pattern availability is not a tested action. Version/locale evidence is labelled. No course/runtime compatibility is certified.'
    ref = ['# Object Repository author reference', '', passport['limitations'], '',
           f"Application: {capture['application']['id']}; version: {capture['application']['version']}; locale: {capture['application']['locale']}",
           f'Coverage: {coverage}', '', 'key | type | automationId | class | repeatStable | patterns (observed only)']
    for key, row in sorted(passport['catalog'].items()):
        ref.append(f"{key} | {row['type']} | {row['automationId'] or '(none)'} | {row['className']} | {row['repeatStable']} | "
                   + ', '.join(f"{name}={item['available']}" for name, item in row['patterns'].items()))
    ambiguous = sum(not r['repeatStable'] or any(p['count'] != 1 for p in r['pages'].values())
                    for r in passport['catalog'].values())
    without_id = sum(not r['automationId'] for r in passport['catalog'].values())
    report = ('T-008A structural export; no lesson actions tested.\n'
              f"Application: {capture['application']['id']}; fixed-file version: {capture['application']['version']} "
              f"({capture['application']['versionSource']}); locale: {capture['application']['locale']} ({capture['application']['localeSource']}).\n"
              f'Samples: {len(sources)}; stable groups: {stable}; unstable groups: {coverage["unstableStructuralGroups"]}\n'
              f"Observations per sample: {[passport['pages'][p]['observations'] for p in sources]}; "
              f'ambiguous structural groups: {ambiguous}; groups without AutomationId: {without_id}.\n'
              f'Excluded private nodes: {excluded}; truncated: {coverage["truncated"]}\n'
              'Inspect passport/reference before manual transfer. Never transfer capture.json or REVIEW.txt.\n'
              'No document text, control names/values, clipboard, screenshots, window handles or private paths included.\n'
              'Absence of AutomationId is not permission to guess. Stable groups can still be ambiguous. Runtime revalidation required.\n'
              'Pattern availability is observed only, all actionTested=false. SelectionPattern is not a test of TextRange selection.\n'
              'candidateInteractive is the legacy Builder type allowlist, not a capability test (Document can expose Text/Value).\n'
              'meaningVerified=false is preserved. No input, selection, Undo or clipboard action was executed.\n'
              'File version comes from fixed VS_FIXEDFILEINFO; a localized version string may differ.\n'
              'Only the captured context is covered; menus/dialogs were not opened. A course requires T-008B and separate action approval.\n')
    files = {'passport.json': dump(passport), 'ai_reference.md': ('\n'.join(ref) + '\n').encode('utf-8'), 'REPORT.txt': report.encode('utf-8')}
    manifest = {'schemaVersion': '0.2', 'passportSha256': hashlib.sha256(files['passport.json']).hexdigest(),
                'files': {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()},
                'toolVersions': dict(capture['tools'], builderSourceSha256=BUILDER_SHA),
                'coverage': coverage, 'identifiersReviewed': True,
                'provenance': 'Local capture file; checksums provide integrity, not authenticity or tested action evidence.'}
    files['manifest.json'] = dump(manifest)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        with (out / name).open('xb') as stream:
            stream.write(raw)
    return manifest


def verify_export(path):
    path = Path(path)
    manifest = read_json(path / 'manifest.json')
    if (type(manifest) is not dict or manifest.get('schemaVersion') != '0.2'
            or type(manifest.get('files')) is not dict
            or set(manifest['files']) != {'passport.json', 'ai_reference.md', 'REPORT.txt'}):
        fail('INVALID_MANIFEST')
    for name, digest in manifest['files'].items():
        file = path / name
        if file.is_symlink() or file.stat().st_size > 8_000_000:
            fail('UNSAFE_EXPORT_FILE')
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            fail('HASH_MISMATCH')
    if manifest['passportSha256'] != manifest['files']['passport.json']:
        fail('PASSPORT_HASH_MISMATCH')
    return manifest
