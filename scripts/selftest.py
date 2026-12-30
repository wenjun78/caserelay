"""Reproducible local checks for the FireDrill X training package. No third-party dependencies."""
import io
import itertools
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path
import drill
import radar

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / 'references'
ASOF = date(2025, 6, 30)
HEADER = 'date,feed,country,category,count,state\n'
KEYS = [('R1',1,'yes',3,'B'),('R2',2,'no',2,'C'),('P1',2,'yes',3,'B'),('P2',3,'no',1,'BC'),
        ('C1',2,'yes',1,'B'),('C2',1,'no',3,'BC'),('S1',2,'yes',3,'C'),('S2',3,'no',1,'C')]


def verify(condition, message):
    if not condition:
        raise AssertionError(message)


def scores():
    tested = 0
    verify(set(x[0] for x in KEYS)==set(drill.IDS),'Check case inventory')
    for code, cause, prediction, action, decisive in KEYS:
        verify(drill.opening(code)==drill.opening(code[0]+'1'), 'Paired openings differ')
        for n in range(3):
            for letters in itertools.combinations('ABCD', n):
                for why, guess, fix in itertools.product(range(4), ('yes','no','skip'),range(4)):
                    answer = drill.grade(code, 'ABCD',''.join(letters) or '-',why,guess,fix)
                    wanted = 15*sum(x in 'ABC' for x in letters)
                    if why==cause and set(letters)&set(decisive):
                        wanted += 25
                    wanted += 25*(guess==prediction)+20*(fix==action)
                    verify(answer['total']==wanted==sum(answer['points'].values()), code)
                    tested+=1
        for cite in ['B','AA','ABC','X']:
            try:
                drill.grade(code,'A',cite,cause,prediction,action)
            except ValueError:
                continue
            raise AssertionError('Invalid citation accepted')
    return tested


def detect():
    with (REF/'radar-example.csv').open(encoding='utf-8') as f:
        result=radar.report(f,ASOF)
    verify(result['overall']['count']==result['overall']['median']==40, 'Example total')
    verify([(s['count'],s['median'],s['status']) for s in result['slices']] ==
           [(0,12,'silent'),(40,28,'normal'),(None,4,'paused')], 'Example categories')
    rng=random.Random(20270108)
    tested=0
    for i in range(1000):
        typical=rng.randint(4,500)
        other=rng.randint(4,500)
        history=[]
        for n in range(1,9):
            d=ASOF-timedelta(weeks=n)
            noise=rng.choice([-1,0,1])
            history.append(f'{d},Orders,MY,A,{typical+noise},complete\n{d},Orders,MY,B,{other-noise},complete\n')
        for state, expected in [('complete','silent'),('holiday','paused'),('maintenance','paused'),
                                ('pending','unknown'),('missing','unknown'),('active','normal')]:
            rows=history.copy()
            if state!='missing':
                v=typical if state=='active' else 0
                flag='complete' if state=='active' else state
                rows.append(f'{ASOF},Orders,MY,A,{v},{flag}\n')
            rows.append(f'{ASOF},Orders,MY,B,{other if state=="active" else typical+other},complete\n')
            r=radar.report(io.StringIO(HEADER+''.join(rows)),ASOF)
            verify(r['slices'][0]['status']==expected,(i,state))
            if state=='complete':
                verify(r['overall']['count']==r['overall']['median'] and
                       r['overall']['status']=='normal','Masked drop')
            tested+=1
    return tested


def terms():
    data=json.loads((REF/'glossary.json').read_text(encoding='utf-8'))
    terms=set()
    for entry in data:
        verify(entry['en'] and entry['zh'],'Missing translation')
        for s in [entry['label']]+entry['aliases']:
            key=s.casefold().strip()
            verify(key and key not in terms,'Duplicate label')
            terms.add(key)
    return len(data),len(terms)-len(data)


if __name__=='__main__':
    print('PASS scoring combinations:',scores())
    print('PASS synthetic radar checks:',detect())
    print('PASS bilingual labels and aliases:',terms())
    print('Controlled exercises only. No field performance estimate.')
