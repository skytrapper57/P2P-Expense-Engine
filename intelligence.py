"""Local, reproducible ML. Training corpus is illustrative, not real financial data."""
import re
from datetime import date, timedelta
from collections import defaultdict
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report

CORPUS = {
 'Food': 'pizza burger|coffee cafe|rice dal meal|restaurant dinner|sandwich lunch|milk bread|biryani takeaway|noodles soup|tea biscuits|grocery vegetables|breakfast dosa|ice cream',
 'Travel': 'uber taxi|metro fare|train ticket|flight booking|bus pass|petrol fuel|parking charge|airport cab|railway reservation|toll road|auto rickshaw|car rental',
 'Shopping': 'shirt jeans|phone charger|shoes sneakers|laptop bag|headphones|clothing store|watch accessory|electronics purchase|book stationery|furniture chair|backpack|online retail',
 'Medical': 'pharmacy medicine|doctor consultation|blood test|hospital bill|dental checkup|health clinic|prescription tablets|eye examination|medical scan|vaccination|physiotherapy|bandage first aid',
 'Entertainment': 'cinema movie|concert ticket|gaming arcade|music subscription|amusement park|bowling game|theatre show|museum entry|festival pass|streaming membership|sports event|karaoke night',
 'Utilities': 'electricity bill|water supply|internet broadband|mobile recharge|gas cylinder|wifi renewal|power charges|phone bill|sewage fee|utility payment|broadband plan|electric meter'
}
X=[]; y=[]
for label, phrases in CORPUS.items():
    for phrase in phrases.split('|'): X.append(phrase); y.append(label)
def classifier(): return make_pipeline(TfidfVectorizer(analyzer='char_wb',ngram_range=(2,4)),LogisticRegression(max_iter=1000, random_state=42))
model=classifier().fit(X,y)
def classify(text):
    probs=model.predict_proba([text])[0]; i=int(probs.argmax()); confidence=float(probs[i])
    return {'category':str(model.classes_[i]),'confidence':round(confidence,3),'review':confidence<.50}
def evaluation():
    a,b,c,d=train_test_split(X,y,test_size=.25,stratify=y,random_state=42)
    return classification_report(d,classifier().fit(a,c).predict(b),output_dict=True,zero_division=0)
def insights(rows):
    daily=defaultdict(float); flags=[]; seen={}
    for r in rows:
        daily[r['date']]+=r['amount']/100
        key=(r['paid_by'],r['description'].casefold().strip(),r['amount'],r['date'])
        if key in seen: flags.append({'id':r['id'],'reason':'Possible duplicate of expense '+str(seen[key])})
        seen[key]=r['id']
    if len(rows)>=10:
        features=np.array([[np.log1p(r['amount']/100)] for r in rows]); detector=IsolationForest(contamination=.1,random_state=42).fit(features)
        for r,p in zip(rows,detector.predict(features)):
            if p==-1: flags.append({'id':r['id'],'reason':'Unusual amount (Isolation Forest); review, not proof of fraud'})
    forecast=None
    if len(daily)>=7:
        start=date.fromisoformat(min(daily)); end=date.fromisoformat(max(daily)); span=(end-start).days+1
        if 7<=span<=366:
            values=np.array([daily.get(str(start+timedelta(days=i)),0) for i in range(span)])
            t=np.arange(span).reshape(-1,1); reg=Ridge(alpha=10).fit(t,values)
            forecast=round(float(np.maximum(0,reg.predict(np.arange(span,span+7).reshape(-1,1))).sum()),2)
    return {'flags':flags,'forecast_7_days':forecast,'forecast_note':'Ridge trend on observed date range, missing dates treated as zero; experimental.'}
def parse_receipt(text):
    lines=[l.strip() for l in text.splitlines() if l.strip()]; items=[]; total=None; tax=None
    for l in lines:
        m=re.search(r'(\d[\d,]*\.\d{2})\s*$',l)
        if not m: continue
        value=float(m.group(1).replace(',','')); name=l[:m.start()].strip(' :₹$')
        if re.search(r'\b(subtotal|sub total)\b',name,re.I): continue
        if re.search(r'\b(total|amount due)\b',name,re.I): total=value
        elif re.search(r'\b(tax|gst|vat)\b',name,re.I): tax=value
        elif name: items.append({'description':name,'amount':value,**classify(name)})
    dm=re.search(r'\b\d{4}-\d{2}-\d{2}\b',text)
    return {'merchant':lines[0] if lines else '', 'date':dm.group() if dm else None,'currency':'INR' if re.search(r'₹|\bINR\b',text) else 'USD' if '$' in text else None,'total':total,'tax':tax,'items':items,'raw_text':text,'review_required':True}
