"""Causal microgrid ablation. Python 3.12; numpy, scipy, openpyxl.
Prices in yuan/kWh; all optimization flows in kWh per 10-minute interval.
January is a common calibration period with the battery idle at 6000 kWh.
This is a retrospective causal policy evaluation, not a stochastic optimality claim.
"""
from __future__ import annotations
import argparse, json, time, sys
from pathlib import Path
from dataclasses import dataclass
from functools import lru_cache
import numpy as np
import openpyxl
try:
    from scipy.optimize import linprog
except ImportError:
    sys.path.insert(0, str(Path(__file__).parent.parent/'python_deps'))
    from scipy.optimize import linprog
from scipy.sparse import lil_matrix
T=144; ETA=.9; CAP=5000/6; SMIN=1200.; SMAX=10800.; S0=6000.
START=31; WINDOW=28; ALPHA=.8; BETA=.8; NSCEN=12
def plain(x):
    if isinstance(x,dict): return {str(k):plain(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)): return [plain(v) for v in x]
    if isinstance(x,np.ndarray): return x.tolist()
    if isinstance(x,np.generic): return x.item()
    return x
def write_json(path,x):
    Path(path).write_text(json.dumps(plain(x),ensure_ascii=False,indent=2),encoding='utf-8')
def load_data(base):
    if base.suffix.lower()=='.npz':
        with np.load(base) as z:data={k:z[k].copy() for k in ['L','V','P','F','fixed']}
        assert data['L'].shape==data['V'].shape==data['P'].shape==(365,T)
        assert data['F'].shape==(365,4,24) and data['fixed'].shape==(T,)
        assert all(np.isfinite(v).all() for v in data.values() if isinstance(v,np.ndarray))
        return data
    def rows(name,sheet=None):
        wb=openpyxl.load_workbook(base/name,read_only=True,data_only=True)
        out=list((wb[sheet] if sheet else wb.active).values);wb.close();return out
    a=np.array([r[1:] for r in rows('附件1.xlsx')[1:]],float)
    lr=rows('附件2.xlsx','小区负载');vr=rows('附件2.xlsx','光伏发电实际功率');pr=rows('附件4.xlsx')
    assert all(l[0]==v[0]==p[0] for l,v,p in zip(lr[1:],vr[1:],pr[1:]))
    L=np.array([r[1:] for r in lr[1:]],float)/6
    V=np.array([r[1:] for r in vr[1:]],float)/6
    P=np.array([r[1:] for r in pr[1:]],float)
    F=np.array([r[2:] for r in rows('附件3.xlsx')[1:]],float).reshape(365,4,24)/6
    assert L.shape==V.shape==P.shape==(365,T) and F.shape==(365,4,24)
    assert all(np.isfinite(x).all() for x in [L,V,P,F])
    assert min(L.min(),V.min(),F.min())>=0 and P.min()>0
    return {'L':L,'V':V,'P':P,'F':F,'fixed':a[:,0]}
def forecasts(data):
    """All forecast constructors only read complete past days and elapsed current slots.
    The provided forecast row released now is allowed, including its future targets.
    """
    L,V,P,F=[data[k] for k in ['L','V','P','F']]
    point=np.zeros((2,365,4,T));prices=np.zeros((365,4,T))
    audit=[]
    for day in range(365):
        hist=slice(max(0,day-WINDOW),day)
        if day:
            ml=L[hist].mean(0);mv=V[hist].mean(0);mp=P[hist].mean(0)
        else:
            ml=np.full(T,4000/6);mv=np.zeros(T);mp=np.full(T,.8)
        for issue,start in enumerate([0,36,72,108]):
            idx=(np.arange(T)+start)%T
            load=ml[idx].copy();pv=mv[idx].copy();price=mp[idx].copy()
            if start:
                lo=max(0,start-36)
                lbias=np.mean(L[day,lo:start]-ml[lo:start])
                pbias=np.mean(P[day,lo:start]-mp[lo:start])
                decay=np.exp(-np.arange(1,T+1)/36)
                load+=lbias*decay;price+=pbias*decay
            load=np.maximum(load,0);price=np.maximum(price,.001)
            cutoff=day*T+start
            anchor=V.ravel()[cutoff-1] if cutoff else 0.
            forecast_pv=np.maximum(0,np.interp(np.arange(1,T+1),np.arange(0,T+1,6),np.r_[anchor,F[day,issue]]))
            point[0,day,issue]=load-pv
            point[1,day,issue]=load-forecast_pv
            prices[day,issue]=price
            audit.append({'cutoff':cutoff,'last_actual_read':cutoff-1,'last_complete_day':day-1,'forecast_release':cutoff})
    return point,prices,audit
