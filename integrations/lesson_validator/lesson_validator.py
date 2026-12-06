"""Offline structural validator; never executes lessons. Python 3.10+."""
import argparse, json, pathlib, sys, re

def load(path):
    with open(path,'rb') as f: raw=f.read(10_000_001)
    if len(raw)>10_000_000: raise ValueError('JSON exceeds 10 MB')
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError('Duplicate JSON key')
            d[k]=v
        return d
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=pairs,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('Invalid JSON constant')))

def _validate_legacy(lesson, passport):
    errors=[]; warnings=[]
    def require(ok,msg):
        if not ok: errors.append(msg)
    def fields(obj, keys, label):
        if not isinstance(obj,dict) or set(obj)!=set(keys.split()):
            errors.append(label+': unexpected or missing fields'); return False
        return True
    def string(x): return isinstance(x,str) and bool(x.strip()) and len(x)<=4000
    if not isinstance(passport,dict) or passport.get('schemaVersion')!='0.1' or not isinstance(passport.get('catalog'),dict) or not isinstance(passport.get('pages'),dict): return ['Unsupported passport'],[]
    if not fields(lesson,'schemaVersion application applicationVersion language title steps','Lesson'): return errors,warnings
    require(lesson['schemaVersion']=='0.1','Unsupported lesson version')
    for k in ('application','applicationVersion','language','title'): require(string(lesson[k]),'Invalid '+k)
    steps=lesson['steps']
    if not isinstance(steps,list) or not 1<=len(steps)<=100: return errors+['Expected 1–100 steps'],warnings
    seen=set()
    for i,s in enumerate(steps,1):
        label=f'Step {i}'
        if not fields(s,'id page target explanation demonstration practice reset verification',label): continue
        for k in ('id','page','target','explanation','practice','reset'): require(string(s[k]),label+': invalid '+k)
        if not all(string(s[k]) for k in ('id','page','target')): continue
        require(s['id'] not in seen,label+': duplicate ID'); seen.add(s['id'])
        page=passport['pages'].get(s['page'],{}); row=passport['catalog'].get(s['target'],{})
        state=row.get('pages',{}).get(s['page'],{})
        require(page.get('elements',{}).get(s['target'])==1 and state.get('count')==1,label+': target missing or ambiguous')
        require(row.get('candidateInteractive') is True and bool(row.get('automationId')),label+': target not a usable interactive candidate')
        require(state.get('enabledVisibleCount')==1,label+': target not enabled and visible in snapshot')
        require(row.get('automationId') not in page.get('ambiguousAutomationIds',[]),label+': ambiguous AutomationId')
        require(s['demonstration']=={'action':'highlight_then_click','durationMs':3500},label+': unsupported demonstration')
        require(s['verification']=={'mode':'manual'},label+': unsupported verification')
        if row.get('meaningVerified') is not True: warnings.append(label+': target meaning requires human confirmation')
    warnings.append('Static validation only. App/version, current page, unique live target, focus and permissions must be checked before execution.')
    return errors,warnings

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('lesson');p.add_argument('passport');p.add_argument('--policy');p.add_argument('--visits');a=p.parse_args()
    try: errors,warnings=validate(load(a.lesson),load(a.passport),policy=load(a.policy) if a.policy else None,visits=load(a.visits) if a.visits else None)
    except (OSError,ValueError,TypeError,AttributeError,RecursionError) as e: print('INVALID INPUT:',type(e).__name__);return 2
    for w in warnings: print('WARNING:',w)
    for e in errors: print('ERROR:',e)
    print('FAIL' if errors else 'PASS (static only)');return 1 if errors else 0



