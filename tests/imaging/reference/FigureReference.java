package flash.pipeline.representative;

import flash.pipeline.bin.BinConfig;
import ij.IJ;
import ij.ImagePlus;
import java.io.File;
import java.util.Arrays;

/** Use the released FLASH renderer with a selected whole field and fixed ranges. */
public final class FigureReference {
    static void recommend(String[] args) throws Exception {
        java.util.LinkedHashMap<String,java.util.List<RepresentativeSeries>> groups=new java.util.LinkedHashMap<>();
        RepresentativeStatTable table=new RepresentativeStatTable();
        for(int i=2; i<args.length; i+=4) {
            int index=(i-2)/4;
            String id=RepresentativeStatTable.seriesIdForIndex(index);
            String group=args[i], subject=args[i+1], section=args[i+2];
            table.putValue(id,index,index+1,section,subject,group,"","", "Count",Double.parseDouble(args[i+3]));
            groups.computeIfAbsent(group,key->new java.util.ArrayList<>()).add(
                new RepresentativeSeries(id,index,index+1,section,subject,group,"","",null,
                java.util.Collections.emptyList(),null,null,RepresentativeSeries.PreviewSource.GENERATED,false));
        }
        java.lang.reflect.Method method=RepresentativeSelectionPanel.class.getDeclaredMethod(
            "recommendedSeriesIdsByCondition",java.util.LinkedHashMap.class,RepresentativeStatTable.class);
        method.setAccessible(true);
        java.util.Map<?,?> picks=(java.util.Map<?,?>)method.invoke(null,groups,table);
        try(java.io.PrintWriter writer=new java.io.PrintWriter(args[1],"UTF-8")) {
            for(Object id:picks.values()) writer.println(id);
        }
    }

    public static void main(String[] args) throws Exception {
        if(args[0].equals("recommend")) {
            recommend(args);
            return;
        }
        File input=new File(args[0]);
        File output=new File(args[1]);
        String condition=args[2];
        ImagePlus image=IJ.openImage(input.getAbsolutePath());
        if (image.getNChannels()!=2 || image.getNSlices()!=5) throw new AssertionError(image);
        BinConfig config=new BinConfig();
        config.channelNames.addAll(Arrays.asList("Nuclei","Signal"));
        config.channelColors.addAll(Arrays.asList("Blue","Magenta"));
        config.channelMinMax.addAll(Arrays.asList(args[3],args[4]));
        RepresentativeSeries series=new RepresentativeSeries(
            RepresentativeStatTable.seriesIdForIndex(0),0,1,image.getTitle(),
            args[5],condition,"LH","SCN",null,
            Arrays.asList(new RepresentativeSeries.ChannelThumbnail(0,"Nuclei",null,null),
                          new RepresentativeSeries.ChannelThumbnail(1,"Signal",null,null)),
            null,null,RepresentativeSeries.PreviewSource.GENERATED,false);
        File folder=RepresentativePreviewRenderer.exportWithFigurePanelBuilderForTests(
            input.getParent(),config,new RepresentativeFigureConfig(),series,image,input,output,"Counts");
        if (!new File(folder,"figure.png").isFile()) throw new AssertionError(folder);
    }
}
