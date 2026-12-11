# -*- coding: utf-8 -*-
"""SAREF4AGRI 구조 검색(SPARQL) 모듈. 2026-11-22 작성.

논문 제3장 제5절 2항의 '구조적 검색 계층'을 구현한 것이다. 입력 문서의 보조 텍스트에서 도메인 개체를
어휘 사전으로 인식하고, 인식한 개체의 클래스에 대해 SAREF4AGRI V1.1.2 그래프에 SPARQL을 질의하여
상위 개념, 속성 제약(owl:Restriction), 정의역과 치역 관계를 얻어 프롬프트의 제약 섹션 텍스트로 만든다.
OWL 추론기는 쓰지 않는다(rdflib의 SPARQL 질의만 사용).
"""
import re, json, hashlib, os
import rdflib

NS = {'saref': 'https://saref.etsi.org/core/', 's4agri': 'https://saref.etsi.org/saref4agri/', 'ssn': 'http://www.w3.org/ns/ssn/',
      'sosa': 'http://www.w3.org/ns/sosa/', 'geo': 'http://www.opengis.net/ont/geosparql#', 'owl': 'http://www.w3.org/2002/07/owl#',
      'rdfs': 'http://www.w3.org/2000/01/rdf-schema#', 'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'}
PREFIX = ''.join('PREFIX %s: <%s>\n' % kv for kv in NS.items())

# 개체 인식 사전: 문서에 나타나는 표현 → SAREF4AGRI/SAREF 클래스. 온톨로지의 클래스 목록을 보고 작성(문서 내용과 무관하게 고정).
LEXICON = [
    ('saref:Sensor', ['센서', '센싱', '감지기', 'sensor']),
    ('saref:Actuator', ['액추에이터', '구동기', '개폐기', '환기팬', '펌프', 'actuator']),
    ('saref:Device', ['장치', '디바이스', '기기', '장비', '단말', '컨트롤러', '제어기', '게이트웨이', 'device']),
    ('s4agri:WateringSystem', ['관수', '급수', '관개', '양액', '스프링클러', 'irrigation']),
    ('s4agri:WateringValve', ['밸브', 'valve']),
    ('saref:Temperature', ['온도', 'temperature']),
    ('saref:Humidity', ['습도', 'humidity']),
    ('s4agri:Thermometer', ['온도 센서', '온도센서', '온도계']),
    ('s4agri:SoilTensiometer', ['토양 수분', '토양수분', '수분 센서']),
    ('s4agri:Soil', ['토양', '토질', '배지']),
    ('s4agri:Crop', ['작물', '식물', '재배', '생육', '과채', '엽채', 'crop']),
    ('s4agri:Parcel', ['구획', '필지', '포장', '노지', '재배 구역', '재배구역']),
    ('s4agri:Farm', ['농장', '스마트팜', '농가', '농업', 'farm']),
    ('s4agri:Building', ['온실', '축사', '하우스', '재배사', '식물공장']),
    ('s4agri:Animal', ['가축', '축산', '돼지', '양돈', '한우', '젖소', '닭', '양계']),
    ('s4agri:WeatherStation', ['기상', '날씨', '기후', '외부 환경']),
    ('s4agri:Pluviometer', ['강우', '우량', '강수']),
    ('s4agri:WeightSensor', ['무게', '중량', '체중']),
    ('s4agri:MilkingSensor', ['착유']),
    ('s4agri:Yield', ['수확', '생산량', '수확량', '출하']),
    ('s4agri:Intake', ['사료', '급이', '급여', '섭취']),
    ('saref:Measurement', ['측정', '계측', '모니터링', '수집 데이터', '데이터 수집']),
    ('saref:Command', ['명령', '제어 명령', '원격 제어', '자동 제어', '제어']),
    ('saref:State', ['상태', '가동', '온오프', 'on/off']),
    ('s4agri:Farmer', ['농업인', '농민', '재배자', '농장주']),
    ('sosa:Platform', ['플랫폼', 'platform']),
]
KO = {'saref:Sensor': '센서', 'saref:Actuator': '액추에이터', 'saref:Device': '장치', 's4agri:WateringSystem': '관수 시스템', 's4agri:WateringValve': '관수 밸브',
      'saref:Temperature': '온도', 'saref:Humidity': '습도', 's4agri:Thermometer': '온도계', 's4agri:SoilTensiometer': '토양 수분 센서', 's4agri:Soil': '토양',
      's4agri:Crop': '작물', 's4agri:Parcel': '구획', 's4agri:Farm': '농장', 's4agri:Building': '건물(온실, 축사)', 's4agri:Animal': '가축',
      's4agri:WeatherStation': '기상 관측 장치', 's4agri:Pluviometer': '우량계', 's4agri:WeightSensor': '중량 센서', 's4agri:MilkingSensor': '착유 센서',
      's4agri:Yield': '수확량', 's4agri:Intake': '섭취량', 'saref:Measurement': '측정값', 'saref:Command': '명령', 'saref:State': '상태',
      's4agri:Farmer': '농업인', 'sosa:Platform': '플랫폼', 'ssn:System': '시스템', 'saref:Property': '속성', 'saref:FeatureOfInterest': '관심 대상',
      'saref:Function': '기능', 'saref:UnitOfMeasure': '측정 단위', 'geo:Feature': '공간 객체', 's4agri:Deployment': '배치', 's4agri:AnimalGroup': '가축 무리',
      's4agri:BuildingSpace': '건물 공간', 'saref:Task': '작업', 'saref:Time': '시간'}

