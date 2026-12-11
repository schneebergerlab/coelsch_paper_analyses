# coelsch: Platform-agnostic single-cell analysis of meiotic recombination

Analysis code for the manuscript by Parker, Amar, Freudigmann et al. It covers the benchmarking of
single-nucleus libraries of Col-0 × L*er* pollen (10x scATAC, 10x scRNA, BD scRNA, Takara scWGA), the simulations of
crossover detection, and the analysis of the diversity panel.

The tools themselves are in their own repositories:
[coelsch](https://www.github.com/schneebergerlab/coelsch) and
[coelsch_mapping_pipeline](https://www.github.com/schneebergerlab/coelsch_mapping_pipeline).

## Contents

| Path | Content |
|---|---|
| `simulations/Snakefile`, `simulations/scripts/` | Simulation workflow: simulate, clean, predict and score against the ground truth |
| `notebooks/library_analyses.ipynb` | Library QC, artefact filtering, crossover numbers and recombination landscapes (Fig. 1C–F, Fig. 2, Supplementary Figs. 1–5, Table 1, Supplementary Table 1) |
| `notebooks/simulations_and_diversity_panel.ipynb` | Simulations and diversity panel (Fig. 3–5, Supplementary Figs. 6–9) |
| `compose_figures.py` | Assembles the figure panels written by the notebooks into the manuscript figures |
| `environment.yml` | Conda environment in which the notebooks and simulations were run |

## Software

The analyses were run before the tools were renamed, so the code imports `snco`, the earlier name of `coelsch`.
For your own analyses, we recommend using the latest versions.

- snco v0.6.1, commit `fda59ed5bf2f5611e0d773c2888041a96b0131a9`
- snco_mapping_pipeline (now coelsch_mapping_pipeline), commit `2ff13a279f8bbaa1c3f85634cdddb0455a31d213`
- all other packages as listed in `environment.yml`

```bash
conda env create -f environment.yml
```

## Data

- Sequencing data and assemblies of this study: ENA project PRJEB107034
- Col-0 reference (Col-CC v1): GenBank GCA_028009825.1; L*er* assembly: GCA_946406525.1
- Backcross data used as ground truth in the simulations: ENA projects PRJNA268060, PRJEB79761, PRJEB52714,
  PRJEB40479 and PRJEB49306
- Assemblies of the other accessions of the diversity panel: Edmond, DOI 10.17617/3.AEOJBL
- Pipeline configurations of all runs, the `coelsch` output of each run (`<dataset>.markers_init.json`,
  `.markers_filt.json`, `.pred.json`) and the ground-truth predictions used in the simulations: Zenodo, DOI 10.5281/zenodo.25046767

Besides these files, the notebooks read the evaluation tables written by the simulation workflow
(`simulations/eval/`), the Takara well lists and CellSelect images, and the cell-type assignments of the 10x scRNA
libraries.

## Running the analyses

1. Download the `coelsch` output from Zenodo, or run the mapping pipeline for each run with its configuration file from
   Zenodo (saved as `snco_mapping_config.yaml` in the run folder).
2. Run the simulations in `simulations/`: link the ground-truth predictions (Zenodo) into the folder, set the paths at the top
   of the `Snakefile`, then `snakemake --use-conda`.
3. Set the paths in the configuration cell of each notebook and run the notebooks from top to bottom.
4. `python compose_figures.py FIGURE_DIR OUT_DIR` assembles the figures. Figure 1A/B is made in BioRender and expected
   as `fig1ab.png` in `FIGURE_DIR`.

Paths in the notebooks and in the `Snakefile` are placeholders (`/path/to/...`).
