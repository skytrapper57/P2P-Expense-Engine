from pathlib import Path
from datetime import date as Date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import sqlite3, json, os, io
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from PIL import Image, ImageOps
import pytesseract
from settlement import split_equally, compute_net_balances, minimize_settlements, exact_settlements
from intelligence import classify, insights, evaluation, parse_receipt

ROOT=Path(__file__).parent
DB=os.environ.get('EXPENSE_DB',str(ROOT/'expense.db'))
app=FastAPI(title='SplitSense AI',version='3.0')
def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, group_name TEXT, description TEXT, paid_by TEXT, amount INTEGER, participants TEXT, date TEXT, category TEXT, original_amount TEXT, currency TEXT, rate TEXT)'); return c
class Expense(BaseModel):
    group_name:str=Field(default='Campus',min_length=1,max_length=80)
    description:str=Field(default='Expense',min_length=1,max_length=250)
    paid_by:str=Field(min_length=1,max_length=80)
    amount:Decimal=Field(gt=0,le=100000000,decimal_places=2)
    participants:list[str]=Field(min_length=1,max_length=50)
    date:Date=Field(default_factory=Date.today)
    currency:str=Field(default='INR',pattern='^[A-Z]{3}$')
    rate:Decimal=Field(default=Decimal(1),gt=0,le=100000)
    @field_validator('paid_by','group_name','description')
    @classmethod
    def nonblank(cls,v):
        if not v.strip(): raise ValueError('Value must not be blank')
        return v.strip()
    @field_validator('participants')
    @classmethod
    def valid(cls,v):
        v=[x.strip() for x in v]
        if any(not x or len(x)>80 for x in v) or len(set(v))!=len(v): raise ValueError('Names must be unique and nonempty')
        return v
class SettleRequest(BaseModel): expenses:list[Expense]
class TextRequest(BaseModel): text:str=Field(min_length=1,max_length=20000)
def cents(e):
    if e.currency=='INR' and e.rate!=1: raise HTTPException(422,'INR rate must be 1')
    if e.currency!='INR' and 'rate' not in e.model_fields_set: raise HTTPException(422,'Supply manual INR conversion rate')
    v=int((e.amount*e.rate*100).quantize(Decimal(1),rounding=ROUND_HALF_UP))
    if v<=0: raise HTTPException(422,'Converted amount must be positive')
    return v
def insert(c,e):
    p=classify(e.description); amount=cents(e)
    return c.execute('INSERT INTO expenses(group_name,description,paid_by,amount,participants,date,category,original_amount,currency,rate) VALUES(?,?,?,?,?,?,?,?,?,?)',(e.group_name,e.description,e.paid_by.strip(),amount,json.dumps(e.participants),str(e.date),p['category'],str(e.amount),e.currency,str(e.rate))).lastrowid
@app.get('/')
def home(): return FileResponse(ROOT/'static/index.html')
@app.get('/legacy')
def legacy(): return FileResponse(ROOT/'static/legacy.html')
@app.post('/expenses')
def add(e:Expense):
    with db() as c: return {'id':insert(c,e),'prediction':classify(e.description)}
@app.delete('/expenses/{id}')
def delete(id:int):
    with db() as c:
        if not c.execute('DELETE FROM expenses WHERE id=?',(id,)).rowcount: raise HTTPException(404,'Not found')
    return {'deleted':id}
@app.get('/groups')
def groups():
    with db() as c: return [r[0] for r in c.execute('SELECT DISTINCT group_name FROM expenses ORDER BY group_name')]
def settlement(rows):
    debts=[]; names=set()
    for r in rows:
        names.update(r['participants']); names.add(r['paid_by']); debts.extend(split_equally(r['paid_by'],Decimal(r['amount'])/100,r['participants']))
    balances={n:Decimal(0) for n in sorted(names)}; balances.update(compute_net_balances(debts))
    greedy=minimize_settlements(balances); optimal,exact=exact_settlements(balances)
    return {'balances':balances,'original':[{'from':a,'to':b,'amount':v} for a,b,v in debts if v], 'settlements':optimal,'greedy_count':len(greedy),'exact':exact,'original_count':sum(v>0 for a,b,v in debts)}
@app.post('/settle')
def settle(req:SettleRequest): return settlement([{'paid_by':e.paid_by,'amount':cents(e),'participants':e.participants} for e in req.expenses])
@app.get('/dashboard')
def dashboard(group:str='Campus'):
    with db() as c: rows=[dict(r) for r in c.execute('SELECT * FROM expenses WHERE group_name=? ORDER BY date DESC,id DESC',(group,))]
    for r in rows: r['participants']=json.loads(r['participants'])
    categories={}
    for r in rows: categories[r['category']]=categories.get(r['category'],0)+r['amount']/100
    return {'expenses':rows,'total':sum(r['amount'] for r in rows)/100,'categories':categories,**settlement(rows),**insights(rows)}
@app.post('/classify')
def predict(req:TextRequest): return classify(req.text)
@app.get('/evaluation')
def metrics(): return evaluation()
@app.post('/receipt/text')
def receipt_text(req:TextRequest): return parse_receipt(req.text)
@app.post('/receipt/image')
async def receipt_image(file:UploadFile=File(...)):
    raw=await file.read(5_000_001)
    if len(raw)>5_000_000: raise HTTPException(413,'Maximum 5 MB')
    try:
        im=Image.open(io.BytesIO(raw));
        if im.width*im.height>20_000_000: raise ValueError('Image too large')
        im=ImageOps.autocontrast(ImageOps.grayscale(ImageOps.exif_transpose(im)))
        text=pytesseract.image_to_string(im,timeout=15)
    except Exception as exc: raise HTTPException(422,'OCR failed; check image and Tesseract installation') from exc
    return parse_receipt(text)
@app.post('/demo')
def demo():
    with db() as c:
        if c.execute("SELECT 1 FROM expenses WHERE group_name='Demo'").fetchone(): return {'group':'Demo'}
        for i in range(21):
            insert(c,Expense(group_name='Demo',description=['coffee cafe','metro fare','pizza burger','electricity bill','cinema movie','pharmacy medicine','shirt jeans'][i%7],paid_by=['Asha','Dev','Riya'][i%3],participants=['Asha','Dev','Riya'],amount=Decimal(100+i*17 if i!=19 else 7500),date=Date.today()-timedelta(days=20-i)))
    return {'group':'Demo'}

from reconciliation import router
app.include_router(router)
