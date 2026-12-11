# -*- coding: utf-8 -*-
"""SPARQL 질의기(검증 쪽). 2026-11-23 작성. 표식: SPARQLRULECHECK

관계 규칙(R01~R03)이 쓰는 주체, 대상, 관계 어휘를 SAREF4AGRI V1.1.2 그래프에 SPARQL로 조회하여
온톨로지에 선언된 항목인지 확인하고, 문서별로 관계 규칙 판정의 온톨로지 근거를 기록한다.
규칙 판정(적용 여부, 통과 여부, C)은 기존 규칙 검증기의 결과를 그대로 쓰며 바꾸지 않는다.
OWL 추론기는 쓰지 않는다(rdflib의 SPARQL 질의만 사용).
"""
import json, time
import rdflib

NS = {'saref': 'https://saref.etsi.org/core/', 's4agri': 'https://saref.etsi.org/saref4agri/', 'ssn': 'http://www.w3.org/ns/ssn/',
      'sosa': 'http://www.w3.org/ns/sosa/', 'geo': 'http://www.opengis.net/ont/geosparql#', 'owl': 'http://www.w3.org/2002/07/owl#',
      'rdfs': 'http://www.w3.org/2000/01/rdf-schema#', 'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'}
PREFIX = ''.join('PREFIX %s: <%s>\n' % kv for kv in NS.items())

# 규칙 어휘 → 온톨로지 IRI 후보. 규칙 파일의 설명(measuresProperty 계열 등)과 온톨로지의 이름을 보고 고정한 표다.
# None은 대응 후보를 두지 않은 어휘다(온톨로지가 아니라 도메인 용어에서 온 것).
TERM_IRI = {
    '센서': 'saref:Sensor', 'sensor': 'saref:Sensor', '감지기': 'saref:Sensor',
    '액추에이터': 'saref:Actuator', 'actuator': 'saref:Actuator', '구동기': 'saref:Actuator',
    '밸브': 's4agri:WateringValve', '팬': None, '펌프': None, '개폐기': None,
    '게이트웨이': None, '제어기': None, '컨트롤러': None, '시스템': 'ssn:System',
    '온도': 'saref:Temperature', '습도': 'saref:Humidity', '토양 수분': 's4agri:SoilMoisture',
    '조도': None, 'CO2': None, '이산화탄소': None, 'pH': None, 'EC': None, '염도': None,
    '환기': None, '관수': 's4agri:WateringSystem', '급수': 's4agri:WateringSystem', '차광': None, '난방': None, '냉방': None,
    '모듈': None, '센서 노드': None, '통신부': None, '구성 요소': None, '서브시스템': None,
}
# 규칙이 본뜬 관계 속성(규칙 설명에 적힌 계열 이름)
RULE_RELATION = {'R01': 'saref:measuresProperty', 'R02': 'saref:controlsProperty', 'R03': 'saref:consistsOf'}
# 대상 어휘가 가져야 할 종류: R01, R02의 대상은 속성(saref:Property 계열)이어야 한다
EXPECT_OBJECT_PROPERTY_KIND = {'R01', 'R02'}

Q_TYPES = PREFIX + 'SELECT DISTINCT ?t WHERE { ?x a ?t . FILTER(isIRI(?t)) }'
Q_IS_PROPERTY_KIND = PREFIX + '''ASK { { ?x rdfs:subClassOf* saref:Property } UNION { ?x a ?c . ?c rdfs:subClassOf* saref:Property } }'''
Q_SUPER = PREFIX + 'SELECT DISTINCT ?s WHERE { ?x rdfs:subClassOf+ ?s . FILTER(isIRI(?s)) }'
Q_COMPOSITION = PREFIX + '''SELECT DISTINCT ?p WHERE { ?p a owl:ObjectProperty .
  FILTER(REGEX(STR(?p), "(contains|hasSubSystem|hosts|consistsOf|hasPart)$")) }'''


