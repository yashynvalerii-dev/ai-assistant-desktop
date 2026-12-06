"""Offline WinApp CLI passport prototype. Python 3.10+, standard library only."""
import argparse, collections, hashlib, json, pathlib, zipfile

TYPES = {'Button','CheckBox','RadioButton','MenuItem','ComboBox','Edit','Slider','TabItem','ListItem','TreeItem','Spinner','Hyperlink','SplitButton'}

def build(sources):
    catalog = {}; pages = {}; total = 0
    for page, data in sorted(sources.items()):
        counts = collections.Counter(); refs = collections.Counter(); truncated = 0
        def visit(n, ancestors):
            nonlocal total, truncated
            total += 1
            typ = n.get('type','Unknown'); aid = n.get('automationId',''); cls = n.get('className','')
            # Never export observed names, values, titles, handles or coordinates.
            signature = [typ, aid, cls, ancestors]
            key = hashlib.sha256(json.dumps(signature,ensure_ascii=False).encode()).hexdigest()[:24]
            row = catalog.setdefault(key, {'type':typ,'automationId':aid,'className':cls,'ancestorPath':ancestors,'pages':{},'candidateInteractive':typ in TYPES,'meaningVerified':False})
            state = row['pages'].setdefault(page, {'count':0,'enabledVisibleCount':0})
            state['count'] += 1
            if n.get('isEnabled') is True and n.get('isOffscreen') is False: state['enabledVisibleCount'] += 1
            counts[typ] += 1; refs[key] += 1
            truncated += bool(n.get('childrenHidden'))
            for child in n.get('children',[]): visit(child, ancestors+[[typ,aid,cls]])
        for window in data['windows']:
            for node in window['elements']: visit(node,[])
        ids=collections.Counter()
        for k,c in refs.items():
            if catalog[k]['automationId']: ids[catalog[k]['automationId']]+=c
        pages[page]={'observations':sum(counts.values()),'types':dict(counts),'hiddenBranches':truncated,'elements':dict(refs),'ambiguousAutomationIds':sorted(k for k,v in ids.items() if v>1)}
    return {'schemaVersion':'0.1','source':'WinApp CLI UIA snapshots','privacy':'Names, values, window titles, handles and coordinates omitted. Review identifiers and classes before sharing.','limitations':'Structural groups are not proven identities. Page labels come from filenames. Reinspect live and require unique target before action.','observations':total,'structuralGroups':len(catalog),'pages':pages,'catalog':catalog}

def load(path):
    result={}
    def add(name, raw):
        if not name.endswith('-full.json'): return
        if len(raw)>20_000_000: raise ValueError('Snapshot too large')
        page=pathlib.PurePosixPath(name).name[:-10]
        if page in result: raise ValueError('Duplicate page: '+page)
        result[page]=json.loads(raw.decode('utf-8-sig'))
    if path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.filename.endswith('-full.json'):
                    if info.file_size>20_000_000: raise ValueError('Snapshot too large')
                    add(info.filename,z.read(info))
    elif path.is_dir():
        for p in sorted(path.glob('*-full.json')): add(p.name,p.read_bytes())
    else: raise ValueError('Expected ZIP or snapshot directory')
    if not result: raise ValueError('No *-full.json snapshots found')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source',type=pathlib.Path); p.add_argument('--out',type=pathlib.Path,required=True); p.add_argument('--page'); a=p.parse_args()
    sources=load(a.source)
    if a.page:
        if a.page not in sources: p.error('Unknown page: '+a.page)
        sources={a.page:sources[a.page]}
    d=build(sources); a.out.mkdir(parents=True,exist_ok=False)
    (a.out/'passport.json').write_text(json.dumps(d,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    lines=['# UI passport summary','',d['limitations'],d['privacy'],'',f"Observations: {d['observations']}; structural groups: {d['structuralGroups']}"]
    for page,s in d['pages'].items():
        lines += ['',f'## {page}',f"Observations: {s['observations']}; hidden branches: {s['hiddenBranches']}; ambiguous IDs: {len(s['ambiguousAutomationIds'])}"]
        for k,c in s['elements'].items():
            r=d['catalog'][k]
            if r['candidateInteractive']:
                lines.append(f"- {k} | {r['type']} | {r['automationId'] or '(no ID)'} | {r['className']} | count={c}")
    (a.out/'ai_reference.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(f"{d['observations']} observations -> {d['structuralGroups']} structural groups; {len(sources)} pages")
if __name__=='__main__': main()
