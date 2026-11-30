"""Retrain SIRAJ 916 from frozen prepared data; adapted from run_comparison.py.

Run: python train.py
The data already include cleaning, target construction, and 134 generated rows.
This script does not regenerate synthetic data or alter the deployed model.
"""
from pathlib import Path
import argparse
import hashlib
import json
import platform
import numpy as np
import pandas as pd
import xgboost
from xgboost import XGBRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

ROOT = Path(__file__).resolve().parent
FEATURES = ['lux_ambient', 'human', 'vehicle', 'human_dist_cm', 'veh_dist_m',
            'veh_speed_kmh', 'veh_approaching', 'road_baseline_est']
PARAMETERS = dict(n_estimators=150, max_depth=2, learning_rate=0.04,
                  subsample=0.75, colsample_bytree=0.75, min_child_weight=1,
                  reg_lambda=8.0, objective='reg:squarederror', eval_metric='rmse',
                  tree_method='hist', random_state=42, n_jobs=1)

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load(path, rows):
    df = pd.read_csv(path)
    required = FEATURES + ['target_pwm']
    missing = set(required) - set(df.columns)
    if missing:
        raise ValueError(f'{path.name}: missing columns {sorted(missing)}')
    if len(df) != rows:
        raise ValueError(f'{path.name}: expected {rows} rows, found {len(df)}')
    values = df[required].apply(pd.to_numeric, errors='raise')
    if not np.isfinite(values.to_numpy()).all():
        raise ValueError(f'{path.name}: non-finite data')
    if not values.target_pwm.between(0, 100).all():
        raise ValueError('Targets must be within 0..100')
    return df, values[FEATURES], values.target_pwm

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'results')
    args = parser.parse_args()
    train_path = ROOT/'data/combined_training_916.csv'
    test_path = ROOT/'data/test_features_165.csv'
    train, X_train, y_train = load(train_path, 916)
    test, X_test, y_test = load(test_path, 165)
    if train.source.value_counts().to_dict() != {'cleaned_real': 782, 'existing_synthetic': 134}:
        raise ValueError('Unexpected training composition')
    # Preserve archived row order. Never fit/tune on the historical test set.
    reference = pd.read_csv(ROOT/'reference/paired_test_predictions.csv')
    if test.test_case_id.tolist() != reference.test_case_id.tolist():
        raise ValueError('Reference test case order differs')
    np.testing.assert_allclose(y_test, reference.target_pwm, rtol=0, atol=1e-8)
    args.output.mkdir(parents=True, exist_ok=False)
    model = XGBRegressor(**PARAMETERS)
    model.fit(X_train, y_train)
    prediction = model.predict(X_test)
    metrics = dict(MAE=float(mean_absolute_error(y_test, prediction)),
                   RMSE=float(np.sqrt(mean_squared_error(y_test, prediction))),
                   R2=float(r2_score(y_test, prediction)))
    difference = float(np.max(np.abs(prediction-reference.cleaned_plus_synthetic.to_numpy())))
    matches = bool(np.allclose(prediction, reference.cleaned_plus_synthetic, rtol=0, atol=1e-5))
    model_path = args.output/'siraj_xgboost_model.json'
    model.save_model(model_path)
    results = test.copy()
    results['predicted_pwm'] = prediction
    results['error'] = prediction-y_test.to_numpy()
    results['absolute_error'] = results.error.abs()
    results.to_csv(args.output/'test_predictions.csv', index=False)
    report = dict(training_rows=916, real_rows=782, synthetic_rows=134, test_rows=165,
                  features=FEATURES, parameters=PARAMETERS, metrics=metrics,
                  matches_archived_predictions=matches, max_prediction_difference=difference,
                  python=platform.python_version(), xgboost=xgboost.__version__,
                  input_sha256={p.name:sha256(p) for p in [train_path,test_path]},
                  model_sha256=sha256(model_path),
                  limitations=['Historical test consulted during development; not untouched final validation.',
                               'Evaluation uses raw regression output before runtime control rules.',
                               'road_baseline_est is derived and supplied in the prepared CSVs.'])
    (args.output/'training_results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    if not matches:
        raise SystemExit('Archived predictions did not match. Do not replace the adopted model; check library versions and data.')
    print('PASS: all 165 predictions match the archived reference within 1e-5 PWM points.')

if __name__ == '__main__':
    main()
