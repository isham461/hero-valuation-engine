"""Re-evaluate shipped bundles on six dashboard inputs without retraining.

Run: python -m backend.evaluate_serving
This random-split diagnostic cannot establish current transaction accuracy or
performance in unseen cities. Historical training reports remain unchanged.
"""
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from backend import features, features_v2
from backend.train_v2 import evaluate

BASE = Path(__file__).resolve().parent
INPUTS = ['city', 'locality', 'sqft', 'bhk', 'floor', 'age_years']


def main():
    test_path = BASE / 'data/processed/test_random.csv'
    test = pd.read_csv(test_path)
    report = {
        'protocol': 'random_holdout_six_dashboard_inputs_served_rounded_bounds',
        'data_vintage': '2023', 'target': 'asking_price_lakhs',
        'inputs': INPUTS, 'test_rows': len(test),
        'test_sha256': hashlib.sha256(test_path.read_bytes()).hexdigest(),
        'limitations': ['Historical asking prices, not current transactions',
                        'Random holdout only; locality-heldout results remain in training reports',
                        'Batch feature evaluation excludes request validation and comparables'],
        'models': {},
    }
    for version, filename in [('v1', 'valuation_bundle.pkl'), ('v2', 'valuation_bundle_v2.pkl'), ('v3', 'valuation_bundle_v3.pkl')]:
        path = BASE / 'models' / filename
        bundle = joblib.load(path)
        engine = features_v2 if version == 'v2' else features
        X = engine.build_features(test[INPUTS], bundle['localities_lookup'])
        point, low, high = [np.exp(bundle[key].predict(X)) for key in ('model_point', 'model_low', 'model_high')]
        low, high = features.served_interval(point, low, high, bundle)
        support = engine.resolve_context(test[INPUTS], bundle['localities_lookup'])['locality_sample_count']
        report['models'][version] = {
            'model_version': bundle['model_version'],
            'bundle_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            **evaluate(test.price_lakhs, np.round(point, 2), low, high, support),
        }
    output = BASE / 'data/processed/serving_metrics.json'
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps(report['models'], indent=2))


if __name__ == '__main__':
    main()