def quantile(x,q,axis=0):
    return np.quantile(x,q,axis=axis,method='inverted_cdf')
@dataclass
class Context:
    mean:np.ndarray
    risk:np.ndarray
    phat:np.ndarray
    low:np.ndarray
    high:np.ndarray
    errors:np.ndarray
    price_errors:np.ndarray
    sample_ends:np.ndarray
    cutoff:int
def build_contexts(data,point,prices,end_day=365):
    nf=(data['L']-data['V']).ravel();pf=data['P'].ravel()
    contexts={}
    for kind in range(2):
        for day in range(START,end_day):
            for issue,start in enumerate([0,36,72,108]):
                cutoff=day*T+start
                days=np.arange(max(1,day-WINDOW),day)
                starts=days*T+start;ends=starts+T
                assert np.all(ends<=cutoff)
                er=np.array([nf[s:s+T]-point[kind,j,issue] for j,s in zip(days,starts)])
                pe=np.array([pf[s:s+T]-prices[j,issue] for j,s in zip(days,starts)])
                qerr=quantile(er,ALPHA)
                re=er-qerr
                low=np.zeros(T+1);high=np.zeros(T+1)
                for t in range(T):
                    acc=np.cumsum(re[:,t:min(T,t+36)],axis=1)
                    low[t]=quantile(np.maximum(0,acc.max(1)),BETA)/ETA
                    high[t]=ETA*quantile(np.maximum(0,(-acc).max(1)),BETA)
                contexts[kind,day,issue]=Context(point[kind,day,issue],point[kind,day,issue]+qerr,prices[day,issue],low,high,er,pe,ends,cutoff)
    return contexts
@lru_cache(None)
def matrices(n):
    ix={};cur=0
    for name,size in [('g',n),('c',n),('b',n),('S',n+1),('e',n),('u',n),('v',n),('sl',n+1),('sh',n+1),('z',1)]:
        ix[name]=np.arange(cur,cur+size);cur+=size
    A=lil_matrix((n+2*(n+1)+2,cur));B=lil_matrix((2*n,cur))
    for t in range(n):
        A[t,ix['g'][t]]=-1;A[t,ix['c'][t]]=1;A[t,ix['b'][t]]=-1;A[t,ix['e'][t]]=-1
        B[t,ix['S'][t+1]]=1;B[t,ix['S'][t]]=-1;B[t,ix['c'][t]]=-ETA;B[t,ix['b'][t]]=1/ETA
        B[n+t,ix['g'][t]]=1;B[n+t,ix['u'][t]]=-1;B[n+t,ix['v'][t]]=1
    for t in range(n+1):
        A[n+t,ix['S'][t]]=-1;A[n+t,ix['sl'][t]]=-1
        A[n+n+1+t,ix['S'][t]]=1;A[n+n+1+t,ix['sh'][t]]=-1
    A[-2,ix['S'][-1]]=1;A[-2,ix['z'][0]]=-1
    A[-1,ix['S'][-1]]=-1;A[-1,ix['z'][0]]=-1
    return ix,A.tocsr(),B.tocsr(),cur
