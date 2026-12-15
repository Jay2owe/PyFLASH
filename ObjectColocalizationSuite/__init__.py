"""Directional measurements on object labels. Values of zero denote background."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ObjectSegmentation import measure_objects, _image, _spacing
from .metrics import intensity, spatial_curves

__version__="0.1.0.dev0"
METHODS=("cpc","distance-tolerance","volume-overlap","jaccard-dice","containment",
         "bounding-box","territory-occupancy","whole-image-intensity","per-object-intensity",
         "cross-g","cross-k","cross-l","cross-pair-correlation")


@dataclass
class Comparison:
    objects: pd.DataFrame
    pairs: pd.DataFrame
    curves: pd.DataFrame
    whole: pd.DataFrame
    territories: dict
    settings: dict
    skipped: dict

    def to_dataframe(self,table="objects"):
        if table not in ("objects","pairs","curves","whole"):
            raise ValueError("Choose objects, pairs, curves or whole")
        return getattr(self,table).copy()

    def to_csv(self,path=None,*,table="objects"):
        return self.to_dataframe(table).to_csv(path,index=False,mode="x")

    def agreement(self):
        calls=self.objects[["Coincident","Near","OverlapPass","JaccardPass"]]
        return pd.DataFrame({a:{b:(calls[a]==calls[b]).mean() for b in calls} for a in calls})

    def threshold_sweep(self,metric,values):
        if metric not in ("Jaccard","VolumeOverlap","Distance","BoxOverlap","Occupancy","Dice"):
            raise ValueError("Choose a numeric colocalization metric")
        rows=[]
        for d,frame in self.objects.groupby("Direction"):
            valid=frame[metric].dropna()
            for limit in values:
                passed=valid<=limit if metric=="Distance" else valid>=limit
                rows.append((d,limit,len(valid),int(passed.sum()),passed.mean()))
        return pd.DataFrame(rows,columns=["Direction","Threshold","Valid","Positive","Fraction"])


def _nearest(source,target):
    if not len(target):
        return np.full(len(source),np.nan),np.zeros(len(source),int)
    tree=cKDTree(target)
    dist,indices=tree.query(source,k=2)
    # Sorted label order breaks an exact geometric tie.
    ties=dist[:,0]==dist[:,1]
    for i in np.flatnonzero(ties):
        indices[i,0]=np.argmin(np.sum((target-source[i])**2,axis=1))
    return dist[:,0],indices[:,0]


def _territory(labels,centers,pitch,shape,roi):
    out=np.zeros(shape,labels.dtype)
    if not len(labels):
        return out
    for start in range(0,out.size,65536):
        stop=min(start+65536,out.size)
        flat=np.arange(start,stop)
        if roi is not None:
            flat=flat[roi.ravel()[flat]]
        pts=np.stack(np.unravel_index(flat,shape),axis=1)
        out.ravel()[flat]=labels[_nearest(pts*pitch,centers*pitch)[1]]
    return out


def _areas(centers,pitch,shape):
    """Clip a rectangular image by the Voronoi half-planes of each 2D site."""
    points=(centers+.5)*pitch
    h,w=np.array(shape)*pitch
    tree=cKDTree(points)
    for i,center in enumerate(points):
        poly=np.array([[0,0],[h,0],[h,w],[0,w]])
        k=min(len(points),16)
        start=0
        while len(poly):
            distances,indices=tree.query(center,k=np.arange(start+1,k+1))
            for d,j in zip(distances,indices):
                if j==i:
                    continue
                if d==0:
                    if j<i:
                        poly=np.empty((0,2))
                        break
                    continue
                signed=(poly-(center+points[j])*.5)@(points[j]-center)
                if signed.max()<=0:
                    continue
                kept=[]
                for v,side in enumerate(signed):
                    if (side<=0)!=(signed[v-1]<=0):
                        kept.append(poly[v]+(poly[v-1]-poly[v])*side/(side-signed[v-1]))
                    if side<=0:
                        kept.append(poly[v])
                poly=np.array(kept)
                if not len(poly):
                    break
            if k==len(points) or not len(poly) or distances[-1]>2*np.linalg.norm(poly-center,axis=1).max():
                break
            start,k=k,min(2*k,len(points))
        if len(poly):
            y,x=poly.T
            yield abs(x@np.roll(y,1)-y@np.roll(x,1))/2
        else:
            yield 0.


def _map(result):
    table=result.measurements
    ndim=result.labels.ndim
    center=table[list("ZYX"[-ndim:])].to_numpy(float)
    lo=table[["BZ","BY","BX"][-ndim:]].to_numpy(int)
    hi=lo+table[["B-depth","B-height","B-width"][-ndim:]].to_numpy(int)
    return table.Label.to_numpy(),table.Voxels.to_numpy(),center,lo,hi


def _direction(a,b,source,target,pitch,direction,tolerance,overlap,jaccard,containment,
               signals,thresholds,territory,roi,radii,edge):
    ids,sizes,centers,lo,hi=_map(source)
    others,volumes,points,blo,bhi=_map(target)
    distances,near=_nearest(centers*pitch,points*pitch)
    at=b[tuple(np.floor(centers+.5).astype(int).T)]
    hit=(a!=0)&(b!=0)
    links=[[] for _ in ids]
    pair_rows=[]
    if hit.any():
        pairs,counts=np.unique(np.column_stack([np.searchsorted(ids,a[hit]),np.searchsorted(others,b[hit])]),
                               axis=0,return_counts=True)
        for (i,j),count in zip(pairs,counts):
            links[i].append((count,j))
            pair_rows.append((direction,ids[i],others[j],count))
    territory_map=None
    if territory:
        territory_map=_territory(ids,centers,pitch,a.shape,roi)
        area,counts=np.unique(territory_map,return_counts=True)
        size=dict(zip(area,counts))
        occupied=territory_map[tuple(np.floor(points+.5).astype(int).T)]
        assigned=dict(zip(*np.unique(occupied,return_counts=True)))
        total=np.count_nonzero(territory_map)
        if roi is None and a.ndim==2:
            size=dict(zip(ids,_areas(centers,pitch,a.shape)))
            total=np.prod(a.shape)*np.prod(pitch)
            occupied=ids[_nearest(points*pitch,centers*pitch)[1]] if len(ids) else np.zeros(len(points),int)
            assigned=dict(zip(*np.unique(occupied,return_counts=True)))
        else:
            size={k:v*np.prod(pitch) for k,v in size.items()}
            total*=np.prod(pitch)
        members={}
        for idx,owner in enumerate(occupied):
            members.setdefault(owner,[]).append(idx)
    rows=[]
    for i,label in enumerate(ids):
        best=max(links[i],default=(0,0),key=lambda x:(x[0],-x[1]))
        shared,j=best
        match=others[j] if shared else 0
        v=volumes[j] if shared else 0
        fraction=100*sum(n for n,_ in links[i])/sizes[i]
        jac=shared/(sizes[i]+v-shared)
        cls=("disjoint" if not shared else "source_inside_target" if 100*shared>=containment*sizes[i]
             else "target_inside_source" if 100*shared>=containment*v else "partial")
        boxes=np.prod(np.maximum(0,np.minimum(hi[i],bhi)-np.maximum(lo[i],blo)),axis=1)
        box=boxes.max(initial=0)
        row=dict(Direction=direction,Label=label,CentroidPartner=at[i],Coincident=bool(at[i]),
                 Nearest=others[near[i]] if len(others) else 0,Distance=distances[i],
                 Near=distances[i]<=tolerance,Partner=match,Shared=shared,
                 VolumeOverlap=fraction,OverlapPass=fraction>=overlap,
                 Jaccard=jac,JaccardPass=jac>=jaccard,Dice=2*shared/(sizes[i]+v),
                 Containment=cls,BoxPartner=others[boxes.argmax()] if box else 0,
                 BoxOverlap=100*box/np.prod(hi[i]-lo[i]))
        if territory:
            measure=size.get(label,0)
            expected=measure*np.count_nonzero(occupied)/total if total else np.nan
            found=assigned.get(label,0)
            candidates=members.get(label,[])
            closest=min(candidates,key=lambda k:np.linalg.norm((centers[i]-points[k])*pitch)) if candidates else None
            row.update(TerritorySize=measure,TerritoryPartner=others[closest] if closest is not None else 0,
                       Targets=found,Expected=expected,
                       Occupancy=found/expected if expected>0 else np.nan)
        if signals is not None:
            bounds=tuple(slice(l,h) for l,h in zip(lo[i],hi[i]))
            mask=a[bounds]==label
            row.update(intensity(*(s[bounds][mask] for s in signals),thresholds=thresholds))
        rows.append(row)
    curves=None
    if radii is not None:
        curves=spatial_curves(centers,points,a.shape,pitch,radii,edge=edge)
        curves.insert(0,"Direction",direction)
    return rows,pair_rows,territory_map,curves


def compare(a,b,*,spacing_um=None,signals=None,thresholds=None,tolerance=5,overlap=30,
            jaccard=.5,containment=98,territory=True,roi=None,radii=None,edge="translation",permutations=0,seed=0,block=5):
    """Compare aligned YX or ZYX maps in both directions. Spatial curves project to XY."""
    for data in (a,b):
        calibration=getattr(data,"calibration",None)
        if calibration is not None:
            if spacing_um is not None and not np.array_equal(calibration,spacing_um):
                raise ValueError("Label map spacing disagrees")
            spacing_um=calibration
    if (not np.isfinite([tolerance,overlap,jaccard,containment]).all() or tolerance<0 or
            not 0<=overlap<=100 or not 0<=jaccard<=1 or not 0<=containment<=100):
        raise ValueError("Check distance, overlap, Jaccard and containment limits")
    a,b=(_image(getattr(x,"labels",x)) for x in (a,b))
    if a.shape!=b.shape:
        raise ValueError("Label shapes disagree")
    pitch=_spacing(a.shape,spacing_um)
    if roi is not None:
        roi=np.asarray(roi)
        if roi.shape!=a.shape or roi.dtype.kind!="b" or not roi.any():
            raise ValueError("Use an aligned, nonempty boolean region")
        if radii is not None and not roi.all():
            raise ValueError("Spatial curves require a full rectangular window")
        a,b=np.where(roi,a,0),np.where(roi,b,0)
    maps=[measure_objects(x) for x in (a,b)]
    whole=[]
    skipped={}
    if signals is not None:
        signals=tuple(_image(x) for x in signals)
        if len(signals)!=2 or any(x.shape!=a.shape for x in signals):
            raise ValueError("Two aligned raw signals required")

    else:
        skipped.update(dict.fromkeys(METHODS[7:9],"Requires raw intensities"))
    if radii is None:
        skipped.update(dict.fromkeys(METHODS[9:],"Specify XY radii"))
    if not territory:
        skipped["territory-occupancy"]="Disabled"
    rows,pairs,territories,curves=[],[],{},[]
    for i,d in enumerate(("A to B","B to A")):
        source,target=maps[i],maps[1-i]
        ordered=signals if signals is None or not i else signals[::-1]
        limits=thresholds if thresholds is None or not i else thresholds[::-1]
        if ordered is not None:
            values=intensity(*(x if roi is None else x[roi] for x in ordered),thresholds=limits)
            if permutations:
                from .randomization import block_test
                values.update(block_test(*ordered,roi=roi,permutations=permutations,block=block,seed=seed))
            whole.append(dict(Direction=d,**values))
        r,p,t,c=_direction(source.labels,target.labels,source,target,pitch,d,tolerance,overlap,
                           jaccard,containment,ordered,limits,territory,roi,radii,edge)
        rows.extend(r)
        pairs.extend(p)
        if t is not None:
            territories[d]=t
        if c is not None:
            curves.append(c)
    columns="Direction Label CentroidPartner Coincident Nearest Distance Near Partner Shared VolumeOverlap OverlapPass Jaccard JaccardPass Dice Containment BoxPartner BoxOverlap".split()
    table=pd.DataFrame(rows) if rows else pd.DataFrame(columns=columns)
    settings=dict(spacing_um=pitch.tolist() if spacing_um is not None else None,tolerance=tolerance,
                  overlap=overlap,jaccard=jaccard,containment=containment,edge=edge,
                  radii=None if radii is None else list(radii),thresholds=thresholds,territory=territory,
                  permutations=permutations,seed=seed,block=block)
    return Comparison(table,pd.DataFrame(pairs,columns=["Direction","Label","Partner","Shared"]),
                      pd.concat(curves,ignore_index=True) if curves else pd.DataFrame(),
                      pd.DataFrame(whole),territories,settings,skipped)


def demo_data():
    a=np.zeros((40,40),np.int32)
    b=a.copy()
    for i,(y,x) in enumerate([(4,4),(4,23),(24,4),(24,23)],1):
        a[y:y+8,x:x+8]=i
        b[y:y+8,x+i:x+i+8]=i+10
    return a,b

from .randomization import randomize
