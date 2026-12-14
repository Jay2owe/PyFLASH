from pathlib import Path
import PyFLASH.plotting as P
from example_data import build_example_data

folder = Path("model_examples").resolve()
folder.mkdir(exist_ok=True)
exp = build_example_data(fig_path=str(folder)).experiment
associations = {"Intensity": {"x": "x1", "y": "Signal"},
                "Count": {"x": "x1", "y": "Marker1_Count"}}
fig = P.plot_association_coefficients(
    exp, associations=associations, factor="Condition", reference="A",
    bootstrap_resamples=100, random_state=17, save=False)
fig.savefig(folder / "plot_association_coefficients.svg", bbox_inches="tight")
fig = P.plot_coefficient_contrast(
    exp, x="x1", y=["Signal", "Marker1_Count"], factor="Condition",
    reference="A", save=False)
fig.savefig(folder / "plot_coefficient_contrast.svg", bbox_inches="tight")
P.plot_correlation_pipeline(
    exp, data_cols=["x1", "Signal", "Marker1_Count"],
    gate="p", max_regressions=1, save=True)
