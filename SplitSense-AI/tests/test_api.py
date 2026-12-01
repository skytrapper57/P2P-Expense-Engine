from decimal import Decimal
from fastapi.testclient import TestClient
import main
from settlement import exact_settlements, minimize_settlements
from intelligence import classify, parse_receipt, insights

def test_workflow(tmp_path, monkeypatch):
    monkeypatch.setattr(main,'DB',str(tmp_path/'test.db'))
    with TestClient(main.app) as c:
        assert c.get('/').status_code==200
        assert c.get('/dashboard').json()['settlements']==[]
        e={'description':'pizza burger','paid_by':'A','amount':'100.00','participants':['A','B']}
        r=c.post('/expenses',json=e); assert r.status_code==200, r.text
        d=c.get('/dashboard').json(); assert d['total']==100 and len(d['settlements'])==1
        assert Decimal(d['settlements'][0]['amount'])==50
        assert c.post('/expenses',json={**e,'participants':[]}).status_code==422
        assert c.post('/expenses',json={**e,'currency':'USD'}).status_code==422
        assert c.post('/expenses',json={**e,'currency':'USD','rate':'83'}).status_code==200
        assert c.post('/demo').status_code==200
        demo=c.get('/dashboard?group=Demo').json(); assert len(demo['expenses'])==21 and demo['forecast_7_days'] is not None and demo['flags']
        assert c.delete('/expenses/'+str(r.json()['id'])).status_code==200
        assert c.get('/evaluation').status_code==200
        assert c.post('/receipt/text',json={'text':'Cafe\nCoffee 100.00\nTOTAL INR 100.00'}).json()['total']==100

def test_exact_beats_greedy():
    b=dict(zip('ABCDEF',map(Decimal,[-8,-7,-5,10,8,2])))
    result,exact=exact_settlements(b)
    assert exact and len(result)<=len(minimize_settlements(b))
    for s in result: b[s['from']]+=s['amount'];b[s['to']]-=s['amount']
    assert not any(b.values())

def test_ml():
    assert classify('pizza burger')['category']=='Food'
    assert parse_receipt('Shop\nGST 5.00\nTOTAL 105.00')['tax']==5
    assert insights([])['forecast_7_days'] is None
