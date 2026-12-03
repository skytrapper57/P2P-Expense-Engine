from fastapi.testclient import TestClient
import main
from decimal import Decimal

def test_reconcile_demo(tmp_path,monkeypatch):
    monkeypatch.setattr(main,'DB',str(tmp_path/'test.db'))
    c=TestClient(main.app)
    group=c.post('/reconcile/demo').json()['group']; url='/reconcile/workspace'; q={'group':group}
    d=c.get(url,params=q).json(); assert len(d['records'])==6 and d['pending']==6 and Decimal(d['verified_total'])==0
    assert any(s['conflict'] for s in d['suggestions'])
    rows=d['records']; canon={k:v for k,v in rows[0].items() if k not in ('id','ledger_id')}
    ids=[r['id'] for r in rows[:5]]
    r=c.post('/reconcile/confirm',json={'group':group,'ids':ids,'canonical':canon}); assert r.status_code==200,r.text
    lid=r.json()['ledger_id']; assert c.post('/reconcile/confirm',json={'group':group,'ids':ids,'canonical':canon}).status_code==409
    assert c.post('/reconcile/confirm',json={'group':group,'ids':[rows[5]['id']],'canonical':rows[5]}).status_code==200
    d=c.get(url,params=q).json(); assert Decimal(d['verified_total'])==2450 and Decimal(d['repayments'])==500 and Decimal(d['balances']['Manav'])==Decimal('-112.50') and d['pending']==0
    assert sum(map(Decimal,d['balances'].values()))==0
    assert c.delete('/reconcile/ledger/'+str(lid),params=q).status_code==200
    assert c.get(url,params=q).json()['pending']==5

def test_parse_and_evaluation(tmp_path,monkeypatch):
    monkeypatch.setattr(main,'DB',str(tmp_path/'test.db')); c=TestClient(main.app)
    payload={'source':'chat','text':'Arun: I paid 2450 for dinner, split all.\nManav: I transferred 500 to Arun.','date':'2026-11-30','members':['Arun','Manav']}
    r=c.post('/reconcile/parse',json=payload); assert r.status_code==200,r.text
    rows=r.json()['records']; assert rows[0]['participants']==['Arun','Manav'] and rows[1]['kind']=='repayment' and rows[1]['recipient']=='Arun'
    r=c.post('/reconcile/parse',json={**payload,'source':'bank','text':'date,amount,merchant,payer\n2026-11-30,2450,Shop,Arun'}); assert r.status_code==200,r.text
    assert c.get('/reconcile/evaluation').json()['test_pairs']==400
