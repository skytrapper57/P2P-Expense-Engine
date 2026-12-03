"""Evidence-first reconciliation. All model suggestions require human confirmation."""
import csv, io, json, re, random, sqlite3
from pathlib import Path
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Literal
from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel, Field, field_validator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support, accuracy_score
from settlement import split_equally, compute_net_balances, exact_settlements, minimize_settlements
from intelligence import parse_receipt
from PIL import Image, ImageOps
import pytesseract

router=APIRouter(prefix='/reconcile')
class Record(BaseModel):
    source: Literal['receipt','upi','bank','chat','manual']='manual'
    kind: Literal['expense','repayment']='expense'
    amount: Decimal=Field(gt=0,le=100000000,decimal_places=2)
    date: date
    merchant: str=Field(default='',max_length=200)
    payer: str=Field(default='',max_length=80)
    recipient: str=Field(default='',max_length=80)
    participants: list[str]=Field(default_factory=list,max_length=50)
    reference: str=Field(default='',max_length=150)
    evidence: str=Field(default='',max_length=20000)
    @field_validator('participants')
    @classmethod
    def people(cls,v):
        v=[x.strip() for x in v]
        if any(not x or len(x)>80 for x in v) or len(set(v))!=len(v): raise ValueError('Use unique nonempty names')
        return v
    @field_validator('merchant','payer','recipient','reference')
    @classmethod
    def clean(cls,v): return v.strip()
class Batch(BaseModel):
    group: str=Field(default='Trip',min_length=1,max_length=80)
    records: list[Record]=Field(min_length=1,max_length=200)
class Decision(BaseModel):
    group: str=Field(min_length=1,max_length=80)
    ids: list[int]=Field(min_length=1,max_length=200)
    canonical: Record
class ImportText(BaseModel):
    source: Literal['receipt','upi','bank','chat']
    text: str=Field(min_length=1,max_length=50000)
    date: date
    members: list[str]=Field(default_factory=list,max_length=50)

def conn():
    import main
    c=sqlite3.connect(main.DB); c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS evidence_v3(id INTEGER PRIMARY KEY, workspace TEXT NOT NULL, payload TEXT NOT NULL, ledger_id INTEGER)')
    c.execute('CREATE TABLE IF NOT EXISTS ledger_v3(id INTEGER PRIMARY KEY, workspace TEXT NOT NULL, payload TEXT NOT NULL)')
    return c

def norm(x): return re.sub(r'[^a-z0-9]','',x.casefold())
def sim(a,b): return SequenceMatcher(None,norm(a),norm(b)).ratio() if norm(a) and norm(b) else 0.
def features(a,b):
    aa,bb=Decimal(a['amount']),Decimal(b['amount']); delta=abs((date.fromisoformat(str(a['date']))-date.fromisoformat(str(b['date']))).days)
    return [float(aa==bb),float(abs(aa-bb)/max(aa,bb)),min(delta,30)/30,sim(a['merchant'],b['merchant']),float(bool(a['payer'] and b['payer'] and norm(a['payer'])==norm(b['payer']))),float(bool(a['reference'] and b['reference'] and a['reference']==b['reference'])),float(a['kind']==b['kind']),float(a['source']!=b['source'])]

def synthetic(seed,n):
    r=random.Random(seed); X=[]; y=[]
    # Feature-level simulation: deliberately includes same-amount hard negatives.
    for i in range(n):
        yes=i%2==0; same=r.random() < (.94 if yes else .32); ref=r.random()<(.28 if yes else .005)
        X.append([float(same),0 if same else r.uniform(.005,.12 if yes else .95),r.uniform(0,.07 if yes else 1),r.uniform(.5,1) if yes else r.uniform(0,.85),float(r.random()<(.75 if yes else .35)),float(ref),float(r.random()<(.99 if yes else .85)),float(r.random()<.8)])
        y.append(int(yes))
    return X,y
@lru_cache
def matcher():
    x,y=synthetic(42,1200); return LogisticRegression(max_iter=1000,random_state=42).fit(x,y)
@router.get('/evaluation')
def evaluate():
    x,y=synthetic(99,400); pred=matcher().predict(x); p,r,f,_=precision_recall_fscore_support(y,pred,average='binary',zero_division=0)
    baseline=[int(v[0] and v[2]<=1/30 and v[3]>=.65 and v[6]) for v in x]; bp,br,bf,_=precision_recall_fscore_support(y,baseline,average='binary',zero_division=0)
    return {'dataset':'Synthetic feature-level pairs; not real-world validation','train_pairs':1200,'test_pairs':400,'ml':{'accuracy':accuracy_score(y,pred),'precision':p,'recall':r,'f1':f},'rule_baseline':{'accuracy':accuracy_score(y,baseline),'precision':bp,'recall':br,'f1':bf}}

