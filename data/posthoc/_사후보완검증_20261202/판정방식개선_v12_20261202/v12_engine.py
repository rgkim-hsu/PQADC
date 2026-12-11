# -*- coding: utf-8 -*-
"""규칙 판정 방식 개선(M1~M4)의 판정기. protocol_v12.py와 attest_v12.json을 읽는다. 규칙 파일(v1.0)은 고치지 않는다."""
import re, json, copy, os
HERE = os.path.dirname(os.path.abspath(__file__))
from protocol_v12 import NEG

SENT = re.compile(r"(?<=[.!?。])\s+|\n+|<br>|\|")
def sentences(t): return [s for s in SENT.split(t) if s and s.strip()]
def units(t): return [p for p in re.split(r"\n(?=#{2,4}\s)", t) if p.strip()]
def isascii(p): return all(ord(c) < 128 for c in p)

class Matcher:
    def __init__(self, boundary): self.b = boundary; self.cache = {}
    def has(self, text, p):
        tl = text.lower(); pl = p.lower()
        if self.b and isascii(p):
            rx = self.cache.get(pl)
            if rx is None: rx = self.cache[pl] = re.compile(r'(?<![a-z])' + re.escape(pl) + r'(?![a-z])')
            return rx.search(tl) is not None
        return pl in tl
    def any(self, text, ps): return any(self.has(text, p) for p in ps)
    def all(self, text, ps): return all(self.has(text, p) for p in ps)

def load_dict():
    a = json.load(open(os.path.join(HERE, 'attest_v12.json'), encoding='utf-8'))
    out = {}
    for k, v in a.items():
        for c, n, ok in v:
            if ok: out.setdefault(k, []).append(c)
    return out

def expand_rules(rules, D, full):
    """M4: 채택된 동의 표현을 규칙 사본에 더한다. 반환: (규칙 사본, 존재 규칙의 확장 require)"""
    R = copy.deepcopy(rules); ext_req = {}
    for r in R:
        rid = r['id']
        if r['type'] == 'existence':
            ext_req[rid] = D.get(rid + '.require', [])
            if full: r['trigger'] = list(r.get('trigger', [])) + D.get(rid + '.trigger', [])
        if r['type'] == 'relation':
            r['allowed_relations'] = list(r['allowed_relations']) + D.get(rid + '.allowed_relations', [])
            if full:
                r['subject'] = list(r['subject']) + D.get(rid + '.subject', [])
                r['object'] = list(r['object']) + D.get(rid + '.object', [])
        if r['type'] == 'constraint' and full:
            combos = []
            for combo in r.get('forbid_all', []):
                alts = [[t] + D.get('C.forbid:' + t, []) for t in combo]
                combos.append(alts)  # 어휘마다 대안 목록
            r['forbid_alt'] = combos
    return R, ext_req

def eval_rule(r, text, M, stage, ext_req):
    """stage: dict(m1,m2,m3,m4) 불리언. 반환 (applicable, passed)"""
    t = r['type']
    if t == 'existence':
        trig = r.get('trigger')
        if trig and not M.any(text, trig): return False, True
        if M.any(text, r.get('require', [])): return True, True
        ext = ext_req.get(r['id'], []) if stage['m4'] else []
        if not ext: return True, False
        tu = [u for u in units(text) if M.any(u, trig or [])] if trig else [text]
        return True, bool(tu) and all(M.any(u, list(r['require']) + ext) for u in tu)
    if t == 'relation':
        S, O = r['subject'], r['object']
        if stage['m2']:
            if not any(M.any(s, S) and M.any(s, O) for s in sentences(text)): return False, True
        else:
            if not (M.any(text, S) and M.any(text, O)): return False, True
        return True, M.any(text, r['allowed_relations'])
    if t == 'constraint':
        trig = r.get('trigger')
        if trig and not M.any(text, trig): return False, True
        combos = r.get('forbid_alt') or [[[w] for w in c] for c in r.get('forbid_all', [])]
        scopes = sentences(text) if stage['m2'] else [text]
        for alts in combos:
            for s in scopes:
                if all(M.any(s, a) for a in alts):
                    if stage['m3'] and any(n in (' ' + s.lower() + ' ') for n in NEG): continue
                    return True, False
        return True, True
    return False, True

STAGES = {
 'v1.0':    dict(m1=False, m2=False, m3=False, m4=False, full=False),
 'M1':      dict(m1=True,  m2=False, m3=False, m4=False, full=False),
 'M1+M2':   dict(m1=True,  m2=True,  m3=False, m4=False, full=False),
 'M1~M3':   dict(m1=True,  m2=True,  m3=True,  m4=False, full=False),
 'M1~M4a':  dict(m1=True,  m2=True,  m3=True,  m4=True,  full=False),
 'M1~M4b':  dict(m1=True,  m2=True,  m3=True,  m4=True,  full=True),
}

class Engine:
    def __init__(self, rules, stage_name):
        st = STAGES[stage_name]; self.st = st; self.M = Matcher(st['m1'])
        D = load_dict()
        if st['m4']: self.rules, self.ext = expand_rules(rules, D, st['full'])
        else: self.rules, self.ext = rules, {}
    def doc(self, text):
        n_app = n_ok = 0; viol = []; hard = False
        for r in self.rules:
            a, p = eval_rule(r, text, self.M, self.st, self.ext)
            if not a: continue
            n_app += 1
            if p: n_ok += 1
            else:
                viol.append(r['id']); hard |= r['severity'] == 'hard'
        return dict(C=round(n_ok / n_app, 4) if n_app else 1.0, hard=hard, viol=viol)
