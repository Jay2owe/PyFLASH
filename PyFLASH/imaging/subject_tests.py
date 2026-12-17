"""FLASH desktop comparisons of subject summaries, with explicit pairing by ID."""
from itertools import combinations
import math
import numpy as np
import pandas as pd
from scipy import stats


PRESETS={
    "2-group automatic":(0,0,0),
    "2-group paired (within animal)":(1,0,0),
    "Small-N cautious (non-parametric)":(0,2,0),
    "Large-N parametric":(0,1,0),
    "Multi-group Tukey HSD":(0,1,1),
    "Multi-group Dunn's test":(0,2,2),
    "Raw p-values (no correction)":(0,0,3),
    "Focused single metric (template)":(0,0,0),
}


def signed_rank(x,y):
    """Pratt ranks with exact sign permutations for up to 25 nonzero pairs."""
    diffs=x-y
    ranks=stats.rankdata(abs(diffs))[diffs!=0]
    positive=ranks[diffs[diffs!=0]>0].sum()
    w=min(positive,ranks.sum()-positive)
    if len(ranks)<=25:
        counts=np.array([1],dtype=np.int64)
        for rank in (2*ranks).astype(int):
            counts=np.pad(counts,(0,rank))+np.pad(counts,(rank,0))
        return w,min(1.,2*counts[:int(2*w)+1].sum()/counts.sum())
    z=max(0.,abs(positive-ranks.sum()/2)-.5)/math.sqrt((ranks**2).sum()/4)
    return w,2*stats.norm.sf(z)


def pair(a,b,paired,normal):
    if normal:
        if (paired and np.ptp(b-a)==0) or (not paired and np.ptp(a)==np.ptp(b)==0):
            diff=a.mean()-b.mean()
            return ("Paired t-test" if paired else "Welch's t-test"),(np.sign(diff)*np.inf if diff else 0.),(0. if diff else 1.)
        if paired:
            return "Paired t-test",*stats.ttest_rel(a,b)
        return "Welch's t-test",*stats.ttest_ind(a,b,equal_var=False)
    if paired:
        return "Wilcoxon signed-rank",*signed_rank(a,b)
    if np.ptp(np.r_[a,b])==0:
        return "Mann-Whitney U",len(a)*len(b)/2,1.
    return "Mann-Whitney U",*stats.mannwhitneyu(a,b,method="asymptotic",use_continuity=False)


def omnibus(groups,paired,normal):
    if len(groups)==2:
        return pair(*groups,paired,normal)
    if not paired:
        if normal:
            return "One-way ANOVA",*stats.f_oneway(*groups)
        if np.ptp(np.concatenate(groups))==0:
            return "Kruskal-Wallis",0.,1.
        return "Kruskal-Wallis",*stats.kruskal(*groups)
    if not normal:
        return "Friedman test",*stats.friedmanchisquare(*groups)
    data=np.array(groups)
    k,n=data.shape
    condition=data.mean(axis=1,keepdims=True)-data.mean()
    residual=data-data.mean(axis=0)-condition
    ss=(residual**2).sum()
    if ss==0:
        raise ValueError("Repeated measures have no residual variance.")
    f=n*(condition**2).sum()*(n-1)/ss
    return "Repeated-measures ANOVA",f,stats.f.sf(f,k-1,(n-1)*(k-1))


def compare_subjects(summary,metric,paired=0,distribution=0,posthoc=0):
    """One row per subject and condition. Never pair animals by row order."""
    if distribution not in range(3) or paired not in (0,1) or posthoc not in range(4):
        raise ValueError("Unknown test setting")
    frame=summary[["Condition","AnimalName",metric]].copy()
    if frame[["Condition","AnimalName"]].isna().any().any() or frame.duplicated(["Condition","AnimalName"]).any():
        raise ValueError("Supply one measurement per animal and condition.")
    labels=list(frame.Condition.unique())
    if len(labels)<2:
        raise ValueError("At least two conditions are required.")
    if paired:
        aligned=frame.pivot(index="AnimalName",columns="Condition",values=metric)[labels]
        if not np.isfinite(aligned.to_numpy()).all():
            raise ValueError("Within animal requires every subject in every condition with a finite measurement.")
        groups=aligned.to_numpy(dtype=float).T
        if posthoc in (1,2):
            posthoc=0
    else:
        if frame.AnimalName.duplicated().any():
            raise ValueError("Repeated animal IDs require Within animal. Check subject names.")
        groups=[frame.loc[(frame.Condition==label)&np.isfinite(frame[metric]),metric].to_numpy(float)
                for label in labels]
    if min(map(len,groups))<2:
        raise ValueError("Each condition needs at least two finite subject means.")
    normal=distribution==1
    reason=("Automatic","Assumed normal","Assumed skewed")[distribution]
    if distribution==0:
        scores=[(stats.normaltest(g).statistic if np.ptp(g)>0 else 0.) if len(g)>=8 else None for g in groups]
        normal=all(v is not None and v<5.991 for v in scores)
        reason=", ".join(f"{k} K²={s:.3g}" if s is not None else f"{k} n<8"
                         for k,s in zip(labels,scores))
    rows=[]
    def add(name,test,stat,p,adjusted=None,diff=None):
        if not np.isfinite(p):
            raise ValueError(f"{test} is undefined for these measurements. Check for constant values.")
        rows.append(dict(Comparison=name,Test=test,Statistic=stat,P=p,AdjustedP=adjusted,
                         MeanDifference=diff,Metric=metric,Design="Within animal" if paired else "Unpaired",
                         Distribution=reason,Subjects=", ".join(f"{k} ({len(g)})" for k,g in zip(labels,groups))))
    k=len(labels)
    if k>2:
        add("All groups",*omnibus(groups,paired,normal))
    count=k*(k-1)//2
    if posthoc==1 and k>2:
        tukey=stats.tukey_hsd(*groups)
    if posthoc==2 and k>2:
        ranks=stats.rankdata(np.concatenate(groups))
        variance=ranks.var(ddof=1)
        means=[r.mean() for r in np.split(ranks,np.cumsum(list(map(len,groups)))[:-1])]

    for i,j in combinations(range(k),2):
        a,b=groups[i],groups[j]
        diff=b.mean()-a.mean()
        name=f"{labels[i]} vs {labels[j]}"
        if k>2 and posthoc==1:
            p=tukey.pvalue[i,j]
            add(name,"Tukey HSD",tukey.statistic[i,j],p,p,diff)
        elif k>2 and posthoc==2:
            z=(means[i]-means[j])/math.sqrt(variance*(1/len(a)+1/len(b))) if variance else 0.
            p=2*stats.norm.sf(abs(z))
            add(name,"Dunn's test",z,p,min(1.,count*p),diff)
        else:
            test,stat,p=pair(a,b,paired,normal)
            add(name,test,stat,p,min(1.,count*p) if k>2 and posthoc==0 else None,diff)
        if paired:
            se=(b-a).std(ddof=1)/math.sqrt(len(a))
            df=len(a)-1
        else:
            x,y=a.var(ddof=1)/len(a),b.var(ddof=1)/len(b)
            se=math.sqrt(x+y)
            df=(x+y)**2/(x*x/(len(a)-1)+y*y/(len(b)-1)) if se else 1
        margin=stats.t.ppf(.975,df)*se
        rows[-1].update(Group1=labels[i],Group2=labels[j],Group1Mean=a.mean(),Group2Mean=b.mean(),
                        EffectCI95Low=diff-margin,EffectCI95High=diff+margin)
    return pd.DataFrame(rows)