def pack(r): return r.model_dump(mode='json')
@router.post('/records')
def add(batch:Batch):
    with conn() as c:
        count=c.execute('SELECT count(*) FROM evidence_v3 WHERE workspace=?',(batch.group,)).fetchone()[0]
        if count+len(batch.records)>500: raise HTTPException(422,'Maximum 500 evidence records per workspace')
        ids=[c.execute('INSERT INTO evidence_v3(workspace,payload) VALUES(?,?)',(batch.group,json.dumps(pack(r)))).lastrowid for r in batch.records]
    return {'ids':ids}

def read(c,group):
    records=[{'id':r['id'],'ledger_id':r['ledger_id'],**json.loads(r['payload'])} for r in c.execute('SELECT * FROM evidence_v3 WHERE workspace=? ORDER BY id',(group,))]
    ledger=[{'id':r['id'],**json.loads(r['payload'])} for r in c.execute('SELECT * FROM ledger_v3 WHERE workspace=? ORDER BY id',(group,))]
    return records,ledger
@router.get('/workspace')
def workspace(group:str='Trip'):
    with conn() as c: records,ledger=read(c,group)
    candidates=[]; vectors=[]
    for i,a in enumerate(records):
        for b in records[i+1:]:
            if a['ledger_id'] is not None and b['ledger_id'] is not None: continue
            f=features(a,b)
            if f[6] and (f[5] or (f[2]<=.1 and (f[0] or f[3]>=.65))):
                candidates.append((a,b,f)); vectors.append(f)
    suggestions=[]
    if vectors:
        for (a,b,f),p in zip(candidates,matcher().predict_proba(vectors)[:,1]):
            conflict=not bool(f[0]) and (f[5] or f[3]>=.7)
            if p>=.4 or conflict or f[5]:
                suggestions.append({'ids':[a['id'],b['id']],'score':round(float(p),3),'conflict':conflict,'reasons':{'same_amount':bool(f[0]),'merchant_similarity':round(f[3],2),'same_payer':bool(f[4]),'same_reference':bool(f[5]),'days_apart':round(f[2]*30)},'review_required':True})
    suggestions.sort(key=lambda s:(s['conflict'],s['score']),reverse=True)
    debts=[]; total=Decimal(0); repayments=Decimal(0)
    for row in ledger:
        amount=Decimal(row['amount'])
        if row['kind']=='expense': total+=amount; debts+=split_equally(row['payer'],amount,row['participants'])
        else: repayments+=amount; debts.append((row['recipient'],row['payer'],amount))
    balances=compute_net_balances(debts); payments,exact=exact_settlements(balances)
    return {'records':records,'ledger':ledger,'suggestions':suggestions[:150],'candidate_count':len(suggestions),'pending':sum(r['ledger_id'] is None for r in records),'raw_expense_total':sum((Decimal(r['amount']) for r in records if r['kind']=='expense'),Decimal(0)),'verified_total':total,'repayments':repayments,'balances':balances,'settlements':payments,'exact':exact,'greedy_count':len(minimize_settlements(balances))}
@router.post('/confirm')
def confirm(d:Decision):
    r=d.canonical
    if not r.payer or (r.kind=='expense' and not r.participants) or (r.kind=='repayment' and (not r.recipient or r.recipient==r.payer)): raise HTTPException(422,'Confirm payer and participants or repayment recipient')
    if len(set(d.ids))!=len(d.ids): raise HTTPException(422,'Repeated evidence ID')
    with conn() as c:
        c.execute('BEGIN IMMEDIATE'); records,ledger=read(c,d.group); chosen=[x for x in records if x['id'] in d.ids]
        if len(chosen)!=len(d.ids) or any(x['ledger_id'] is not None for x in chosen): raise HTTPException(409,'Evidence missing or already confirmed; undo previous confirmation first')
        if any(x['kind']!=r.kind for x in chosen): raise HTTPException(422,'Cannot combine expense and repayment records; correct source record first')
        lid=c.execute('INSERT INTO ledger_v3(workspace,payload) VALUES(?,?)',(d.group,json.dumps(pack(r)))).lastrowid
        c.executemany('UPDATE evidence_v3 SET ledger_id=? WHERE id=?',[(lid,i) for i in d.ids])
    return {'ledger_id':lid}
@router.delete('/ledger/{id}')
def undo(id:int,group:str='Trip'):
    with conn() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('DELETE FROM ledger_v3 WHERE id=? AND workspace=?',(id,group)).rowcount: raise HTTPException(404,'Not found')
        c.execute('UPDATE evidence_v3 SET ledger_id=NULL WHERE ledger_id=? AND workspace=?',(id,group))
    return {'undone':id}
