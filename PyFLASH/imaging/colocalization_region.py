"""Apply the Object Colocalization Suite's distinct domain rules to full label maps."""
import numpy as np
import pandas as pd

from ObjectColocalizationSuite.metrics import intensity, spatial_curves
from ObjectColocalizationSuite import _nearest, _territory
from ObjectSegmentation import measure_objects

from .profile_roi import _area, _outlines, _polygon, _rings


class Region:
    def __init__(self,path,shape,spacing):
        self.shape=shape
        self.pitch=np.asarray(spacing if spacing is not None else np.ones(len(shape)))
        self.outlines=list(_outlines(path))
        if not self.outlines:
            raise ValueError("The region file has no area selections.")
        h,w=shape[-2:]
        self.mask=np.zeros(shape,bool)
        self.plane=np.zeros((h,w),bool)
        bounds=[]
        for roi in self.outlines:
            area=_area(roi,h,w)
            self.plane|=area
            # Whole-image intensity uses ImageJ's stack position. The territory
            # engine projects the union through depth, independent of position.
            if roi.position:
                if roi.position>(shape[0] if len(shape)==3 else 1):
                    raise ValueError(f"Region slice {roi.position} is outside the image.")
                if self.mask.ndim==3:
                    self.mask[roi.position-1]|=area
                else:
                    self.mask|=area
            else:
                self.mask|=area
            from roifile import ROI_OPTIONS
            if roi.options & ROI_OPTIONS.SPLINE_FIT:
                points=_polygon(roi)[:,::-1]
                bounds.append(np.r_[np.floor(points.min(axis=0)),np.ceil(points.max(axis=0))].astype(int))
            else:
                bounds.append([roi.top,roi.left,roi.bottom,roi.right])
        if not self.mask.any():
            raise ValueError("The selected region does not overlap any image pixels.")
        bounds=np.asarray(bounds)
        self.lo=np.maximum(0,bounds[:,:2].min(axis=0))
        self.hi=np.minimum(shape[-2:],bounds[:,2:].max(axis=0))

    def _geometry(self):
        import shapely as s
        from roifile import ROI_TYPE
        from shapely.affinity import scale
        sy,sx=self.pitch[-2:]
        parts=[]
        for roi in self.outlines:
            if roi.shape_roi_size:
                polygon=s.Polygon()
                # RegionFactory traces continuous 2D territories at quarter-pixel flatness.
                for ring in _rings(roi,tolerance=.25):
                    polygon=polygon.symmetric_difference(s.Polygon(ring))
            elif roi.roitype==ROI_TYPE.RECT:
                polygon=s.box(roi.left,roi.top,roi.right,roi.bottom)
            elif roi.roitype==ROI_TYPE.OVAL:
                # ShapeRoi traces OvalRoi.getMask(). Each occupied scan line
                # is one continuous span, with boundaries at pixel edges.
                mask=_area(roi,*self.shape[-2:])
                rows=np.flatnonzero(mask.any(axis=1))
                if not len(rows):
                    continue
                left=mask.argmax(axis=1)[rows]
                right=mask.shape[1]-mask[:,::-1].argmax(axis=1)[rows]
                polygon=s.union_all(s.box(left,rows,right,rows+1))
            else:
                polygon=s.Polygon(_polygon(roi))
            if not polygon.is_valid:
                raise ValueError("Use a region without crossing edges.")
            parts.append(polygon)
        domain=s.union_all(parts).intersection(s.box(0,0,self.shape[-1],self.shape[-2]))
        return scale(domain,sx,sy,origin=(0,0))

    def _window(self,points):
        xy=points[:,-2:]+.5-self.lo
        return xy[((xy>=0)&(xy<=self.hi-self.lo)).all(axis=1)]

    def apply(self,comparison,labels,signals,methods,radii):
        if "whole-image-intensity" in methods:
            a,b=(image[self.mask] for image in signals)
            comparison.whole=pd.DataFrame([
                dict(Direction=d,VoxelsAnalyzed=len(a),**intensity(x,y))
                for d,x,y in (("A to B",a,b),("B to A",b,a))])
        territory="territory-occupancy" in methods
        if radii is None and not territory:
            return
        axes=list("ZYX"[-len(self.shape):])
        maps=[measure_objects(a).measurements for a in labels]
        points=[table[axes].to_numpy(float) for table in maps]
        curves=[]
        parts=[]
        for i,direction in enumerate(("A to B","B to A")):
            source,target=points[i],points[1-i]
            if radii is not None:
                a,b=self._window(source),self._window(target)
                curve=spatial_curves(a,b,self.hi-self.lo,self.pitch[-2:],radii)
                curve.insert(0,"Direction",direction)
                curves.append(curve)
            if territory:
                table=self._territories(source,target,maps[i].Label.to_numpy(),maps[1-i].Label.to_numpy())
                table["Direction"]=direction
                parts.append(table)
        if curves:
            comparison.curves=pd.concat(curves,ignore_index=True)
        if parts:
            comparison.objects=comparison.objects.merge(pd.concat(parts,ignore_index=True),
                                                       on=["Direction","Label"],how="left",validate="one_to_one")

    def _territories(self,source,target,ids,partners):
        sizes=np.full(len(source),np.nan)
        owner=np.full(len(target),-1,int)
        if len(self.shape)==2 or self.shape[0]==1:
            import shapely as s
            geometry=self._geometry()
            def coords(points):
                return ((points[:,-2:]+.5)*self.pitch[-2:])[:,::-1]
            a,b=coords(source),coords(target)
            for domain in s.get_parts(geometry):
                if not domain.area:
                    continue
                valid=np.flatnonzero(s.covers(domain,s.points(a)))
                inside=s.covers(domain,s.points(b))
                if len(valid):
                    sites=a[valid]
                    if len(np.unique(sites,axis=0))!=len(sites):
                        raise ValueError("Two source centres coincide. Use the Fiji plugin for degenerate territories.")
                    if len(valid)==1:
                        sizes[valid]=domain.area
                    else:
                        voronoi=s.voronoi_polygons(s.MultiPoint(sites),extend_to=domain,ordered=True)
                        sizes[valid]=s.area(s.intersection(s.get_parts(voronoi),domain))
                    owner[inside]=valid[_nearest(b[inside],sites)[1]]
        else:
            from scipy.ndimage import label
            # The same plane is repeated through depth. Face-connected
            # components therefore have the same identity on every slice.
            islands,_=label(self.plane)
            source_ids=islands[tuple(np.floor(source[:,-2:]+.5).astype(int).T)]
            target_pixels=tuple(np.floor(target+.5).astype(int).T)
            for island in np.unique(source_ids[source_ids>0]):
                valid=np.flatnonzero(source_ids==island)
                mask=np.broadcast_to(islands==island,self.shape)
                raster=_territory(valid+1,source[valid],self.pitch,self.shape,mask)
                sizes[valid]=np.bincount(raster.ravel(),minlength=len(ids)+1)[valid+1]*self.pitch.prod()
                assigned=raster[target_pixels]
                owner[assigned>0]=assigned[assigned>0]-1
        total=np.nansum(sizes)
        placed=np.count_nonzero(owner>=0)
        assigned={}
        for index,site in enumerate(owner):
            if site>=0:
                assigned.setdefault(site,[]).append(index)
        rows=[]
        for i,value in enumerate(sizes):
            if not np.isfinite(value):
                continue
            members=assigned.get(i,[])
            expected=placed*value/total if total else np.nan
            partner=0
            if len(members):
                distances=np.linalg.norm((target[members]-source[i])*self.pitch,axis=1)
                partner=partners[members[distances.argmin()]]
            rows.append((ids[i],value,partner,len(members),expected,len(members)/expected if expected else np.nan))
        return pd.DataFrame(rows,columns=["Label","TerritorySize","TerritoryPartner","Targets","Expected","Occupancy"])
