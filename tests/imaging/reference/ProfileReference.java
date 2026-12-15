import ij.ImagePlus;
import ij.ImageStack;
import java.io.PrintWriter;
import java.util.Collections;
import oip.ObjectIntensityProfiling;
import oip.profile.ObjectProfileResult;

public class ProfileReference {
    static ImagePlus stack(boolean signal) {
        ImageStack planes=new ImageStack(24,24);
        for(int z=0;z<3;z++) {
            short[] data=new short[24*24];
            for(int i=0;i<4;i++) {
                int x0=2+12*(i%2),y0=2+12*(i/2);
                for(int y=y0;y<y0+8;y++) for(int x=x0;x<x0+8;x++)
                    data[24*y+x]=(short)(signal?1+x+3*y+z*z:i+1);
            }
            planes.addSlice("",data);
        }
        ImagePlus result=new ImagePlus(signal?"Signal":"Labels",planes);
        result.getCalibration().pixelDepth=2;
        result.getCalibration().setUnit("um");
        return result;
    }
    static void emit(PrintWriter out,int label,String name,double[] values) {
        for(int i=0;i<values.length;i++)out.print(label+","+name+","+i+","+values[i]+"\n");
    }
    public static void main(String[] args) throws Exception {
        try(PrintWriter out=new PrintWriter("profiles.csv","UTF-8")) {
            out.print("Label,Axis,Bin,Mean\n");
            for(ObjectProfileResult r:ObjectIntensityProfiling.run(stack(false),
                    Collections.singletonMap("Signal",stack(true))).getProfiles()) {
                ObjectProfileResult.PartnerProfiles p=r.byPartner.get("Signal");
                emit(out,r.label,"radial",p.radialRaw);
                emit(out,r.label,"angle",p.angularRaw);
                emit(out,r.label,"shell",p.shellRaw);
            }
        }
    }
}
