from pathlib import Path
import sys,json,csv
import numpy as np
HERE=Path(__file__).resolve().parent
OLD=HERE.parent
FROZEN=OLD/'数据'
EXPORT=OLD
OUT=OLD/'重绘图表'
FIG=OUT/'论文插图'
import main as core
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch
font_manager.fontManager.addfont('C:/Windows/Fonts/simsun.ttc')
plt.rcParams.update({'font.family':'SimSun','font.size':11,'axes.labelsize':11,'legend.fontsize':9,
 'axes.unicode_minus':False,'axes.spines.top':False,'axes.spines.right':False,
 'axes.grid':True,'grid.alpha':.13,'savefig.dpi':300,'svg.fonttype':'path'})
PALETTE=['#0072B2','#009E73','#D55E00','#CC79A7','#F0E442','#56B4E9']
BLUE,GREEN,RED,PINK,YELLOW,SKY=PALETTE
POLICIES=['fixed_q2_a0.8_none','fixed_q3_k17_selective','variable_q2_a0.8_none','variable_q3_k17_selective']
LABELS=['第二问','第三问','第四问第二问型','第四问第三问型']
DATES=['2025-03-20','2025-06-21','2025-09-23','2025-12-21']
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def csvread(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
DATA=core.load_data(Path(sys.argv[1]))
TR={p:np.load(FROZEN/'结果数据'/(p+'_trace.npz'))['trace'].reshape(334,144,13) for p in POLICIES}
SERIES=[];FILES=[]
def step(ax,y,color,label='',ls='-',source='',scale=1):
    y=np.asarray(y)*scale;x=np.arange(145)/6
    a=ax.step(x,np.r_[y,y[-1]],where='post',color=color,label=label,ls=ls,lw=1.5)[0]
    assert np.array_equal(a.get_ydata()[:-1],y)
    SERIES.append({'source':source,'scale':scale,'x':a.get_xdata().tolist(),'y':a.get_ydata().tolist()})
def line(ax,x,y,color,label='',source='',**kw):
    a=ax.plot(x,y,color=color,label=label,lw=1.5,**kw)[0]
    assert np.array_equal(a.get_ydata(),np.asarray(y))
    SERIES.append({'source':source,'x':a.get_xdata().tolist(),'y':a.get_ydata().tolist()})
def clock(ax):ax.set(xlim=(0,24),xticks=[0,6,12,18,24],xlabel='时刻 / h')
def save(fig,name):
    assert not fig._suptitle
    for ax in fig.axes:assert not ax.get_title() and not ax.get_title(loc='left') and not ax.get_title(loc='right')
    fig.savefig(FIG/(name+'.png'),bbox_inches='tight',pad_inches=.06)
    fig.savefig(FIG/(name+'.svg'),bbox_inches='tight',pad_inches=.06)
    FILES.append({'name':name,'titles_empty':True})
    plt.close(fig)
def main():
    FIG.mkdir(parents=True,exist_ok=True)
    fig,ax=plt.subplots(figsize=(10,3.25));ax.axis('off')
    boxes=[(.02,.62,.22,.27,'已完成的历史数据\n当时已发布预报'),(.38,.62,.24,.27,'点预测与历史误差\n经验分位风险修正'),(.76,.62,.22,.27,'24小时线性规划\n日初购电合同'),(.76,.08,.22,.27,'每10分钟执行反馈\n更新储电状态'),(.38,.08,.24,.27,'6、12、18点更新\n保持或选择性调整'),(.02,.08,.22,.27,'逐时段记录费用\n跨日继承储电状态')]
    for i,(x,y,w,h,t) in enumerate(boxes):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=.015',fc='white',ec=PALETTE[i],lw=1.6))
        ax.text(x+w/2,y+h/2,t,ha='center',va='center',fontsize=12)
    for x1,y1,x2,y2 in [(.25,.755,.365,.755),(.635,.755,.745,.755),(.87,.6,.87,.365),(.745,.215,.635,.215),(.365,.215,.255,.215)]:
        ax.annotate('',(x2,y2),(x1,y1),arrowprops={'arrowstyle':'->','color':BLUE,'lw':1.5})
    save(fig,'流程图')
    z=np.load(FROZEN/'结果数据/第一问_确定性LP解.npz')
    fig,axs=plt.subplots(3,1,figsize=(9.5,6.8))
    for key,col,lab,s in [('load',BLUE,'负荷',1),('pv',YELLOW,'光伏',1),('q',GREEN,'计划购电',6)]:step(axs[0],z[key],col,lab,source='q1/'+key,scale=s)
    axs[0].set_ylabel('平均功率 / kW');axs[0].legend(ncol=3,loc='upper center',bbox_to_anchor=(.5,1.23),frameon=False)
    line(axs[1],np.arange(145)/6,z['S'],PINK,'SOC','q1/S');axs[1].set(ylabel='储电量 / kWh',ylim=(0,12000))
    for lim in [1200,10800]:axs[1].axhline(lim,color=SKY,ls=':',lw=1)
    step(axs[2],z['c'],GREEN,'充电',source='q1/c',scale=6);step(axs[2],z['b'],RED,'放电（负向）',source='q1/b',scale=-6)
    axs[2].legend(ncol=2,frameon=False);axs[2].set_ylabel('平均功率 / kW')
    for ax in axs:clock(ax)
    fig.subplots_adjust(hspace=.52,top=.93,bottom=.085);save(fig,'第一问调度')
    rows=csvread(FROZEN/'训练段112候选费用.csv')
    fig,axs=plt.subplots(1,2,figsize=(10,3.7))
    for ax,typ in zip(axs,['fixed','variable']):
        for rule,col,lab,mark in [('always',BLUE,'每次调整','o'),('selective',RED,'选择性调整','s')]:
            rr=sorted([r for r in rows if r['价格']==typ and r['调整规则']==rule],key=lambda r:int(r['秩k']))
            line(ax,[int(r['秩k']) for r in rr],[float(r['训练费用_元'])/1e4 for r in rr],col,lab,'training/'+typ+'/'+rule,marker=mark,ms=3)
        ax.axvline(17,color=GREEN,ls='--',lw=1);ax.set(xlabel='历史误差秩 k',ylabel='训练期总费用 / 万元',xticks=[1,7,14,17,23,28]);ax.legend(frameon=False)
    fig.subplots_adjust(wspace=.3,bottom=.2);save(fig,'训练费用秩搜索')
    hist=FROZEN/'历史对照摘要'
    fig,axs=plt.subplots(1,2,figsize=(10,3.7))
    for ax,typ,p in zip(axs,['fixed','variable'],[POLICIES[1],POLICIES[3]]):
        basefile=hist/(typ+'_q3_selective_a0.8_k1.json')
        base=np.array([r['cost'] for r in read(basefile)['daily']])
        yy=np.cumsum(base[89:]-TR[p][89:,:,9].sum(axis=1))/1e4
        line(ax,np.arange(245),yy,BLUE if typ=='fixed' else GREEN,source=str(basefile))
        ax.set(xlabel='5月1日起验证日序号',ylabel='累计节费 / 万元');ax.axhline(0,color=SKY,lw=.7)
    fig.subplots_adjust(wspace=.3,bottom=.2);save(fig,'验证累计节费')
    cmp=read(FROZEN/'验证比较与置信区间.json')
    fig,ax=plt.subplots(figsize=(9.5,3.1))
    labs=[]
    for i,(typ,label) in enumerate([('fixed','固定电价'),('variable','波动电价')]):
        for j,(ref,lab) in enumerate([('原alpha0.8选择器','分位校准'),('同秩另一调整规则','合同选择')]):
            r=cmp[typ][ref];lo,hi=r['validation_daily_saving_CI95']['28'];mu=r['验证_5至12月']['saved_yuan']/245;y=3-(2*i+j)
            ax.errorbar(mu,y,xerr=[[mu-lo],[hi-mu]],fmt='o',color=BLUE if j==0 else RED,capsize=5)
            SERIES.append({'source':f'CI/{typ}/{ref}','mean':mu,'low':lo,'high':hi})
            labs.append(label+' '+lab)
    ax.set(yticks=[3,2,1,0],yticklabels=labs,xlabel='验证期平均日节费及95%区间 / 元');ax.axvline(0,color=GREEN,ls='--');fig.subplots_adjust(left=.24,bottom=.24);save(fig,'消融置信区间')
    fig,axs=plt.subplots(2,2,figsize=(10,5.7))
    for ax,date in zip(axs.ravel(),DATES):
        day=int((np.datetime64(date)-np.datetime64('2025-01-01')).astype(int))
        step(ax,DATA['fixed'],BLUE,'固定电价',ls='--',source='fixed_price');step(ax,DATA['P'][day],RED,'波动电价',source='P/'+str(day))
        ax.set_ylabel('电价 /（元/kWh）');clock(ax)
    axs[0,0].legend(ncol=2,frameon=False);fig.subplots_adjust(hspace=.4,wspace=.28,bottom=.11);save(fig,'四日电价')
    for typ in ['fixed','variable']:
        policy=typ+'_q3_k17_selective';zz=np.load(FROZEN/'结果数据'/(policy+'_contracts.npz'));versions=zz['a'].reshape(334,4,144)
        obj=read(FROZEN/'结果数据'/(policy+'.json'));fig,axs=plt.subplots(4,2,figsize=(10.5,8.8))
        for row,date in enumerate(DATES):
            day=int((np.datetime64(date)-np.datetime64('2025-01-01')).astype(int));i=day-31
            for issue,start in enumerate([0,36,72,108]):
                yy=versions[i,issue,start:]*6;xx=np.arange(start,145)/6
                line(axs[row,0],xx,np.r_[yy,yy[-1]],PALETTE[issue],f'{issue*6:02d}:00',f'contract/{policy}/{day}/{issue}',drawstyle='steps-post',ls=['--','-.',':','-'][issue])
            us=[u for u in obj['updates'] if u['day']==day];diff=np.array([u['score_keep']-u['score_adjust'] for u in us])
            bb=axs[row,1].bar([6,12,18],diff,color=[GREEN if u['accepted'] else RED for u in us],width=2.7)
            assert np.allclose([b.get_height() for b in bb],diff,atol=1e-12)
            SERIES.append({'source':f'score/{policy}/{day}','y':diff.tolist()})
            axs[row,0].set_ylabel('合同功率 / kW');clock(axs[row,0]);axs[row,1].set(ylabel='候选评分 A-B / 元',xticks=[6,12,18],xlabel='发布时间 / h');axs[row,1].axhline(0,color=SKY,lw=.8)
        axs[0,0].legend(ncol=4,fontsize=8,frameon=False,bbox_to_anchor=(.5,1.28),loc='upper center')
        fig.subplots_adjust(hspace=.55,wspace=.30,top=.94,bottom=.075);save(fig,'合同调整_'+typ)
    for date in DATES:
        day=int((np.datetime64(date)-np.datetime64('2025-01-01')).astype(int));i=day-31
        fig,axs=plt.subplots(4,2,figsize=(10.5,9.2))
        for row,p in enumerate(POLICIES):
            tr=TR[p][i]
            step(axs[row,0],DATA['L'][day],BLUE,'负荷',source=f'L/{day}',scale=6)
            step(axs[row,0],DATA['V'][day],YELLOW,'光伏',source=f'V/{day}',scale=6)
            step(axs[row,0],tr[:,1],SKY,'日初合同',ls='--',source=f'{p}/{day}/q',scale=6)
            step(axs[row,0],tr[:,2],GREEN,'执行合同',source=f'{p}/{day}/a',scale=6)
            line(axs[row,1],np.arange(145)/6,np.r_[tr[0,6],tr[:,7]],PINK,'储电量',f'{p}/{day}/S')
            for lim in [1200,10800]:axs[row,1].axhline(lim,color=SKY,ls=':',lw=1)
            axs[row,0].set_ylabel('平均功率 / kW');axs[row,1].set(ylabel='储电量 / kWh',ylim=(0,12000))
            for ax in axs[row]:clock(ax)
        h,l=axs[0,0].get_legend_handles_labels();fig.legend(h,l,ncol=4,loc='upper center',bbox_to_anchor=(.5,.997),frameon=False)
        fig.subplots_adjust(hspace=.48,wspace=.30,top=.95,bottom=.075);save(fig,'指定日_'+date)
    (OUT/'绘图与来源核验.json').write_text(json.dumps({'version':read(FROZEN/'四问主方案参数.json')['version'],'palette':PALETTE,'files':FILES,'series':SERIES},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'figures':len(FILES),'series':len(SERIES)},ensure_ascii=False))
if __name__=='__main__':main()
