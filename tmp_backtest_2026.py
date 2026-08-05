import json, math, statistics, urllib.request
from datetime import datetime, timezone, timedelta

START=datetime(2025,12,29,tzinfo=timezone.utc); END=datetime(2026,8,5,4,15,tzinfo=timezone.utc)
BASE='https://raw.githubusercontent.com/finom/static-klines/main/.klines-cache/BTCUSDT/15m/'
rows=[]; d=START
while d<=END:
    u=BASE+d.strftime('%Y-%m-%d')+'.json'
    try:
        with urllib.request.urlopen(u,timeout=30) as r: rows += json.load(r)
    except Exception as e: print('skip',u,e)
    d += timedelta(days=7)
rows.sort(key=lambda x:x[0])
# dedupe/filter
seen=set(); data=[]
for r in rows:
    if r[0] in seen: continue
    seen.add(r[0]); t=datetime.fromtimestamp(r[0]/1000,timezone.utc)
    if t<START or t>END: continue
    data.append({'t':t,'o':float(r[1]),'h':float(r[2]),'l':float(r[3]),'c':float(r[4]),'v':float(r[5]),'tb':float(r[9])})
# indicators
trs=[]; atr=[]
for i,x in enumerate(data):
    pc=data[i-1]['c'] if i else x['c']; tr=max(x['h']-x['l'],abs(x['h']-pc),abs(x['l']-pc)); trs.append(tr)
    atr.append(sum(trs[max(0,i-13):i+1])/min(i+1,14))
# daily vwap
cum_pv=cum_v=0; day=None; vwap=[]
for x in data:
    if x['t'].date()!=day: day=x['t'].date(); cum_pv=cum_v=0
    tp=(x['h']+x['l']+x['c'])/3; cum_pv+=tp*x['v']; cum_v+=x['v']; vwap.append(cum_pv/cum_v if cum_v else x['c'])

def med(a): return statistics.median(a) if a else 0
signals=[]
for i in range(20,len(data)-4):
    x=data[i]; prev=data[i-20:i]; hi=max(z['h'] for z in prev); lo=min(z['l'] for z in prev); buf=.05*atr[i]
    vm=med([z['v'] for z in prev]); vol=x['v']>vm; buy=(x['tb']/x['v']) if x['v'] else .5
    defs=[]
    if x['c']>hi+buf: defs.append(('momentum_long',1,hi))
    if x['c']<lo-buf: defs.append(('momentum_short',-1,lo))
    if x['h']>hi+buf and x['c']<hi: defs.append(('failed_short',-1,hi))
    if x['l']<lo-buf and x['c']>lo: defs.append(('failed_long',1,lo))
    for typ,side,lvl in defs:
        vw=(x['c']>vwap[i]) if side>0 else (x['c']<vwap[i])
        of=(buy>.5) if side>0 else (buy<.5)
        conf=sum([vol,vw,of])
        exp=1.5*atr[i]/x['c']
        signals.append({'i':i,'t':x['t'],'type':typ,'side':side,'conf':conf,'exp':exp,'atr':atr[i]})
# counts funnel
from collections import Counter,defaultdict
out={'period':[data[0]['t'].isoformat(),data[-1]['t'].isoformat()],'candles':len(data)}
for thr in [0,.002,.003,.004]:
    c=Counter(s['type'] for s in signals if s['conf']>=2 and s['exp']>thr)
    out[f'counts_{thr:.3f}']=dict(c); out[f'total_{thr:.3f}']=sum(c.values())
out['base_counts']=dict(Counter(s['type'] for s in signals)); out['base_total']=len(signals)
# strict non-overlap trades: conf>=2 exp>.004, next open, stop1ATR,target1.5ATR,max3 bars, 20bps rt cost
sel=[s for s in signals if s['conf']>=2 and s['exp']>.004]
trades=[]; busy=-1
for s in sel:
    i=s['i']
    if i<=busy or i+4>=len(data): continue
    ent=data[i+1]['o']; stop=ent-s['side']*s['atr']; targ=ent+s['side']*1.5*s['atr']; exitp=data[i+3]['c']; reason='time'; exi=i+3
    for j in range(i+1,i+4):
        z=data[j]; hitS=(z['l']<=stop if s['side']>0 else z['h']>=stop); hitT=(z['h']>=targ if s['side']>0 else z['l']<=targ)
        if hitS: exitp=stop; reason='stop'; exi=j; break
        if hitT: exitp=targ; reason='target'; exi=j; break
    gross=s['side']*(exitp/ent-1); net=gross-.002
    trades.append({'t':s['t'].isoformat(),'month':s['t'].strftime('%Y-%m'),'type':s['type'],'gross':gross,'net':net,'reason':reason})
    busy=exi
out['trades']=len(trades); out['wins']=sum(t['net']>0 for t in trades); out['net_return_sum']=sum(t['net'] for t in trades)
out['avg_net']=sum(t['net'] for t in trades)/len(trades) if trades else 0
profits=sum(max(0,t['net']) for t in trades); losses=-sum(min(0,t['net']) for t in trades); out['profit_factor']=profits/losses if losses else None
# compounded equity/max dd
eq=1; peak=1; mdd=0
for t in trades: eq*=1+t['net']; peak=max(peak,eq); mdd=min(mdd,eq/peak-1)
out['compounded_return']=eq-1; out['max_drawdown']=mdd
for key,groupby in [('by_month','month'),('by_type','type')]:
    agg=defaultdict(lambda:{'trades':0,'wins':0,'net':0.0})
    for t in trades:
        a=agg[t[groupby]]; a['trades']+=1; a['wins']+=t['net']>0; a['net']+=t['net']
    out[key]=dict(agg)
open('tmp_backtest_result.json','w').write(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
