import ij.ImagePlus;
import ij.ImageStack;
import ij.plugin.filter.GaussianBlur;
import ij.plugin.filter.RankFilters;
import ij.process.FloatProcessor;
import java.io.*;
import ocs.*;
import ocs.engine.*;

/** Capture small, deterministic reference outputs from the released plugins. */
public class SpatialReference {
    static ImagePlus image(int channel, int depth) {
        ImageStack stack = new ImageStack(40,40);
        for (int z=0; z<depth; z++) {
            short[] data = new short[1600];
            for (int k=1;k<=4;k++) {
                int x0=4+19*((k-1)%2)+channel*k;
                int y0=4+20*((k-1)/2);
                for(int y=y0;y<y0+8;y++) for(int x=x0;x<x0+8;x++)
                    data[40*y+x]=(short)(k+channel*10);
            }
            stack.addSlice("",data);
        }
        ImagePlus im=new ImagePlus("AB".substring(channel,channel+1),stack);
        im.getCalibration().pixelWidth=im.getCalibration().pixelHeight=.5;
        im.getCalibration().pixelDepth=2;
        im.getCalibration().setUnit("um");
        return im;
    }
    public static void main(String[] args) throws Exception {
        ij.Prefs.setThreads(1);
        try(PrintWriter out=new PrintWriter("spatial.csv","UTF-8")) {
            out.print("Depth,Method,Source,Label,Partner,Value,Positive\n");
            for(int depth:new int[]{1,3}) {
                ImagePlus a=image(0,depth), b=image(1,depth);
                OCSParameters opts=OCSParameters.builder(a,b).methods("cpc","distance-tolerance",
                        "volume-overlap","jaccard-dice","bounding-box","containment","territory-occupancy")
                        .bidirectional(true).agreement(false).nullModel(false).thresholdSweep(false)
                        .discovery(false).calibration(a.getCalibration()).build();
                for(EngineResult e:OCS.run(opts).engineResults()) for(DirectionKey d:e.directions())
                    for(ObjectScore s:e.scores(d))
                        out.print(depth+","+e.engineId()+","+d.sourceIndex()+","+s.sourceLabel()+","+
                                 s.partnerLabel()+","+s.value()+","+(s.isCoincident()?1:0)+"\n");
            }
        }
        try(PrintWriter out=new PrintWriter("filters.csv","UTF-8")) {
            out.print("Filter,Index,Value\n");
            for (int kind:new int[]{-1,RankFilters.MEAN,RankFilters.MEDIAN,RankFilters.MIN,
                                  RankFilters.MAX,RankFilters.VARIANCE}) {
                FloatProcessor fp=new FloatProcessor(11,11);
                for(int i=0;i<121;i++)fp.setf(i,(i*i+31*i)%43);
                if(kind==-1) new GaussianBlur().blurGaussian(fp,1,1,.0002);
                else new RankFilters().rank(fp,2,kind);
                for(int i=0;i<121;i++)out.print(kind+","+i+","+fp.getf(i)+"\n");
            }
        }
    }
}