Q_SUPER = PREFIX + 'SELECT DISTINCT ?s WHERE { ?c rdfs:subClassOf ?s . FILTER(isIRI(?s)) }'
Q_RESTR = PREFIX + '''SELECT DISTINCT ?on ?p ?kind ?v WHERE {
  ?c rdfs:subClassOf* ?on . ?on rdfs:subClassOf ?r . ?r a owl:Restriction ; owl:onProperty ?p .
  { ?r owl:someValuesFrom ?v . BIND("some" AS ?kind) } UNION { ?r owl:allValuesFrom ?v . BIND("only" AS ?kind) }
  UNION { ?r owl:onClass ?v . BIND("card" AS ?kind) } FILTER(isIRI(?v)) }'''
Q_DOMAIN = PREFIX + 'SELECT DISTINCT ?p ?o WHERE { ?p rdfs:domain ?c . OPTIONAL { ?p rdfs:range ?o } }'
Q_RANGE = PREFIX + 'SELECT DISTINCT ?p ?d WHERE { ?p rdfs:range ?c . OPTIONAL { ?p rdfs:domain ?d } }'
Q_COMMENT = PREFIX + 'SELECT ?m WHERE { ?c rdfs:comment ?m } LIMIT 1'


class StructureSearch:
    def __init__(self, ttl_path):
        self.path = ttl_path
        self.sha256 = hashlib.sha256(open(ttl_path, 'rb').read()).hexdigest()
        self.g = rdflib.Graph(); self.g.parse(ttl_path, format='turtle')
        self.n_queries = 0

    def _iri(self, q):
        p, l = q.split(':'); return rdflib.URIRef(NS[p] + l)

    def _q(self, iri):
        s = str(iri)
        for p, b in NS.items():
            if s.startswith(b) and p not in ('owl', 'rdfs', 'rdf'): return p + ':' + s[len(b):]
        return re.split(r'[#/]', s)[-1]

    def _name(self, q, josa=''):
        ko = KO.get(q); base = ko if ko else q.split(':')[-1]
        if josa:
            last = re.sub(r'\(.*?\)', '', base).strip()[-1]
            if '가' <= last <= '힣': bat = (ord(last) - 0xAC00) % 28 != 0
            else: bat = last.lower() in 'lmnr'
            pair = {'는': ('은', '는'), '를': ('을', '를'), '와': ('과', '와'), '이다': ('이다', '이다')}[josa]
            j = pair[0] if bat else pair[1]
        else: j = ''
        return ('%s(%s)%s' % (ko, q, j)) if ko else (q + j)

    def recognize(self, text):
        """보조 텍스트에서 개체를 인식한다. 반환: [(클래스, [일치한 표현])], 사전 순서 유지."""
        low = text.lower(); out = []
        for cls, terms in LEXICON:
            hit = [t for t in terms if t.lower() in low]
            if hit: out.append((cls, hit))
        return out

    def query(self, cls):
        """한 클래스에 대한 SPARQL 질의 4종. 반환: 사실 목록(중복 제거, 결정적 순서)."""
        c = self._iri(cls); b = {'c': c}; facts = []
        rs = sorted((self._q(r.on), self._q(r.p), str(r.kind), self._q(r.v)) for r in self.g.query(Q_RESTR, initBindings=b)); self.n_queries += 1
        for on, p, kind, v in rs: facts.append((kind, on, p, v))
        sup = sorted(self._q(r.s) for r in self.g.query(Q_SUPER, initBindings=b)); self.n_queries += 1
        for s in sup: facts.append(('sub', cls, 'subClassOf', s))
        ds = sorted((self._q(r.p), self._q(r.o) if r.o is not None else '') for r in self.g.query(Q_DOMAIN, initBindings=b)); self.n_queries += 1
        for p, o in ds: facts.append(('domain', cls, p, o))
        rg = sorted((self._q(r.p), self._q(r.d) if r.d is not None else '') for r in self.g.query(Q_RANGE, initBindings=b)); self.n_queries += 1
        for p, d in rg: facts.append(('range', d, p, cls))
        skip = ('geo:', 'wgs84', 'SpatialObject', 'Point', 'Geometry', 'TemporalEntity', 'time:', 'TAXRANK', 'dateTime', 'XMLSchema', 'Literal')
        facts = [f for f in facts if not any(k in x for x in f[1:] for k in skip) and f[2] not in ('location',)]
        return facts

    def render(self, fact):
        kind, s, p, o = fact
        if kind == 'sub': return '%s %s의 하위 개념이다.' % (self._name(s, '는'), self._name(o))
        if kind == 'some': return '%s %s 관계로 %s 연결되어야 한다.' % (self._name(s, '는'), p, self._name(o, '와'))
        if kind == 'only': return '%s의 %s 관계는 %s만을 대상으로 한다.' % (self._name(s), p, self._name(o))
        if kind == 'card': return '%s %s 관계로 %s 정해진 개수만큼 가진다.' % (self._name(s, '는'), p, self._name(o, '를'))
        if kind == 'domain': return '%s 관계의 주체는 %s%s이다.' % (p, self._name(s), ('이고 대상은 ' + self._name(o)) if o else '')
        if kind == 'range': return '%s 관계의 대상은 %s%s이다.' % (p, self._name(o), ('이고 주체는 ' + self._name(s)) if s else '')
        return ''

    def search(self, text, max_lines=24):
        """문서 보조 텍스트 → 제약 섹션. 반환: dict(entities, facts, lines, section)."""
        ents = self.recognize(text); seen = set(); lines = []; facts_all = []
        per = {}
        for cls, hit in ents:
            fs = self.query(cls); per[cls] = fs
        # 개체를 한 바퀴씩 돌며 한 줄씩 채워 특정 개체가 줄 수를 독점하지 않게 한다(결정적).
        idx = {c: 0 for c in per}; progressed = True
        while progressed and len(lines) < max_lines:
            progressed = False
            for cls, _ in ents:
                fs = per[cls]
                while idx[cls] < len(fs):
                    f = fs[idx[cls]]; idx[cls] += 1
                    key = f[1:] if f[0] in ('sub', 'some', 'only', 'card') else f
                    if key in seen: continue
                    seen.add(key); facts_all.append(f); lines.append(self.render(f)); progressed = True; break
                if len(lines) >= max_lines: break
        section = ''
        if lines:
            section = ('[도메인 제약: SAREF4AGRI V1.1.2 구조 검색 결과]\n'
                       '아래는 표준 온톨로지에서 조회한 개념과 관계이다. 설계 결정은 이 관계와 어긋나지 않게 기술한다.\n'
                       + '\n'.join('- ' + l for l in lines))
        return {'entities': [[c, h] for c, h in ents], 'n_facts_total': sum(len(v) for v in per.values()), 'facts': facts_all, 'lines': lines, 'section': section}


if __name__ == '__main__':
    import sys
    ss = StructureSearch(sys.argv[1]); r = ss.search(open(sys.argv[2], encoding='utf-8').read() if len(sys.argv) > 2 else '온실의 온도 센서와 관수 밸브를 제어한다')
    print(json.dumps({k: v for k, v in r.items() if k != 'facts'}, ensure_ascii=False, indent=1)); print('queries', ss.n_queries, 'sha256', ss.sha256[:16])
