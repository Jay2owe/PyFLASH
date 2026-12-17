"""Aggregate plots for measured object profiles and fitted shape classes."""
from io import BytesIO
import textwrap

import numpy as np

from .workflow import IDENTITY


AXES={"radial":"Radial","X":"Marginal X","Y":"Marginal Y","Z":"Marginal Z",
      "PC1":"Principal major","PC2":"Principal minor","PC3":"Principal third",
      "angle":"Angular","shell":"Shell intensity","shell_overlap":"Shell overlap"}
COLORS=("#1f77b4","#d62728","#2ca02c","#9467bd","#ff7f0e","#17becf","#8c564b","#bcbd22")


def panels(result):
    """Yield (scope, title, axis, filename stem, data) for each populated panel."""
    means=result.tables.get("profile_means")
    if means is None or means.empty:
        return
    overlaps=result.tables.get("shell_overlap")
    shells={} if overlaps is None else dict(iter(overlaps.groupby(IDENTITY,sort=False)))
    for i,(key,field) in enumerate(means.groupby(IDENTITY,sort=False),1):
        scope=f"{i}    "+" / ".join(dict.fromkeys(map(str,key)))
        for axis,title in AXES.items():
            if axis=="shell_overlap" and key in shells:
                group=shells[key]
                data=group.groupby([*IDENTITY,"Channel","Reference","Bin"],as_index=False).agg(
                    Value=("Overlap","mean"),Deviation=("Overlap","std"),Count=("Overlap","count"))
                data["Axis"]=axis
                yield scope,title,axis,f"OIP_{i:04d}__ShellOverlap",points(data.rename(columns={"Channel":"Series"}))
                continue
            part=field[field.Axis==axis]
            if part.empty:
                continue
            data=part.rename(columns={"Channel":"Series","Normalized":"Value",
                                      "NormalizedSD":"Deviation","NormalizedObjects":"Count"})
            yield scope,title,axis,f"OIP_{i:04d}__{title.replace(' ','')}",points(data)
    classes=result.tables.get("profile_class_means")
    if classes is not None:
        for i,((channel,axis),part) in enumerate(classes.groupby(["Channel","Axis"],sort=False),1):
            if part.empty:
                continue
            data=part.rename(columns={"Mean":"Value","SD":"Deviation","Objects":"Count"})
            data["Series"]="Class "+data.ProfileClass.astype(int).astype(str)
            title=AXES[axis]
            yield f"Shape classes / {channel}",title,axis,f"OIP_Classes_{i:04d}__{title.replace(' ','')}",points(data)


def points(data):
    """Positions and standard errors follow Fiji ProfileAggregator.axisAt and BinStats."""
    data=data.sort_values("Bin",kind="stable").copy()
    pos=(data.Bin+.5)/(data.Bin.max()+1)
    axis=data.Axis.iloc[0]
    data["Position"]=pos if axis in ("radial","shell","shell_overlap") else pos*360 if axis=="angle" else 2*pos-1
    data["SEM"]=data.Deviation/np.sqrt(data.Count.where(data.Count>1))
    return data


def render(panel):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    scope,title,axis,_,data=panel
    labels=["\n".join(textwrap.wrap(str(name),17)) for name in data.Series.unique()]
    lines=sum(label.count("\n")+1 for label in labels)
    fig=Figure(figsize=(8.4,max(4.7,1.7+.28*lines)),dpi=130,facecolor="white")
    canvas=FigureCanvasAgg(fig)
    ax=fig.add_subplot()
    fig.subplots_adjust(left=.115,right=.755,bottom=.16,top=.83)
    for i,(name,series) in enumerate(data.groupby("Series",sort=False)):
        color=COLORS[i%len(COLORS)]
        x=series.Position.to_numpy(float)
        y=series.Value.to_numpy(float)
        err=series.SEM.to_numpy(float)
        label=labels[i]
        ax.plot(x,y,color=color,label=label,marker=("o","s","^","D")[i%4],
                markersize=4 if i==0 else 3,linewidth=1.7,linestyle=("-","--","-.",":")[i%4])
        valid=np.isfinite(err)&np.isfinite(y)
        if valid.any():
            ax.errorbar(x[valid],y[valid],yerr=err[valid],fmt="none",ecolor=color,capsize=2,linewidth=1)
    if not data.Value.notna().any():
        ax.text(.5,.5,"No finite measurements",ha="center",va="center",transform=ax.transAxes)
    ax.set_xlabel("Normalised radius (0 = centre)" if axis in ("radial","shell","shell_overlap")
                  else "Angle (degrees)" if axis=="angle" else "Normalised position (centre = 0)")
    ax.set_ylabel("Mean overlap coefficient" if axis=="shell_overlap" else "Mean intensity (normalised)")
    ax.set_title(title,loc="left",weight="bold",pad=10)
    fig.text(.115,.952,textwrap.shorten(scope,width=85,placeholder="…"),fontsize=9,color="#425463")
    ax.legend(loc="upper left",bbox_to_anchor=(1,1),frameon=False,fontsize=9)
    ax.grid(axis="y",alpha=.18)
    ax.spines["right"].set_visible(False)
    ax.spines["top"].set_visible(False)
    ax.set_axisbelow(True)
    output=BytesIO()
    canvas.print_png(output,metadata={"Title":f"{scope} / {title}"})
    return output.getvalue()


def save_panels(result,folder):
    for panel in panels(result):
        folder.mkdir(exist_ok=True)
        stem=panel[3]
        with (folder/(stem+".png")).open("xb") as handle:
            handle.write(render(panel))
        panel[-1].to_csv(folder/(stem+".csv"),mode="x",index=False)
