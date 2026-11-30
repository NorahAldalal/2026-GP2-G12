# SIRAJ — Training reproduction (916 records)

This package retrains the adopted XGBoost model from frozen prepared data.
`train.py` is adapted from the archived `run_comparison.py` training experiment.
The original comparison script is retained in reference/ for provenance only;
it needs its original experiment inputs and is not the entry point here.

## Run
Use Python 3.12. From this folder:

```bash
python -m pip install -r requirements.txt
python train.py
```

Outputs are saved in a NEW `results/` folder. For another run use:

```bash
python train.py --output results_second_run
```

The script refuses to overwrite an existing output directory.
Keep data/ and reference/ next to train.py. Upload this complete folder to GitHub.
No device connection, local MAMP, Render account, or credentials are required.

## Data and scope
- Training: 782 cleaned real records + 134 fixed generated records = 916.
- Evaluation: 165 historical real cases, separate from fitting.
- The supplied CSVs already contain cleaned inputs and reference targets.
- This script does not perform raw-data collection, cleaning, calibration or synthetic generation.
- Eight predictors are used; `road_baseline_est` is derived, not a raw sensor measurement.
- Row order and synthetic values are preserved. Do not shuffle or regenerate them for exact reproduction.
- The historical evaluation set was consulted during development; it is not untouched final validation.
- Metrics evaluate raw predictions before runtime brightness-control rules.

## Verified execution
Python 3.12.14; dependencies pinned in requirements.txt.
MAE: 5.76766272689357 PWM points
RMSE: 9.399862582346147 PWM points
R2: 0.8624301653387996
All 165 predictions match the archived CSV within 1e-5 PWM points.
The generated model also exactly matches the adopted model's SHA-256:
`ab4a9e50997002546188d99b567f5f69fadb39da1a8a2b870e6198c0d576a220`
The outputs from this verified run are in verified_results/.
Training does not modify the deployed model or any cloud service.