@router.delete('/records/{id}')
def remove(id:int,group:str='Trip'):
    with conn() as c:
        if not c.execute('DELETE FROM evidence_v3 WHERE id=? AND workspace=? AND ledger_id IS NULL',(id,group)).rowcount: raise HTTPException(409,'Missing or confirmed evidence; undo confirmation first')
    return {'deleted':id}

def parse_text(req):
    if req.source=='bank':
        reader=csv.DictReader(io.StringIO(req.text)); out=[]
        for row in reader:
            if len(out)>=200: raise ValueError('Maximum 200 CSV rows')
            out.append(Record(source='bank',amount=row['amount'],date=row.get('date') or req.date,merchant=row.get('merchant',''),payer=row.get('payer',''),recipient=row.get('recipient',''),kind=row.get('kind') or 'expense',reference=row.get('reference',''),participants=[p.strip() for p in (row.get('participants') or '').split('|') if p.strip()],evidence=json.dumps(row)))
        return out
    if req.source=='receipt':
        p=parse_receipt(req.text)
        if p['total'] is None: return []
        return [Record(source='receipt',amount=str(p['total']),date=p['date'] or req.date,merchant=p['merchant'],evidence=req.text)]
    out=[]
    for line in req.text.splitlines() if req.source=='chat' else [req.text]:
        # Narrow, inspectable grammar; never silently accepts inferred fields.
        m=re.search(r'(?:₹|\bINR\s*|\bRs\.?\s*|\bpaid\s+|\btransferred\s+|\bspent\s+)([\d,]+(?:\.\d{1,2})?)',line,re.I)
        if not m: continue
        sender=re.match(r'^\s*([\w .-]{1,60}):',line) if req.source=='chat' else None
        payer=sender.group(1).strip() if sender else ''
        kind='repayment' if re.search(r'\b(transferred|repaid|paid back|settled)\b',line,re.I) else 'expense'
        merchant=re.search(r'\bfor\s+([^.!\n]+)',line,re.I); to=re.search(r'\bto\s+([\w-]+)',line,re.I)
        ref=re.search(r'\b(?:UTR|ref(?:erence)?)\s*[:#]?\s*([A-Za-z0-9-]+)',line,re.I)
        members=req.members[:] if re.search(r'\b(all|everyone)\b',line,re.I) else []
        excluded=re.search(r'\b(?:except|excluding|but)\s+([\w-]+)',line,re.I)
        if excluded: members=[n for n in members if n.casefold()!=excluded.group(1).casefold()]
        out.append(Record(source=req.source,kind=kind,amount=m.group(1).replace(',',''),date=req.date,payer=payer,merchant=merchant.group(1).strip() if merchant else '',recipient=to.group(1) if to and kind=='repayment' else '',participants=members,reference=ref.group(1) if ref else '',evidence=line))
    return out
@router.post('/parse')
def parse(req:ImportText):
    try: rows=parse_text(req)
    except (ValueError,KeyError,TypeError) as e: raise HTTPException(422,'Invalid input: '+str(e)) from e
    return {'records':[pack(r) for r in rows],'review_required':True,'note':'Draft extraction only. Check INR amount, date, payer, kind and participants. Unmatched text is not imported.'}
@router.post('/ocr')
async def ocr(file:UploadFile=File(...)):
    raw=await file.read(5_000_001)
    if len(raw)>5_000_000: raise HTTPException(413,'Maximum 5 MB')
    try:
        im=Image.open(io.BytesIO(raw))
        if im.width*im.height>20_000_000: raise ValueError('Image too large')
        return {'text':pytesseract.image_to_string(ImageOps.autocontrast(ImageOps.grayscale(ImageOps.exif_transpose(im))),timeout=15)}
    except Exception as e: raise HTTPException(422,'OCR failed; check Tesseract and image') from e
@router.post('/demo')
def demo():
    group='Reconciliation demo'
    with conn() as c:
        if c.execute('SELECT 1 FROM evidence_v3 WHERE workspace=?',(group,)).fetchone(): return {'group':group}
    base=dict(amount='2450',date='2026-11-30',merchant='Sharma Foods',payer='Arun',participants=['Arun','Naman','Manav','Riya'])
    add(Batch(group=group,records=[Record(**base,source='receipt',evidence='Sharma Foods total INR 2450.00'),Record(**{**base,'merchant':'SHARMAFDS'},source='bank',reference='DEMO123'),Record(**base,source='upi',reference='DEMO123'),Record(**base,source='chat',evidence='Arun: I paid 2450 for dinner, split all'),Record(**{**base,'amount':'2500'},source='chat',evidence='Claim: dinner 2500'),Record(source='upi',kind='repayment',amount='500',date='2026-12-01',payer='Manav',recipient='Arun',evidence='Manav repaid Arun 500')]))
    return {'group':group}
