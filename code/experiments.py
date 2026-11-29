from pathlib import Path
from dataclasses import replace
import argparse,json,numpy as np
import main as m
ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'数据'
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def write(p,x):Path(p).write_text(json.dumps(m.plain(x),ensure_ascii=False,indent=2),encoding='utf-8')
PERIODS={'训练_2至4月':(31,120),'验证_5至12月':(120,365),
 '验证前段_5至8月':(120,243),'验证后段_9至12月':(243,365),'完整重放_2至12月':(31,365)}
def ranked(base,k):
    """Only risk changes. Reserve arrays are irrelevant when rho is exactly zero."""
    out={}
    for key,c in base.items():
        assert len(c.errors)==28 and max(c.sample_ends)<=c.cutoff
        q=np.sort(c.errors,axis=0)[k-1]
        assert np.array_equal(q,m.quantile(c.errors,(k-.5)/28))
        out[key]=replace(c,risk=c.mean+q)
    return out
def choose(rows):
    best=min(r['cost'] for r in rows)
    tied=[r for r in rows if r['cost']<=best+1e-6]
    return min(tied,key=lambda r:(r['mode']!='always',r['rank']))
def physical(data,tr,summary):
    slots=tr[:,0].astype(int);L=data['L'].ravel()[slots];V=data['V'].ravel()[slots]
    expected_p=data['P'].ravel()[slots] if summary['volatile'] else data['fixed'][slots%144]
    q,a,c,b,e,s,sn,p,cash,wp,wg=[tr[:,j] for j in range(1,12)]
    bill=p*(q+1.5*np.maximum(a-q,0)+.5*np.maximum(q-a,0)+5*e)
    result={'energy_balance':float(np.max(np.abs(a-wg+V-wp+b+e-L-c))),
            'soc_equation':float(np.max(np.abs(sn-s-.9*c+b/.9))),
            'cash_difference':float(np.max(np.abs(bill-cash))),
            'total_cash_difference':float(abs(bill.sum()-summary['cost'])),
            'price_difference':float(np.max(abs(p-expected_p))),
            'soc_min':float(min(s.min(),sn.min())),'soc_max':float(max(s.max(),sn.max())),
            'max_flow':float(max(c.max(),b.max())),
            'simultaneous':int(np.sum((c>1e-7)&(b>1e-7))),
            'emergency_charging':int(np.sum((c>1e-7)&(e>1e-7))),
            'cross_interval_soc_gap':float(np.max(abs(s[1:]-sn[:-1])))}
    assert all(result[k]<1e-6 for k in ['energy_balance','soc_equation','cash_difference','total_cash_difference','price_difference','cross_interval_soc_gap'])
    assert result['soc_min']>=1200-1e-6 and result['soc_max']<=10800+1e-6
    assert result['max_flow']<=5000/6+1e-6 and not result['simultaneous'] and not result['emergency_charging']
    assert min(q.min(),a.min(),c.min(),b.min(),e.min(),wp.min(),wg.min())>=-1e-6
    assert np.max(wp-V)<1e-6 and np.max(wg-a)<1e-6
    result['passed']=True
    return result
def section(result,lo,hi):
    d=[x for x in result['daily'] if lo<=x['day']<hi]
    return {'days':len(d),'cost':sum(x['cost'] for x in d),
            'emergency_kWh':sum(x['emergency_kWh'] for x in d),'start_soc':d[0]['start_soc'],
            'end_soc':d[-1]['end_soc'],'base_cost':sum(x['base_cost'] for x in d),
            'adjustment_cost':sum(x['adjustment_cost'] for x in d),
            'emergency_cost':sum(x['emergency_cost'] for x in d)}
def block_ci(x):
    rng=np.random.default_rng(20260911);n=len(x);ans={}
    for block in [7,14,28]:
        starts=rng.integers(0,n,(6000,int(np.ceil(n/block))))
        indices=((starts[:,:,None]+np.arange(block))%n).reshape(6000,-1)[:,:n]
        v=x[indices].mean(axis=1)
        ans[str(block)]=np.quantile(v,[.025,.975]).tolist()
    return ans