class SparqlRuleCheck:
    def __init__(self, ttl_path):
        self.g = rdflib.Graph(); self.g.parse(ttl_path, format='turtle')
        self.n_queries = 0; self._cache = {}

    def _iri(self, q):
        p, l = q.split(':', 1); return rdflib.URIRef(NS[p] + l)

    def _q(self, iri):
        s = str(iri)
        for p, b in NS.items():
            if s.startswith(b): return p + ':' + s[len(b):]
        return s

    def lookup(self, q):
        """IRI 하나를 SPARQL로 조회. 선언 여부, 종류, 상위 클래스, 속성 계열 여부를 돌려준다."""
        if q in self._cache: return self._cache[q]
        x = self._iri(q)
        types = sorted(self._q(r.t) for r in self.g.query(Q_TYPES, initBindings={'x': x})); self.n_queries += 1
        r = {'iri': q, 'declared': bool(types), 'types': types, 'supers': [], 'property_kind': False}
        if types:
            r['supers'] = sorted(self._q(s.s) for s in self.g.query(Q_SUPER, initBindings={'x': x})); self.n_queries += 1
            r['property_kind'] = bool(self.g.query(Q_IS_PROPERTY_KIND, initBindings={'x': x}).askAnswer); self.n_queries += 1
        self._cache[q] = r; return r

    def composition_properties(self):
        self.n_queries += 1
        return sorted(self._q(r.p) for r in self.g.query(Q_COMPOSITION))

    def rule_report(self, rules):
        """규칙 수준: 관계 규칙의 어휘가 온톨로지에 선언되어 있는지."""
        out = []
        for r in rules:
            if r.get('type') != 'relation': continue
            rel = self.lookup(RULE_RELATION[r['id']])
            row = {'id': r['id'], 'relation': rel, 'subject': [], 'object': []}
            for role in ('subject', 'object'):
                for t in r.get(role, []):
                    q = TERM_IRI.get(t)
                    lk = self.lookup(q) if q else None
                    ok = bool(lk and lk['declared'])
                    kind_ok = ok and (role != 'object' or r['id'] not in EXPECT_OBJECT_PROPERTY_KIND or lk['property_kind'])
                    row[role].append({'term': t, 'iri': q, 'declared': ok, 'kind_ok': bool(kind_ok)})
            if not rel['declared']:
                row['alternatives'] = self.composition_properties()
            out.append(row)
        return out

    def document_report(self, text, rules):
        """문서 수준: 적용된 관계 규칙마다, 문서에서 실제로 잡힌 어휘의 온톨로지 근거."""
        t = text.lower(); res = []
        for r in rules:
            if r.get('type') != 'relation': continue
            ms = [x for x in r.get('subject', []) if x.lower() in t]
            mo = [x for x in r.get('object', []) if x.lower() in t]
            if not (ms and mo): continue
            mr = [x for x in r.get('allowed_relations', []) if x.lower() in t]
            def g(terms, role):
                o = []
                for x in terms:
                    q = TERM_IRI.get(x); lk = self.lookup(q) if q else None
                    ok = bool(lk and lk['declared'])
                    if ok and role == 'object' and r['id'] in EXPECT_OBJECT_PROPERTY_KIND and not lk['property_kind']: ok = False
                    o.append({'term': x, 'iri': q, 'grounded': ok})
                return o
            gs, go = g(ms, 'subject'), g(mo, 'object'); rel = self.lookup(RULE_RELATION[r['id']])
            res.append({'id': r['id'], 'passed': bool(mr), 'subject': gs, 'object': go, 'relation_iri': rel['iri'], 'relation_declared': rel['declared'],
                        'grounded': bool(rel['declared'] and any(x['grounded'] for x in gs) and any(x['grounded'] for x in go))})
        return res


def _main():
    import argparse, sys, csv, glob, os, hashlib
    import yaml
    ap = argparse.ArgumentParser()
    ap.add_argument('--ttl', required=True); ap.add_argument('--rules', required=True)
    ap.add_argument('--inputs', nargs='*', default=[], help='*.md 폴더(여러 개)'); ap.add_argument('--out', required=True)
    a = ap.parse_args()
    rules = yaml.safe_load(open(a.rules, encoding='utf-8'))['rules']
    t0 = time.perf_counter(); c = SparqlRuleCheck(a.ttl); load_ms = (time.perf_counter() - t0) * 1000
    os.makedirs(a.out, exist_ok=True)
    rr = c.rule_report(rules)
    json.dump({'ttl_sha256': hashlib.sha256(open(a.ttl, 'rb').read()).hexdigest(), 'rules_sha256': hashlib.sha256(open(a.rules, 'rb').read()).hexdigest(),
               'triples': len(c.g), 'load_ms': round(load_ms, 1), 'rules': rr}, open(os.path.join(a.out, 'rule_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    rows = []; times = []
    for d in a.inputs:
        for f in sorted(glob.glob(os.path.join(d, '*.md'))):
            text = open(f, encoding='utf-8').read()
            c._cache.clear(); t1 = time.perf_counter(); dr = c.document_report(text, rules); ms = (time.perf_counter() - t1) * 1000; times.append(ms)
            for x in dr:
                rows.append({'folder': os.path.basename(os.path.dirname(d.rstrip('\\/'))) or d, 'file': os.path.basename(f), 'rule': x['id'], 'passed': int(x['passed']),
                             'relation_declared': int(x['relation_declared']), 'grounded': int(x['grounded']),
                             'subject_terms': ' '.join(s['term'] for s in x['subject']), 'subject_grounded': sum(s['grounded'] for s in x['subject']),
                             'object_terms': '|'.join(s['term'] for s in x['object']), 'object_grounded': sum(s['grounded'] for s in x['object']), 'ms': round(ms, 2)})
            if not dr: rows.append({'folder': os.path.basename(os.path.dirname(d.rstrip('\\/'))) or d, 'file': os.path.basename(f), 'rule': '', 'ms': round(ms, 2)})
    if rows:
        fields = ['folder', 'file', 'rule', 'passed', 'relation_declared', 'grounded', 'subject_terms', 'subject_grounded', 'object_terms', 'object_grounded', 'ms']
        with open(os.path.join(a.out, 'document_report.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(rows)
    print('rules', len(rr), 'docs', len(times), 'load_ms %.1f' % load_ms, 'doc_ms mean %.2f max %.2f' % ((sum(times) / len(times), max(times)) if times else (0, 0)), 'queries', c.n_queries)
    for r in rr:
        print(r['id'], r['relation']['iri'], 'declared' if r['relation']['declared'] else 'NOT declared', r.get('alternatives', ''),
              '| subject', sum(x['declared'] for x in r['subject']), '/', len(r['subject']), '| object', sum(x['kind_ok'] for x in r['object']), '/', len(r['object']))


if __name__ == '__main__':
    _main()