def solve(ctx,price,S,rho,mode,nfirm,qbase=None,old=None,refund=False):
    """LP candidate, 24h lookahead; beyond nfirm purchases are virtual only."""
    n=T;ix,A,B,N=matrices(n)
    lb=np.zeros(N);ub=np.full(N,np.inf);f=np.zeros(N)
    ub[ix['c']]=ub[ix['b']]=CAP;lb[ix['S']]=SMIN;ub[ix['S']]=SMAX
    lb[ix['S'][0]]=ub[ix['S'][0]]=S
    ub[ix['e']]=0;ub[ix['u']]=ub[ix['v']]=0
    f[ix['c']]=f[ix['b']]=1e-6 # numerical tie-break; excluded from cash metrics
    pp=np.r_[price,price[-1]]
    f[ix['sl']]=5*ETA*pp/6
    f[ix['sh']]=ETA*pp/6
    f[ix['z']]=ETA*np.max(price)
    br=np.r_[-ctx.risk,-(SMIN+rho*ctx.low),SMAX-rho*ctx.high,S0,-S0]
    beq=np.zeros(2*n)
    eqrows=list(range(n))
    if mode=='initial':
        f[ix['g']]=price
    elif mode=='fixed':
        lb[ix['g'][:nfirm]]=old[:nfirm];ub[ix['g'][:nfirm]]=old[:nfirm]
        f[ix['g'][nfirm:]]=price[nfirm:]
        h=old[:nfirm]-ctx.risk[:nfirm]
        surplus=np.flatnonzero(h>=0);deficit=np.flatnonzero(h<0)
        ub[ix['b'][surplus]]=0;ub[ix['c'][surplus]]=np.minimum(CAP,h[surplus])
        ub[ix['c'][deficit]]=0;ub[ix['b'][deficit]]=np.minimum(CAP,-h[deficit])
        ub[ix['e'][deficit]]=np.inf;f[ix['e'][deficit]]=5*price[deficit]
    else:
        assert mode=='adjust'
        f[ix['g'][nfirm:]]=price[nfirm:]
        ub[ix['u'][:nfirm]]=ub[ix['v'][:nfirm]]=np.inf
        f[ix['u'][:nfirm]]=1.5*price[:nfirm]
        f[ix['v'][:nfirm]]=(.5-int(refund))*price[:nfirm]
        beq[n:n+nfirm]=qbase[:nfirm]
        eqrows+=list(range(n,n+nfirm))
    sol=linprog(f,A_ub=A,b_ub=br,A_eq=B[eqrows],b_eq=beq[eqrows],bounds=np.c_[lb,ub],method='highs')
    if not sol.success: raise RuntimeError(sol.message)
    x=sol.x
    c=x[ix['c']].copy();b=x[ix['b']].copy()
    delta=np.minimum(c,b/(ETA*ETA));c-=delta;b-=ETA*ETA*delta
    return {'a':x[ix['g']].copy(),'S':x[ix['S']].copy(),'c':c,'b':b,'slack':x[ix['sl']]+x[ix['sh']],'objective':float(sol.fun),'eq_residual':float(np.max(np.abs(B[eqrows]@x-beq[eqrows]))),'ineq_residual':float(max(0,np.max(A@x-br)))}
def gammas(price,theta=1.):
    return theta*ETA*np.array([max(price[j:min(T,j+36)]) for j in range(T)])
def execute(a,net,price,S,Sref,gamma):
    """Current-slot feedback. Does not accept any future realized observations."""
    h=a-net
    if h>=0:
        c=min(h,CAP,max(0,(SMAX-S)/ETA),max(0,(Sref-S)/ETA));b=e=0.
    else:
        c=0.;r=-h;D=max(0,min(r,CAP,ETA*(S-SMIN)))
        target=min(D,max(0,ETA*(S-Sref)))
        candidates=[0.,target,D]
        costs=[5*price*(r-z)+gamma*abs(S-z/ETA-Sref) for z in candidates]
        b=candidates[int(np.argmin(costs))];e=r-b
    sn=S+ETA*c-b/ETA
    return c,b,e,sn
def contract_cash(a,q,p,refund=False):
    return p*(q+1.5*np.maximum(a-q,0)+(.5-int(refund))*np.maximum(q-a,0))
def score(plan,ctx,phat,S,qbase,nfirm,volatile,refund=False):
    K=min(NSCEN,len(ctx.errors));ids=np.linspace(0,len(ctx.errors)-1,K,dtype=int)
    gamma=gammas(phat);values=[]
    for k in ids:
        net=ctx.mean[:nfirm]+ctx.errors[k,:nfirm]
        p=np.maximum(.001,phat[:nfirm]+ctx.price_errors[k,:nfirm]) if volatile else phat[:nfirm]
        ss=S;em=0.
        for t in range(nfirm):
            _,_,e,ss=execute(plan['a'][t],net[t],p[t],ss,plan['S'][t+1],gamma[t]);em+=5*p[t]*e
        val=np.sum(contract_cash(plan['a'][:nfirm],qbase[:nfirm],p,refund))+em-ETA*np.mean(phat)*ss
        values.append(val)
    return float(np.mean(values))
