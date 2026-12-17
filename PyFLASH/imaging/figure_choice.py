"""Choose one unambiguous numeric value per field for representative selection."""
import numpy as np
from qtpy import QtWidgets as W
from .editor import button,combo,heading,note,row
from .workflow import IDENTITY


def measurements(result,fields):
    options={}
    if result is None:
        return options

    def collect(data,prefix,keys):
        if not set(keys)<=set(data):
            return
        ids=list(data[keys].itertuples(index=False,name=None))
        wanted=[f.key[:len(keys)] for f in fields]
        if len(ids)!=len(set(ids)) or set(ids)!=set(wanted) or len(wanted)!=len(set(wanted)):
            return
        for column in data.select_dtypes(include="number"):
            if column in ("Frame","ChannelIndex","z","Z","Label"):
                continue
            lookup=dict(zip(ids,data[column]))
            if data[column].isna().any():
                continue
            values=[float(lookup[key]) for key in wanted]
            if np.isfinite(values).all():
                options[prefix+column]=values

    collect(result.fields,"",IDENTITY)
    for table,frame in result.tables.items():
        if table in ("objects","planes","combined","intensity_subjects"):
            continue
        if table=="intensity_fields":
            for (region,channel),part in frame.groupby(["Region","ChannelName"],sort=False):
                collect(part,f"{region} / {channel} / ",IDENTITY[:3])
        else:
            collect(frame,table+" / ",IDENTITY)
    return options


class FigureChoice(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.setWindowTitle("Representative Image Figure - Statistic")
        self.resize(770,355)
        self.metrics=measurements(w.current_result() if w.run_result is not None else None,w.fields)
        layout=W.QVBoxLayout(self)
        layout.addWidget(note("Statistic   /   Conditions   /   Select Images   /   Display Ranges   /   Layout   /   Build"))
        layout.addWidget(heading("Guiding Statistic"))
        self.options=[]
        cards=W.QHBoxLayout()
        layout.addLayout(cards)
        for title,detail in (("Quick","Mean of the brightest 1% of pixels in each channel."),
                             ("Existing result","Rank candidates by a measured column from these fields."),
                             ("None","Select images manually without a guiding statistic.")):
            box=W.QGroupBox()
            column=W.QVBoxLayout(box)
            radio=W.QRadioButton(title)
            self.options.append(radio)
            column.addWidget(radio)
            column.addWidget(note(detail))
            cards.addWidget(box)
        self.buttons=W.QButtonGroup(self)
        for i,b in enumerate(self.options):
            self.buttons.addButton(b,i)
        self.options[0].setChecked(True)
        self.options[1].setEnabled(bool(self.metrics))
        form=W.QFormLayout()
        layout.addLayout(form)
        self.column_box=combo(self.metrics or ["Measure the images first"])
        self.column_box.setEnabled(False)
        self.options[1].toggled.connect(self.column_box.setEnabled)
        self.name=W.QLineEdit()
        self.name.setPlaceholderText("Optional name for the figure and saved project")
        form.addRow("Existing result",self.column_box)
        form.addRow("Save name",self.name)
        layout.addWidget(note("Each choice has one finite value per field. The editor shows whole images, including "
                              "when the measurement used a drawn region. Choose Save project there to keep your picks."))
        layout.addStretch()
        layout.addWidget(row(button("Cancel",self.reject),button("Assign conditions",self.accept,True)))

    def selection(self):
        import re
        name=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",self.name.text()).strip(" .")
        key=self.column_box.currentText() if self.options[1].isChecked() else None
        return dict(name=name,manual=self.options[2].isChecked(),column=key,values=self.metrics.get(key))
