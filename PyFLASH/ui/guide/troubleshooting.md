# Troubleshooting

**No experiments are found, or every folder needs attention.** Give the parent folder that holds the
experiments, not one experiment. A ready experiment folder holds a `Data Analysis` folder (or a
`Results/Tables` layout). The **Status** column says what is missing.

**The groups preview shows an error.** Short names must be unique, and comparison names must match a
group's short name; the message suggests the closest match.

**A plot will not start.** The form lists what is missing in red. **Create plot** stays grey while a
run is already going; you can keep editing meanwhile.

**Image cards say there are no images.** Process the experiments again with **Import microscopy
images** on, or open an analysis saved with images.

**Excel export rejects a pattern.** The include and exclude boxes take regular expressions separated by
commas; simplify the pattern and try again.

**Something looks stale.** Save the analysis on [Export](export.md), restart PyFLASH and open it again
from [Workspace](open-data.md). Workspace choices are saved automatically and come back on restart.

**PyFLASH will not start.** Install the window extra into the same Python as PyFLASH
(`pip install "PyFLASH-analysis[ui]"`), then run `pyflash-ui`.