def run_policy(data,contexts,kind,volatile,rho,adjustment,end=365*T,refund=False,tag='',audit_sink=None):
    S=S0;trace=[];daily=[];updates=[];maxeq=maxineq=0.;runtime=time.perf_counter()
    for day in range(START,min(365,(end+T-1)//T)):
        if day*T>=end:break
        begin=S;ctx=contexts[kind,day,0]
        phat=ctx.phat if volatile else data['fixed']
        plan=solve(ctx,phat,S,rho,'initial',T)
        q=plan['a'].copy();a=q.copy();ref=plan['S'];gamma=gammas(phat);offset=0
        if audit_sink is not None:
            audit_sink({'day':day,'slot':0,'q':q.copy(),'a':a.copy(),'S':S,'reference':ref.copy(),'accepted':False})
        records=[]
        for t in range(T):
            glob=day*T+t
            if glob>=end:break
            if t in [36,72,108]:
                issue=t//36;ctx=contexts[kind,day,issue]
                assert ctx.cutoff==glob and max(ctx.sample_ends)<=glob
                phat=ctx.phat if volatile else np.roll(data['fixed'],-t)
                nf=T-t
                pa=solve(ctx,phat,S,rho,'fixed',nf,q[t:],a[t:],refund)
                chosen=pa;sa=sb=None;accepted=False;proposal_change=0.
                if adjustment!='none':
                    pb=solve(ctx,phat,S,rho,'adjust',nf,q[t:],a[t:],refund)
                    proposal_change=float(np.sum(abs(pb['a'][:nf]-a[t:])))
                    if adjustment=='always':accepted=True
                    else:
                        sa=score(pa,ctx,phat,S,q[t:],nf,volatile,refund)
                        sb=score(pb,ctx,phat,S,q[t:],nf,volatile,refund)
                        accepted=sb<sa-1e-7
                    if accepted:chosen=pb;a[t:]=pb['a'][:nf]
                plan=chosen;ref=plan['S'];gamma=gammas(phat);offset=t
                updates.append({'day':day,'slot':t,'accepted':accepted,'score_keep':sa,'score_adjust':sb,'proposal_change_kWh':proposal_change,'bank_last_end':int(max(ctx.sample_ends)),'cutoff':glob})
                if audit_sink is not None:
                    audit_sink({'day':day,'slot':t,'q':q.copy(),'a':a.copy(),'S':S,'reference':ref.copy(),'accepted':accepted})
            maxeq=max(maxeq,plan['eq_residual']);maxineq=max(maxineq,plan['ineq_residual'])
            j=t-offset
            price=float(data['P'][day,t] if volatile else data['fixed'][t])
            load=float(data['L'][day,t]);pv=float(data['V'][day,t]);oldS=S
            c,b,e,S=execute(a[t],load-pv,price,S,ref[j+1],gamma[j])
            waste=max(0,a[t]+pv+b+e-load-c)
            wg=min(a[t],waste);wp=waste-wg
            cash=float(contract_cash(a[t],q[t],price,refund)+5*price*e)
            residual=a[t]-wg+pv-wp+b+e-load-c
            assert SMIN-1e-6<=S<=SMAX+1e-6 and max(c,b)<=CAP+1e-6
            assert c*b<1e-6 and c*e<1e-6 and abs(residual)<1e-6
            assert wp<=pv+1e-6 and wg<=a[t]+1e-6
            records.append([glob,q[t],a[t],c,b,e,oldS,S,price,cash,wp,wg,residual])
        ar=np.array(records);trace.extend(records)
        daily.append({'day':day,'date':str(np.datetime64('2025-01-01')+day),'cost':ar[:,9].sum(),'emergency_kWh':ar[:,5].sum(),'emergency_steps':int(sum(ar[:,5]>1e-7)),'charge_kWh':ar[:,3].sum(),'discharge_kWh':ar[:,4].sum(),'curtailed_pv_kWh':ar[:,10].sum(),'unused_paid_grid_kWh':ar[:,11].sum(),'start_soc':begin,'end_soc':S,'base_cost':float(np.sum(ar[:,1]*ar[:,8])),'adjustment_cost':float(np.sum(contract_cash(ar[:,2],ar[:,1],ar[:,8],refund)-ar[:,1]*ar[:,8])),'emergency_cost':float(np.sum(5*ar[:,8]*ar[:,5]))})
        if tag and (day-START+1)%60==0:print(tag,'day',day+1,'elapsed',round(time.perf_counter()-runtime,1),flush=True)
    tr=np.array(trace);costs=np.array([d['cost'] for d in daily])
    salvage=ETA*(data['P'][:31].mean() if volatile else data['fixed'].mean())
    summary={'kind':kind,'volatile':volatile,'rho':rho,'adjustment':adjustment,'refund':refund,'days':len(daily),'cost':costs.sum(),'terminal_adjusted_cost':costs.sum()-salvage*(S-S0),'terminal_value_rate':salvage,'end_soc':S,'emergency_kWh':tr[:,5].sum(),'emergency_steps':int(sum(tr[:,5]>1e-7)),'curtailed_pv_kWh':tr[:,10].sum(),'unused_paid_grid_kWh':tr[:,11].sum(),'charge_kWh':tr[:,3].sum(),'discharge_kWh':tr[:,4].sum(),'soc_min':min(tr[:,6].min(),tr[:,7].min()),'soc_max':max(tr[:,6].max(),tr[:,7].max()),'max_balance_residual':float(np.max(abs(tr[:,12]))),'max_soc_equation_residual':float(np.max(abs(tr[:,7]-tr[:,6]-ETA*tr[:,3]+tr[:,4]/ETA))),'max_lp_eq_residual':maxeq,'max_lp_ineq_residual':maxineq,'simultaneous_charge_discharge':int(sum((tr[:,3]>1e-7)&(tr[:,4]>1e-7))),'emergency_while_charging':int(sum((tr[:,3]>1e-7)&(tr[:,5]>1e-7))),'adjustment_updates':len(updates),'accepted_updates':sum(u['accepted'] for u in updates),'nontrivial_proposals':sum(u['proposal_change_kWh']>1e-5 for u in updates),'worst_daily_cost':costs.max(),'p95_daily_cost':np.quantile(costs,.95),'tail5_daily_cost':np.sort(costs)[-max(1,int(np.ceil(.05*len(costs)))):].mean(),'runtime_seconds':time.perf_counter()-runtime}
    return summary,daily,updates,tr
def q1(data_dir):
    wb=openpyxl.load_workbook(data_dir/'附件1.xlsx',read_only=True,data_only=True)
    ar=np.array([r[1:] for r in list(wb.active.values)[1:]],float);wb.close()
    price,load,pv=ar.T;n=144;N=4*n+1
    from scipy.sparse import lil_matrix
    A=lil_matrix((n,N));B=lil_matrix((n,N))
    for t in range(n):
        A[t,t]=-1;A[t,n+t]=1;A[t,2*n+t]=-1
        B[t,3*n+t]=-1;B[t,3*n+t+1]=1;B[t,n+t]=-.9;B[t,2*n+t]=1/.9
    lb=np.r_[np.zeros(3*n),np.full(n+1,1200.)]
    ub=np.r_[np.full(n,np.inf),np.full(2*n,5000/6),np.full(n+1,10800.)]
    lb[3*n]=ub[3*n]=lb[-1]=ub[-1]=6000
    res=linprog(np.r_[price,np.zeros(N-n)],A_ub=A.tocsr(),b_ub=-(load-pv)/6,
        A_eq=B.tocsr(),b_eq=np.zeros(n),bounds=np.c_[lb,ub],method='highs')
    assert res.success
    return {'q':res.x[:n],'c':res.x[n:2*n],'b':res.x[2*n:3*n],'S':res.x[3*n:],
            'price':price,'load':load,'pv':pv,'cost':res.fun}
def main():
    global ALPHA
    ap=argparse.ArgumentParser()
    ap.add_argument('--data-dir',type=Path,required=True)
    ap.add_argument('--parameters',type=Path,required=True)
    ap.add_argument('--output-dir',type=Path,required=True)
    args=ap.parse_args()
    if args.output_dir.exists() and any(args.output_dir.iterdir()):raise FileExistsError('Output directory must be empty.')
    args.output_dir.mkdir(parents=True,exist_ok=True)
    cfg=json.loads(args.parameters.read_text(encoding='utf-8'))
    data=load_data(args.data_dir)
    one=q1(args.data_dir)
    assert abs(float(one['cost'])-cfg['q1']['verified_cost'])<1e-7
    np.savez_compressed(args.output_dir/'q1_solution.npz',**one)
    point,prices,_=forecasts(data);cache={};summaries={}
    for key in ['q2','q3','q4_q2','q4_q3']:
        p=cfg[key]
        alpha=p.get('equivalent_alpha_for_paper',p['alpha'])
        if alpha not in cache:
            ALPHA=alpha;cache[alpha]=build_contexts(data,point,prices)
        ctx=cache[alpha]
        if 'rank' in p:
            for context_key,c in ctx.items():
                if context_key[0]!=p['kind']:continue
                assert len(c.errors)==28
                assert np.array_equal(c.risk,c.mean+np.sort(c.errors,axis=0)[p['rank']-1])
        s,d,u,tr=run_policy(data,ctx,p['kind'],p['volatile'],p['rho'],p['adjustment'])
        write_json(args.output_dir/(key+'.json'),{'parameters':p,'executed_alpha':alpha,'summary':s,'daily':d,'updates':u})
        np.savez_compressed(args.output_dir/(key+'_trace.npz'),trace=tr)
        summaries[key]=s
        print(key,s['cost'],flush=True)
    write_json(args.output_dir/'summary.json',{'q1_cost':float(one['cost']),'policies':summaries,
        'no_parameter_search':True})
if __name__=='__main__':main()
