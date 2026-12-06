"""Deterministic test data, NOT a captured/reviewed Calculator repository.

No providers, GUI, native APIs or runner are started. Uses the existing Builder.
"""
import copy
import json
from pathlib import Path
import tempfile

from calculator_tutor.lesson import STEPS
from calculator_tutor.portable import digest
from object_repository.context_export import export_contexts
from object_repository.data import PATTERNS, read_json
from object_repository.semantics import empty_label, policy_hash


def bundle():
    policy = {'schemaVersion': 'label-policy-1', 'contexts': {'main': {
        'kind': 'main', 'parent': None, 'trigger': None, 'returnTo': None,
        'relationConfirmed': True, 'staticContextConfirmed': False,
        'rootClass': 'SyntheticCalculator', 'nameRules': []}}}

    def node(typ, aid, cls, children=None):
        return dict(type=typ, automationId=aid, className=cls, isEnabled=True,
                    isOffscreen=False, children=children or [], label=empty_label(),
                    patterns={p: typ == 'Button' and p == 'Invoke' for p in PATTERNS})

    children = [node('Button', s.control_id, 'Button') for s in STEPS]
    children.append(node('Text', 'CalculatorResults', 'TextBlock'))
    root = node('Window', 'root', 'SyntheticCalculator', children)
    visits = [{'schemaVersion': 'context-visit-1', 'contextId': 'main',
        'context': {'policyContexts': copy.deepcopy(policy['contexts'])},
        'application': {'id': 'calculator', 'version': '0.0.0',
            'locale': 'ru-RU', 'versionSource': 'user_supplied', 'localeSource': 'user_supplied'},
        'snapshot': {'windows': [{'elements': [copy.deepcopy(root)]}]},
        'coverage': {'truncated': False, 'excludedPasswordBranches': 0},
        'visitId': f'{i:032x}', 'sessionId': 'a' * 32, 'reopenedConfirmed': i == 2,
        'policySha256': policy_hash(policy), 'scannerVersion': '0.2.0'} for i in (1, 2)]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'fixture'
        export_contexts(visits, policy, out, reviewed=True)
        passport = read_json(out / 'passport.json')
    passport['dataOrigin'] = 'synthetic'
    keys = {r['locator']['automationId']: k for k, r in passport['objects'].items()}
    lesson = dict(schemaVersion='0.2', application='calculator',
        applicationVersion='0.0.0', language='ru', title='9 + 5 = 14',
        lessonId='calculator-addition-9-5', lessonVersion='1', adapterId='calculator-t006',
        dataOrigin='synthetic', passportSha256=digest(passport),
        contextPolicySha256=digest(policy), evidenceSha256=digest(visits), steps=[])
    for i, step in enumerate(STEPS):
        check = ({'type': 'calculator_display_equals', 'expected': '14', 'target': keys['CalculatorResults']}
                 if i == 4 else {'type': 'manual_confirmation'})
        lesson['steps'].append(dict(id=f'step-{i+1}', page='main', target=keys[step.control_id],
            explanation=step.explanation, demonstration={'action': 'highlight_then_click', 'durationMs': 3500},
            practice='Восстановите состояние вручную и самостоятельно повторите действие.', reset=step.restore,
            verification={'mode': 'typed' if i == 4 else 'manual'}, label=step.label,
            before=list(step.before) if step.before is not None else None, after=list(step.after), result_check=check))
    return lesson, passport, policy, visits


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    for name, value in zip(('lesson', 'passport', 'policy', 'visits'), bundle()):
        (out / (name + '.json')).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
