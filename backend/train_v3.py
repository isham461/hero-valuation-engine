"""Train API-aligned models with a disjoint split-conformal calibration set."""
import hashlib
import json
import joblib
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler
from backend import features as f
from backend.train import load_split, PROCESSED_DIR, MODEL_DIR, train_lightgbm, evaluate

INPUTS = ['city', 'locality', 'sqft', 'bhk', 'floor', 'age_years']

def main():
    manifest = json.loads((PROCESSED_DIR / 'split_manifest.json').read_text())
    for name, digest in manifest['output_sha256'].items():
        if hashlib.sha256((PROCESSED_DIR / name).read_bytes()).hexdigest() != digest:
            raise ValueError('Locked split changed: ' + name)
    report = {'model_version': 'ps1-v3-api-calibrated', 'nominal_coverage': 0.8, 'splits': {}}
    for split in ('random', 'locality_heldout'):
        train, test = load_split(split)
        fit, calibration = train_test_split(train, test_size=0.2, random_state=42)
        lookup = f.build_locality_lookup(fit)
        X = f.build_features(fit[INPUTS], lookup)
        models = train_lightgbm(X, fit.price_lakhs.to_numpy())
        def predict(frame):
            features = f.build_features(frame[INPUTS], lookup)
            p, l, h = [m.predict(features) for m in models.values()]
            return p, np.minimum(l, p), np.maximum(h, p)
        p, l, h = predict(calibration)
        y = np.log(calibration.price_lakhs.to_numpy())
        scores = np.maximum(l-y, y-h)
        level = min(1.0, np.ceil((len(scores)+1)*0.8)/len(scores))
        correction = max(0.0, float(np.quantile(scores, level, method='higher')))
        p, l, h = predict(test)
        support = f.resolve_context(test[INPUTS], lookup).locality_sample_count.to_numpy()
        metrics = evaluate(test.price_lakhs, np.exp(p), np.exp(l-correction), np.exp(h+correction), support)
        report['splits'][split] = {'fit_rows': len(fit), 'calibration_rows': len(calibration), 'log_interval_correction': correction, 'api_input_metrics': metrics}
        print(split, json.dumps(metrics), flush=True)
        if split == 'random':
            scaler = StandardScaler().fit(X)
            comps = fit[['row_id', *INPUTS, 'price_lakhs', 'price_per_sqft']].copy()
            comps[['lat', 'lon']] = X[['lat', 'lon']].to_numpy()
            bundle = dict(models, model_version=report['model_version'], feature_cols=f.FEATURE_COLS,
                          target_transform='log', localities_lookup=lookup, comparables=comps,
                          scaler=scaler, nn=NearestNeighbors(n_neighbors=3).fit(scaler.transform(X)),
                          calibration_log_correction=correction, training_sha256=manifest['output_sha256']['train_random.csv'])
            joblib.dump(bundle, MODEL_DIR / 'valuation_bundle_v3.pkl', compress=3)
    (PROCESSED_DIR / 'evaluation_metrics_v3.json').write_text(json.dumps(report, indent=2)+'\n')

if __name__ == '__main__':
    main()
