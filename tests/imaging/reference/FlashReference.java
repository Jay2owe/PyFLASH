import flash.api.Flash;
import ij.IJ;
import ij.ImagePlus;
import java.io.File;

/** Read the public synthetic two-channel FLASH example, never a private project. */
public final class FlashReference {
    public static void main(String[] args) throws Exception {
        ImagePlus image = IJ.openImage(args[0]);
        ImagePlus detection = Flash.selectStack(image, 1, 1);
        ImagePlus signal = Flash.selectStack(image, 2, 1);
        Flash.ObjectResult objects = Flash.countObjects(detection, 100);
        Flash.ObjectResult measured = Flash.measureObjects(objects.labels, signal);
        if (measured.count != 9) throw new AssertionError(measured.count);
        measured.toCsv(new File(args[1], "measurements.csv"));
        IJ.saveAsTiff(objects.labels, new File(args[1], "labels.tif").getAbsolutePath());
        System.out.println("Object count " + measured.count);
    }
}
