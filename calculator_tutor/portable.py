"""Bounded portable lesson data; compilation reuses the owner-supplied Validator."""
from dataclasses import dataclass
import hashlib
from object_repository.data import dump, loads
from .lesson import Step, STEPS, ResultCheck

SEAL=object()


def digest(value):
    return hashlib.sha256(dump(value)).hexdigest()


@dataclass(frozen=True)
class LessonPlan:
    lesson_id: str
    lesson_version: str
    application: str
    application_version: str
    passport_sha256: str
    lesson_sha256: str
    data_origin: str
    steps: tuple
    _seal: object = None
    provenance_sha256: str | None = None

    @property
    def validated(self):
        return self._seal is SEAL


def bounded(value):
    if len(dump(value))>8_000_000: raise ValueError('LESSON_BUNDLE_LIMIT')
    pending=[(value,0)];count=0
    while pending:
        item,depth=pending.pop();count+=1
        if count>30_000 or depth>40: raise ValueError('LESSON_BUNDLE_LIMIT')
        if type(item) is dict: pending.extend((v,depth+1) for v in item.values())
        elif type(item) is list: pending.extend((v,depth+1) for v in item)


def validate_profile(lesson,passport,policy,visits,evidence=None):
    bounded([lesson,passport,policy,visits])
    fields={'schemaVersion','application','applicationVersion','language','title','steps',
            'lessonId','lessonVersion','adapterId','dataOrigin','passportSha256','contextPolicySha256','evidenceSha256'}
    if type(lesson) is not dict or set(lesson)!=fields or lesson['schemaVersion']!='0.2':
        raise ValueError('INVALID_PORTABLE_LESSON')
    from object_repository.data import LABEL
    for key in ('lessonId','lessonVersion'):
        if type(lesson[key]) is not str or not LABEL.fullmatch(lesson[key]):raise ValueError('INVALID_LESSON_ID')
    if lesson['dataOrigin']=='native-reviewed':
        from .real_passport import ReviewedEvidence
        if (type(evidence) is not ReviewedEvidence or not evidence.matches(passport,policy,visits)
                or lesson['application']!='CalculatorApp' or lesson['applicationVersion']!='11.2607.0.0'):
            raise ValueError('LOCAL_PROVENANCE_REVIEW_REQUIRED')
    elif (lesson['application']!='calculator' or lesson['dataOrigin']!='synthetic'
            or passport.get('dataOrigin')!='synthetic'):
        raise ValueError('BLOCKED_REAL_PASSPORT')
    if lesson['adapterId']!='calculator-t006':raise ValueError('UNSUPPORTED_ADAPTER')
    if (lesson['passportSha256']!=digest(passport) or lesson['contextPolicySha256']!=digest(policy)
            or lesson['evidenceSha256']!=digest(visits)):
        raise ValueError('LESSON_BINDING_MISMATCH')
    if (type(lesson['title']) is not str or not 1<=len(lesson['title'])<=80 or lesson['language']!='ru'
            or type(lesson['applicationVersion']) is not str or not lesson['applicationVersion']):
        raise ValueError('INVALID_LESSON_HEADER')
    if type(lesson['steps']) is not list or len(lesson['steps'])!=len(STEPS):
        raise ValueError('MVP_REQUIRES_FIVE_STEPS')
    expected={'id','page','target','explanation','demonstration','practice','reset','verification',
              'label','before','after','result_check'}
    seen=set()
    for index,(item,approved) in enumerate(zip(lesson['steps'],STEPS)):
        if type(item) is not dict or set(item)!=expected:raise ValueError('INVALID_PORTABLE_STEP')
        if type(item['id']) is not str or not LABEL.fullmatch(item['id']) or item['id'] in seen:
            raise ValueError('INVALID_STEP_ID')
        seen.add(item['id'])
        for k in ('label','explanation','practice','reset'):
            if type(item[k]) is not str or not 1<=len(item[k])<=400 or any(ord(c)<32 for c in item[k]):
                raise ValueError('INVALID_LESSON_TEXT')
        if item['before']!=(list(approved.before) if approved.before is not None else None) or item['after']!=list(approved.after):
            raise ValueError('UNSUPPORTED_CALCULATOR_TRANSITION')
        obj=passport['objects'].get(item['target'],{})
        if obj.get('locator',{}).get('automationId')!=approved.control_id or item['page']!='main':
            raise ValueError('UNSUPPORTED_CALCULATOR_TARGET')
        demo=item['demonstration']
        if type(demo) is not dict or set(demo)!={'action','durationMs'} or demo['action']!='highlight_then_click' or type(demo['durationMs']) is not int or demo['durationMs']!=3500:
            raise ValueError('INVALID_DEMONSTRATION')
        check=item['result_check']
        if index<4:
            if check!={'type':'manual_confirmation'} or item['verification']!={'mode':'manual'}:
                raise ValueError('INVALID_RESULT_CHECK')
        else:
            if (type(check) is not dict or set(check)!={'type','expected','target'}
                    or check['type']!='calculator_display_equals' or check['expected']!='14'
                    or item['verification']!={'mode':'typed'}):raise ValueError('INVALID_RESULT_CHECK')


def compile_lesson(raw,passport,policy,visits,*,evidence=None):
    if type(raw) is not bytes or len(raw)>65_536:raise ValueError('LESSON_BYTE_LIMIT')
    lesson=loads(raw)
    if type(lesson) is not dict or lesson.get('schemaVersion')!='0.2':
        raise ValueError('PORTABLE_LESSON_REQUIRED')
    from integrations.lesson_validator.lesson_validator import validate
    errors,_=validate(lesson,passport,policy=policy,visits=visits,evidence=evidence)
    if errors:raise ValueError('LESSON_VALIDATION_FAILED')
    steps=[]
    for item in lesson['steps']:
        check=item['result_check']
        result=ResultCheck(check['type'],check.get('expected'),check.get('target'))
        steps.append(Step(item['label'],passport['objects'][item['target']]['locator']['automationId'],
            item['explanation'],item['reset'],tuple(item['before']) if item['before'] is not None else None,
            tuple(item['after']),item['id'],item['target'],item['page'],result))
    return LessonPlan(lesson['lessonId'],lesson['lessonVersion'],lesson['application'],lesson['applicationVersion'],
                      digest(passport),digest(lesson),lesson['dataOrigin'],tuple(steps),SEAL,
                      evidence.provenance_sha256 if lesson['dataOrigin']=='native-reviewed' else None)
