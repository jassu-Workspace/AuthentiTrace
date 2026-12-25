# Training notebooks

Each notebook runs from start to finish on Kaggle with two T4 GPUs. It downloads its own data.

| Notebook | Purpose | Result |
|---|---|---|
| [as-run/AuthentiTrace_V1_as_run.ipynb](as-run/AuthentiTrace_V1_as_run.ipynb) | The V1 notebook, saved at the time of the V1 run | Trained in 4 h 20 min |
| [AuthentiTrace_V3_T4x2.ipynb](AuthentiTrace_V3_T4x2.ipynb) | V3: fine-tunes V1 with corrected labels and unseen test sources | Trained in 3 h 38 min. Failed its external test |
| [AuthentiTrace_T4x2.ipynb](AuthentiTrace_T4x2.ipynb) | Current rebuild of the V1 recipe | Not run |
| [AuthentiTrace_V2_T4x2.ipynb](AuthentiTrace_V2_T4x2.ipynb) | V2 experiment | No result recorded |

V3 needs the V1 `best.pt` and `best.pt.sha256` as a Kaggle input.
The notebooks are generated from [backend/training](../authenti_trace/backend/training). Change the code there, then run `python -m training.build_notebook`.

Methods, scores and limits: [models/README.md](../models/README.md).
