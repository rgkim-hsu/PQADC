import json, re, glob, rdflib, collections, sys
import pandas as pd
import sys; sys.path.insert(0,'/root/onto2'); from protocol_v1 import TERMS, RELATIONS
ONTOLOGIES=[('SAREF4AGRI V1.1.2',['/root/onto/s4agri_112.ttl']),('ISO30141 시안',['/root/v12/iso30141_arch_ext_draft_v1.ttl']),('SAREF4AGRI V1.1.2 + ISO30141 시안',['/root/onto/s4agri_112.ttl','/root/v12/iso30141_arch_ext_draft_v1.ttl'])]
norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())
Q = '''PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?x ?t ?l WHERE { ?x a ?t . OPTIONAL { { ?x rdfs:label ?l } UNION { ?x skos:prefLabel ?l } } FILTER(isIRI(?x)) }'''
PROP = ('ObjectProperty', 'DatatypeProperty', '#Property')
ENT = ('#Class', 'NamedIndividual', 'Concept')
def load(files):
    if files == 'AIM': files = sorted(glob.glob('../onto/dl/DEMETER_AIM_*.ttl'))
    g = rdflib.Graph()
    for f in files: g.parse(f, format='turtle')
    return g, len(files)
def index(g):
    props, ents = {}, {}
    for x, t, l in g.query(Q):
        t = str(t); u = str(x); names = {re.split(r'[#/]', u)[-1]}
        if l is not None and getattr(l, 'language', None) in (None, 'en'): names.add(str(l))
        tgt = props if t.endswith(PROP) else ents if t.endswith(ENT) else None
        if tgt is None: continue
        for n in names: tgt.setdefault(norm(n), set()).add(u)
    return props, ents
def match(idx, strict, ext, level):
    hit = set()
    for s in strict: hit |= idx.get(norm(s), set())
    if level == 'B':
        for s in strict + ext:
            n = norm(s); hit |= idx.get(n, set())
            if len(n) >= 4:
                for k, v in idx.items():
                    if n in k: hit |= v
    return sorted(hit)
rows = json.load(open(sys.argv[1], encoding='utf-8'))
out = []; detail = {}
for name, files in ONTOLOGIES:
    g, nf = load(files); props, ents = index(g)
    d = {'triples': len(g), 'files': nf, 'terms': {}, 'relations': {}}
    for lv in 'AB':
        tm = {t: match(ents, s, e, lv) for t, (s, e) in TERMS.items()}
        rm = {r: match(props, s, e, lv) for r, (s, e) in RELATIONS.items()}
        d['terms'][lv] = {t: [u.split('/')[-1].split('#')[-1] for u in v] for t, v in tm.items()}; d['relations'][lv] = {r: [u.split('/')[-1].split('#')[-1] for u in v] for r, v in rm.items()}
        for mode in ('base', 'ascii'):
            for rid in ('R01', 'R02', 'R03', 'ALL'):
                sel = [x for x in rows if x['mode'] == mode and (rid == 'ALL' or x['rule'] == rid)]
                gr = sum(1 for x in sel if rm[x['rule']] and any(tm[t] for t in x['subject']) and any(tm[t] for t in x['object']))
                out.append({'ontology': name, 'level': lv, 'mode': mode, 'rule': rid, 'n': len(sel), 'grounded': gr, 'pct': round(100 * gr / len(sel), 1) if sel else None,
                            'terms_matched': sum(1 for v in tm.values() if v), 'relations_matched': sum(1 for v in rm.values() if v)})
    detail[name] = d
pd.DataFrame(out).to_csv('compare_result.csv', index=False, encoding='utf-8-sig'); json.dump(detail, open('compare_detail.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
df = pd.DataFrame(out); pd.set_option('display.width', 250)
for mode in ('ascii', 'base'):
    for lv in 'AB':
        p = df[(df['mode'] == mode) & (df.level == lv)].pivot(index='ontology', columns='rule', values='grounded')[['R01', 'R02', 'R03', 'ALL']]
        p['pct'] = (100 * p.ALL / df[(df['mode'] == mode) & (df.level == lv) & (df.rule == 'ALL')].n.iloc[0]).round(1)
        k = df[(df['mode'] == mode) & (df.level == lv) & (df.rule == 'ALL')].set_index('ontology')[['terms_matched', 'relations_matched']]
        print('\n', mode, lv, 'n', df[(df['mode'] == mode) & (df.rule != 'ALL') & (df.level == lv)].groupby('rule').n.first().to_dict()); print(p.join(k))
for name, d in detail.items():
    print('\n', name, d['triples'], 'A rel', d['relations']['A'], '| B rel', d['relations']['B'])
    print('  A terms', {t: v for t, v in d['terms']['A'].items() if v})
    print('  B extra', {t: v[:4] for t, v in d['terms']['B'].items() if v and not d['terms']['A'][t]})
