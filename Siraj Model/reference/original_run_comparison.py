from pathlib import Path
import json, hashlib, platform
import numpy as np
import pandas as pd
import xgboost
from xgboost import XGBRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

ROOT = Path(__file__).resolve().parent
I, O = ROOT/'inputs', ROOT/'results'
O.mkdir(exist_ok=True)
protocol = json.loads((I/'model_protocol.json').read_text())
F = protocol['features']
params = protocol['parameters_fixed']
real = pd.read_csv(I/'cleaned_real_training.csv')
test = pd.read_csv(I/'frozen_test_with_provenance.csv')
old = pd.read_csv(I/'historical_combined_756.csv')
synthetic = old.loc[old.is_synthetic.eq(True)].copy()
assert (len(real), len(synthetic), len(test)) == (782,134,165)
gain = float(real.groupby('sweep_id').G_lamp_gain.first().median())
def features(d):
    x = d[F[:-1]].copy()
    x['road_baseline_est'] = (d.lux_road-gain*d.lamp_pct/100).clip(lower=0).round(2)
    return x[F]
xreal, xtest = features(real), features(test)
assert not set(real.payload_key) & set(test.payload_key)
assert not set(real.measurement_sweep_id) & set(test.measurement_sweep_id)
assert not real.test_experiment.any()
assert not synthetic.lux_ambient.between(1.3,5.3).any()
assert not synthetic.lux_ambient.between(61.3,65.3).any()
assert np.isfinite(synthetic[F+['target_pwm']].to_numpy()).all()
assert synthetic.target_pwm.between(0,100).all()
train = xreal.assign(target_pwm=real.target_pwm, source='cleaned_real')
combined = pd.concat([train,synthetic[F+['target_pwm']].assign(source='existing_synthetic')],ignore_index=True)
assert len(combined)==916
synthetic.to_csv(O/'existing_synthetic_134.csv',index=False)
combined.to_csv(O/'combined_training_916.csv',index=False)
xtest.assign(target_pwm=test.target_pwm,test_case_id=test.test_case_id).to_csv(O/'test_features_165.csv',index=False)
def metrics(y,p):
    return dict(MAE=float(mean_absolute_error(y,p)),RMSE=float(np.sqrt(mean_squared_error(y,p))),R2=float(r2_score(y,p)))
rows,groups=[],[]
pred=test[['test_case_id','sweep_id','activity_class','human','vehicle','target_pwm']].copy()
for name,d in [('cleaned_only',train),('cleaned_plus_synthetic',combined)]:
    m=XGBRegressor(**params)
    m.fit(d[F],d.target_pwm)
    p=m.predict(xtest)
    m.save_model(O/(name+'_EXPERIMENT.json'))
    pred[name]=p
    pred[name+'_error']=p-test.target_pwm
    rows.append(dict(model=name,n_train=len(d),**metrics(test.target_pwm,p)))
    for kind,values in [('activity',test.activity_class),('test_sweep',test.sweep_id)]:
        for group in values.unique():
            mask=values.eq(group)
            groups.append(dict(model=name,group_type=kind,group=str(group),n=int(mask.sum()),**metrics(test.target_pwm[mask],p[mask])))
    if name=='cleaned_only':
        saved=XGBRegressor();saved.load_model(I/'EXPERIMENT_ONLY_cleaned_model.json')
        np.testing.assert_allclose(p,saved.predict(xtest),rtol=0,atol=1e-6)
        original=pd.read_csv(I/'performance_comparison.csv')
        reference=original[(original.model=='Cleaned Real Data') & (original.output=='raw')].iloc[0]
        for key,value in metrics(test.target_pwm,p).items():
            np.testing.assert_allclose(value,reference[key],rtol=0,atol=1e-6)
table=pd.DataFrame(rows);table.to_csv(O/'comparison.csv',index=False)
pd.DataFrame(groups).to_csv(O/'subgroup_comparison.csv',index=False)
pred.to_csv(O/'paired_test_predictions.csv',index=False)
audit=dict(real_rows=len(real),synthetic_rows=len(synthetic),combined_rows=len(combined),test_rows=len(test),gain=gain,
    features=F,parameters=params,xgboost=xgboost.__version__,python=platform.python_version(),
    baseline_reproduced=True,physical_test_sweeps_disjoint=True,synthetic_labels_and_features_preserved=True,
    synthetic_test_exact_feature_matches=int(pd.MultiIndex.from_frame(synthetic[F]).isin(pd.MultiIndex.from_frame(xtest)).sum()),
    limitations=['Historical test consulted during development; not fresh final validation.',
    'Synthetic generation provenance not independently re-established; reusing supplied historical rows.',
    'road_baseline_est is a derived feature. Real/test gain=11.7; synthetic estimates retained as originally supplied because raw lux_road/lamp_pct are absent.',
    'Actual collection-session independence is unverified. No deployment or parameter tuning performed.'],
    input_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(I.iterdir())})
(O/'protocol_and_checks.json').write_text(json.dumps(audit,indent=2))
a,b=rows
report=['# Siraj: cleaned training with and without existing synthetic data','',
    'Controlled comparison: identical eight inputs, XGBoost parameters, seed 42, real-data feature preparation, and 165 historical test cases. Raw predictions are evaluated; no hardware policy or clipping is applied.','',
    '| Model | Training rows | MAE (PWM points) | RMSE (PWM points) | R2 |',
    '|---|---:|---:|---:|---:|']
for r in rows:report.append(f"| {r['model']} | {r['n_train']} | {r['MAE']:.6f} | {r['RMSE']:.6f} | {r['R2']:.6f} |")
report += ['',f"MAE change: {100*(b['MAE']/a['MAE']-1):+.2f}%; RMSE change: {100*(b['RMSE']/a['RMSE']-1):+.2f}%. Negative means lower error.",'',
    'The cleaned-only model was retrained and its predictions matched the saved cleaned model within 1e-6. The added 134 rows are selected using is_synthetic=True from the previous 756-row training file; the previous 622 real rows are not added again. Existing synthetic targets and features are unchanged.','',
    '## Limits and interpretation','']+['- '+s for s in audit['limitations']]
report += ['', 'This experiment measures the effect of adding this fixed historical synthetic set. It does not establish that synthetic data generally improves performance, prove statistical superiority, or validate actual lamp operation.', '',
    '## Reproduction','', 'Install requirements.txt, then run python run_comparison.py. Results and experimental models are written only to results/. See subgroup_comparison.csv for activity and sweep results and paired_test_predictions.csv for every prediction.']
(ROOT/'REPORT.md').write_text('\n'.join(report)+'\n')
print(table.to_string(index=False));print(pd.DataFrame(groups).query("group_type=='activity'").to_string(index=False));print(json.dumps(audit,indent=2))