def compare(base,new):
    out={}
    for label,(lo,hi) in PERIODS.items():
        b=section(base,lo,hi);n=section(new,lo,hi)
        saved=b['cost']-n['cost']
        rate=new['summary']['terminal_value_rate']
        adjusted=saved+rate*((n['end_soc']-n['start_soc'])-(b['end_soc']-b['start_soc']))
        out[label]={'base':b,'frozen':n,'saved_yuan':saved,'saving_percent':100*saved/b['cost'],
                    'inventory_adjusted_saving_yuan_diagnostic_only':adjusted}
    x=np.array([d['cost'] for d in base['daily'] if d['day']>=120])-np.array([d['cost'] for d in new['daily'] if d['day']>=120])
    out['validation_daily_saving_CI95']=block_ci(x)
    return out
def causal_checks(selection):
    data=m.load_data(DATA_DIR)
    point,prices,_=m.forecasts(data);m.ALPHA=.8
    base=m.build_contexts(data,point,prices)
    contexts={typ:ranked({key:c for key,c in base.items() if key[0]==1},s['rank']) for typ,s in selection.items()}
    cache={}
    for typ,s in selection.items():
        name=f"{typ}_q3_k{s['rank']:02d}_{s['mode']}"
        cache[typ]=(np.load(RUN/'结果数据'/(name+'_trace.npz'))['trace'],
                    np.load(RUN/'结果数据'/(name+'_contracts.npz'))['a'])
    records=[];oldstart=m.START
    try:
        for day in [78,171,265,354]:
            for issue,start in enumerate([0,36,72,108]):
                cutoff=day*144+start
                changed={key:(v.copy() if isinstance(v,np.ndarray) else v) for key,v in data.items()}
                for key,mult,offset in [('L',1.71,11),('V',.13,3),('P',2.31,.4)]:
                    changed[key].ravel()[cutoff:]=changed[key].ravel()[cutoff:]*mult+offset
                    assert np.array_equal(changed[key].ravel()[:cutoff],data[key].ravel()[:cutoff])
                    assert np.any(changed[key].ravel()[cutoff:]!=data[key].ravel()[cutoff:])
                for d in range(day,365):
                    for j,t in enumerate([0,36,72,108]):
                        if d*144+t>cutoff:changed['F'][d,j]=changed['F'][d,j]*.17+17
                assert np.array_equal(changed['F'][day,issue],data['F'][day,issue])
                pp,pr,_=m.forecasts(changed);m.START=day
                cb=m.build_contexts(changed,pp,pr,end_day=day+1);m.START=oldstart
                for typ,s in selection.items():
                    c=contexts[typ][1,day,issue];mut=ranked({(1,day,issue):cb[1,day,issue]},s['rank'])[1,day,issue]
                    for f in ['mean','risk','phat','errors','price_errors','sample_ends']:
                        assert np.array_equal(getattr(c,f),getattr(mut,f)),(typ,day,issue,f)
                    tr,versions=cache[typ];dtr=tr[(day-31)*144:(day-30)*144]
                    S=dtr[start,6];q=dtr[:,1];vol=typ=='variable'
                    price=c.phat if vol else np.roll(data['fixed'],-start)
                    kw={'rho':0.,'mode':'initial' if start==0 else 'fixed','nfirm':144-start}
                    if start:kw.update(qbase=q[start:],old=versions[(day-31)*4+issue-1,start:])
                    a=m.solve(c,price,S,**kw);b=m.solve(mut,price,S,**kw)
                    gap=max(float(np.max(abs(a[f]-b[f]))) for f in ['a','S','c','b','slack'])
                    score_gap=0.
                    if start:
                        kw['mode']='adjust';pa=m.solve(c,price,S,**kw);pb=m.solve(mut,price,S,**kw)
                        gap=max(gap,max(float(np.max(abs(pa[f]-pb[f]))) for f in ['a','S','c','b','slack']))
                        if s['mode']=='selective':
                            sa=m.score(a,c,price,S,q[start:],144-start,vol);sb=m.score(pa,c,price,S,q[start:],144-start,vol)
                            ta=m.score(b,mut,price,S,q[start:],144-start,vol);tb=m.score(pb,mut,price,S,q[start:],144-start,vol)
                            score_gap=max(abs(sa-ta),abs(sb-tb));assert (sb<sa-1e-7)==(tb<ta-1e-7)
                    assert gap==0 and score_gap==0
                    records.append({'day':day,'hour':start//6,'price':typ,'rank':s['rank'],'mode':s['mode'],'plan_gap':gap,'score_gap':score_gap})
        positive={key:(v.copy() if isinstance(v,np.ndarray) else v) for key,v in data.items()}
        positive['F'][171,1]+=50
        pp,_,_=m.forecasts(positive)
        positive_gap=float(np.max(abs(pp[1,171,1]-point[1,171,1])));assert positive_gap>0
    finally:m.START=oldstart
    result={'passed':True,'decision_checks':len(records),'unique_cutoffs':16,'records':records,
            'current_release_positive_control_gap':positive_gap,
            'scope':'32 conditional decisions, same observed SOC and pre-update contract; not 32 complete prefix reruns. Zero-delay current-slot observation assumption remains.'}
    write(OUTPUT_DIR/'frozen_policy_causality.json',result)
    return result
def train(data,out):
    td={k:(v.copy() if isinstance(v,np.ndarray) else v) for k,v in data.items()}
    for k,v in [('L',0.),('V',0.),('P',.8),('F',0.)]:td[k][120:]=v
    point,prices,_=m.forecasts(td)
    base={k:v for k,v in m.build_contexts(td,point,prices,end_day=120).items() if k[0]==1}
    selected={}
    for vol,typ in [(False,'fixed'),(True,'variable')]:
        rows=[]
        for k in range(1,29):
            ctx=ranked(base,k)
            for mode in ['always','selective']:
                s,d,u,tr=m.run_policy(td,ctx,1,vol,0.,mode,end=120*144)
                rows.append(dict(rank=k,mode=mode,cost=s['cost']))
        write(out/(typ+'_training.json'),rows);selected[typ]=choose(rows)
    write(out/'selection.json',selected)
    return selected
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--data-dir',type=Path,required=True)
    ap.add_argument('--mode',choices=['train','verify'],default='verify')
    ap.add_argument('--output-dir',type=Path,required=True);args=ap.parse_args()
    if args.output_dir.exists() and any(args.output_dir.iterdir()):raise FileExistsError('Output directory must be empty')
    args.output_dir.mkdir(parents=True,exist_ok=True);DATA_DIR=args.data_dir;OUTPUT_DIR=args.output_dir
    data=m.load_data(DATA_DIR)
    if args.mode=='train':train(data,args.output_dir)
    else:
        comparisons={};checks={};cfg=read(RUN/'四问主方案参数.json')
        for typ in ['fixed','variable']:
            new=read(RUN/'结果数据'/(typ+'_q3_k17_selective.json'))
            refs={'原alpha0.8选择器':read(RUN/'历史对照摘要'/(typ+'_q3_selective_a0.8_k1.json')),
                  '同秩另一调整规则':read(RUN/'历史对照摘要'/(typ+'_q3_k17_always.json'))}
            comparisons[typ]={k:compare(v,new) for k,v in refs.items()}
            for suffix in ['_q2_a0.8_none','_q3_k17_selective']:
                p=typ+suffix;obj=read(RUN/'结果数据'/(p+'.json'))
                tr=np.load(RUN/'结果数据'/(p+'_trace.npz'))['trace']
                checks[p]=physical(data,tr,obj['summary'])
        selection={typ:dict(rank=17,mode='selective') for typ in ['fixed','variable']}
        write(args.output_dir/'comparisons.json',comparisons)
        write(args.output_dir/'physics.json',checks)
        causal_checks(selection)