def _or03_projection(lesson,passport,policy,visits):
    """Replay the existing exporter, then map only proven rows into Kit checks.

    This is consistency/integrity validation, never authenticity or live proof.
    Raw session/policy/reopen checks remain in the one existing exporter.
    """
    import tempfile,copy
    from object_repository.data import dump
    from object_repository.context_export import export_contexts
    if policy is None or visits is None:raise ValueError('OR03_EVIDENCE_REQUIRED')
    for value in visits:
        spec=policy['contexts'][value['contextId']]
        if value['snapshot']['windows'][0]['elements'][0]['className']!=spec['rootClass']:
            raise ValueError('CONTEXT_ROOT_CLASS_MISMATCH')
    with tempfile.TemporaryDirectory() as tmp:
        out=pathlib.Path(tmp)/'replayed'
        export_contexts(visits,policy,out,reviewed=True)
        expected=load(out/'passport.json')
    supplied=dict(passport);supplied.pop('dataOrigin',None)
    if dump(supplied)!=dump(expected):raise ValueError('OR03_EVIDENCE_MISMATCH')
    if lesson['application']!=passport['application']['id'] or lesson['applicationVersion']!=passport['application']['version']:
        raise ValueError('APPLICATION_VERSION_MISMATCH')
    def usable(key,context,display=False):
        row=passport['objects'][key];loc=row['locator']
        if (row['context']!=context or not row['uniqueAcrossVisits'] or row['uniqueness']!='unique'
                or not row['repeatStable'] or not row['locatorCandidate'] or row['label']['status'] not in ('not_requested','approved')
                or not loc['automationId'] or any(states!=[{'enabled':True,'visible':True}] for states in row['states'].values())):
            raise ValueError('OR03_TARGET_UNUSABLE')
        if display:
            if row['type']!='Text' or loc['automationId']!='CalculatorResults':raise ValueError('RESULT_LOCATOR_UNSUPPORTED')
        elif row['type']!='Button' or row['patterns']['Invoke']['available'] is not True:
            raise ValueError('OR03_ACTION_UNSUPPORTED')
        return row
    projected={'schemaVersion':'0.1','pages':{},'catalog':{}}
    legacy=copy.deepcopy(lesson)
    legacy={k:legacy[k] for k in ('schemaVersion','application','applicationVersion','language','title','steps')}
    legacy['schemaVersion']='0.1'
    for index,item in enumerate(lesson['steps']):
        context,key=item['page'],item['target'];row=usable(key,context)
        pages=[context+'__visit1',context+'__visit2']
        ambiguous=set().union(*(set(passport['pages'][p]['ambiguousAutomationIds']) for p in pages))
        page=projected['pages'].setdefault(context,{'elements':{},'ambiguousAutomationIds':sorted(ambiguous)})
        page['elements'][key]=1
        catalog=copy.deepcopy(passport['catalog'][row['legacyStructuralKey']])
        catalog['pages']={context:{'count':1,'enabledVisibleCount':1}}
        projected['catalog'][key]=catalog
        legacy['steps'][index]={k:item[k] for k in ('id','page','target','explanation','demonstration','practice','reset','verification')}
        # Kit checks structural/action eligibility; typed result semantics are separately validated.
        legacy['steps'][index]['verification']={'mode':'manual'}
        if lesson['schemaVersion']=='0.2' and item['result_check']['type']=='calculator_display_equals':
            usable(item['result_check']['target'],context,display=True)
    return legacy,projected


def validate(lesson,passport,*,policy=None,visits=None,evidence=None):
    """Existing Kit API, additive OR0.3 support with explicit evidence bundle."""
    try:
        from calculator_tutor.portable import bounded,validate_profile
        bounded([lesson,passport,policy,visits])
        if passport.get('schemaVersion')=='0.3':
            if lesson.get('schemaVersion')=='0.2':validate_profile(lesson,passport,policy,visits,evidence)
            elif lesson.get('schemaVersion')!='0.1':raise ValueError('UNSUPPORTED_LESSON')
            projected_lesson,projected_passport=_or03_projection(lesson,passport,policy,visits)
            errors,warnings=_validate_legacy(projected_lesson,projected_passport)
            return errors,warnings+['OR03_STATIC_EVIDENCE_NOT_LIVE; manual is not automatic verification']
        # Keep valid legacy calls; reject bool-as-count and malformed nested legacy data.
        for item in lesson.get('steps',[]):
            page=passport.get('pages',{}).get(item.get('page'),{})
            if any(type(count) is not int for count in page.get('elements',{}).values()):
                raise ValueError('INVALID_LEGACY_COUNT')
            row=passport.get('catalog',{}).get(item.get('target'),{})
            for state in row.get('pages',{}).values():
                if any(type(state.get(k)) is not int for k in ('count','enabledVisibleCount')):
                    raise ValueError('INVALID_LEGACY_COUNT')
        return _validate_legacy(lesson,passport)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError,OSError):
        return ['INVALID_LESSON_OR_EVIDENCE'],[]


if __name__=='__main__': sys.exit(main())
