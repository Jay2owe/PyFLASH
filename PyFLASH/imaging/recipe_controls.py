"""Selection and execution of the stages ticked on the FLASH pipeline screen."""
from pathlib import Path
from qtpy import QtCore as Q, QtWidgets as W

from .editor import button,combo,heading,note,row
from .recipes import ANALYSES,BUILTINS,STAGES,check_data,load_recipe,normalize,save_recipe


class Recipes:
    def build_recipes(self):
        self.extra_stages={}
        self.last_run=()
        self.recipe=combo(["Choose a recipe...",*BUILTINS,"Last run","Clear all"])
        self.recipe.setAccessibleName("Analysis recipe")
        for i,keys in enumerate(BUILTINS.values(),1):
            self.recipe.setItemData(i,"\n".join(STAGES[k] for k in keys),Q.Qt.ToolTipRole)
        self.recipe.activated.connect(self.pick_recipe)
        self.recipe_help=note("Tick stages to include them in Run. Click a stage name to open it now.")
        self.recipe_help.setTextFormat(Q.Qt.PlainText)
        save=button("Save selection...",self.save_recipe)
        save.setToolTip("Save selection as recipe...")
        actions=row(self.recipe,button("Open recipe...",self.open_recipe),save)
        actions.layout().setStretch(0,1)
        return actions

    def stage_button(self,key,control):
        check=W.QCheckBox()
        check.setFixedWidth(check.sizeHint().width())
        check.setAccessibleName("Run "+STAGES[key])
        check.setToolTip("Include "+STAGES[key]+" when you choose Run")
        self.extra_stages[key]=check
        check.toggled.connect(self.custom_selection)
        field=row(check,control)
        field.layout().setStretch(1,1)
        return field

    def custom_selection(self,*_):
        self.recipe.setCurrentIndex(0)
        self.recipe_help.setText("Tick stages to include them in Run. Click a stage name to open it now.")

    def reset_recipes(self):
        self.last_run=()
        for c in self.extra_stages.values():
            c.setChecked(False)
        self.custom_selection()

    def stages(self):
        active={ANALYSES[i] for i in self.selected()}
        active.update(k for k,c in self.extra_stages.items() if c.isChecked())
        return tuple(k for k in STAGES if k in active)

    def pick_recipe(self,index):
        if not index:
            return
        name=self.recipe.itemText(index)
        if name=="Clear all":
            self.clear()
        elif name=="Last run" and not self.last_run:
            self.custom_selection()
            self.workspace.fail("Run a recipe on these images first.")
        else:
            self.apply_recipe(name, self.last_run if name=="Last run" else BUILTINS[name])

    def apply_recipe(self,name,keys):
        keys=normalize(keys)
        w=self.workspace
        if any(w.excluded.values()):
            self.custom_selection()
            w.fail("Save your reviewed labels before changing recipes.")
            return
        for key,check in self.extra_stages.items():
            with Q.QSignalBlocker(check):
                check.setChecked(key in keys)
        indices={i for i,k in enumerate(ANALYSES) if k in keys}
        previous=self.selected()
        self.set_selection(indices)
        self.change_focus(1 if indices=={1} else max(indices-{1},default=0))
        if indices and indices!=previous:
            w.invalidate()
        w.next.setEnabled(bool(indices))
        w.next.setText("Measure intensity" if indices=={1} else "Next - "+w.stages[w.next_stage(0,1)])
        self.recipe.setCurrentIndex(max(0,self.recipe.findText(name)))
        self.recipe_help.setText(f"{name} · {len(keys)} stages selected. Existing settings are retained.")
        w.message("Review the selected stages, then choose Run.")

    def open_recipe(self):
        path=W.QFileDialog.getOpenFileName(self,"Open recipe","","Analysis recipes (*.json)")[0]
        if path:
            try:
                self.apply_recipe(Path(path).stem,load_recipe(path))
            except (OSError,ValueError) as exc:
                self.workspace.fail(exc)

    def save_recipe(self):
        try:
            keys=normalize(self.stages())
            path=W.QFileDialog.getSaveFileName(self,"Save selection as recipe","","Analysis recipes (*.json)")[0]
            if path:
                if not path.lower().endswith(".json"):
                    path+=".json"
                save_recipe(path,keys)
                self.workspace.message("Saved the stage selection. Save the project to keep detailed settings.")
        except (OSError,ValueError) as exc:
            self.workspace.fail(exc)

    def check_inputs(self):
        d=W.QDialog(self)
        d.setWindowTitle("Check my data")
        d.resize(720,435)
        layout=W.QVBoxLayout(d)
        layout.addWidget(heading("Check my data"))
        plan=self.stages()
        layout.addWidget(note(" → ".join(STAGES[k] for k in plan) or "No stages selected"))
        rows=check_data(self.workspace,plan)
        table=W.QTableWidget(len(rows),3)
        table.setHorizontalHeaderLabels(["Status","Check","Details"])
        table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        table.verticalHeader().hide()
        table.setAlternatingRowColors(True)
        for i,values in enumerate(rows):
            for j,text in enumerate(values):
                table.setItem(i,j,W.QTableWidgetItem(text))
        for j in (0,1):
            table.resizeColumnToContents(j)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setSectionResizeMode(W.QHeaderView.ResizeToContents)
        layout.addWidget(table)
        layout.addWidget(note("Checks cover loaded images and current settings. Export destinations are chosen separately."))
        layout.addWidget(button("Close",d.accept))
        self.dialog=d
        d.open()
        table.resizeRowsToContents()

    def run_stages(self):
        w=self.workspace
        keys=self.stages()
        for level,_,message in check_data(w,keys):
            if level=="Fix":
                w.fail(message)
                return
        active=self.selected()
        if any(w.excluded.values()) and set(keys).intersection({"CreateBin","DrawROIs","Deconvolution","Spectral"}):
            w.fail("Save your reviewed labels before preparing images.")
            return
        for key in ("CreateBin","DrawROIs","Deconvolution","Spectral","SplitMerge"):
            if key not in keys:
                continue
            if key in ("Spectral","Deconvolution"):
                if not w.prepare_stage("Restore detection channel" if key=="Deconvolution" else "Spectral Decontamination (Experimental)"):
                    return
                self.apply_recipe("Current recipe",keys)
            else:
                if key=="CreateBin":
                    from .setup_dialog import Setup
                    d=Setup(w)
                elif key=="DrawROIs":
                    from .region_dialog import Regions
                    d=Regions(w)
                else:
                    from .presentation_dialog import Presentation
                    d=Presentation(w)
                if not self.review_stage(d):
                    return
        if 4 in active and any(len(w.lines.get(i,[]))<2 for i in range(len(w.fields))):
            from .line_dialog import LineDialog
            if not self.review_stage(LineDialog(w)):
                return
        if active and w.run_result is None:
            w.measure()
            if w.run_result is None:
                return
        if active:
            w.goto(3 if w.run_result.segmentation else 4)
        if "Aggregation" in keys:
            from .aggregation_dialog import AggregationDialog
            if not self.review_stage(AggregationDialog(w)):
                return
        if "Statistics" in keys:
            from .statistics_dialog import Statistics
            before=w.latest_stats
            self.review_stage(Statistics(w))
            if before is w.latest_stats:
                return
        if "Excel" in keys:
            from .excel_dialog import ExcelDialog
            if not self.review_stage(ExcelDialog(w)):
                return
        if "RepresentativeFigure" in keys and w.choose_figure() is None:
            return
        self.last_run=keys
        self.recipe_help.setText("Completed selection. Use Last run to select these stages again.")

    def review_stage(self,d):
        self.dialog=d
        return bool(d.exec_())
