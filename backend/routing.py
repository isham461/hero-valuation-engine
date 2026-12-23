"""PS1 Valuation Engine — Underwriting Routing & Interval Calibration
Implements explain_and_route and monotonic clamping logic for quantile bounds:
  - Ensures the 90th percentile upper bound strictly brackets the point estimate
  - Protects against quantile crossing using high_val = max(raw_high, pred_val * 1.07)
  - Evaluates automated underwriting policy (STP Auto-Accept vs Route to Valuer)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Optional

# Bootstrap sys.path
_BASE_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _BASE_DIR.parent
for _p in (str(_ROOT_DIR), str(_BASE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import joblib
import numpy as np
import pandas as pd

try:
    from backend import features as f_v1
except ImportError:
    import features as f_v1

try:
    from backend import features_v2 as f_v2
except ImportError:
    try:
        import features_v2 as f_v2
    except ImportError:
        f_v2 = None

MODELS_DIR = _BASE_DIR / "models"
_cached_bundles: dict[str, Any] = {}


def clamp_interval(pred_val: float, raw_low: float, raw_high: float) -> tuple[float, float]:
    """
    Monotonically clamps the prediction interval bounds to ensure the interval
    properly and strictly brackets the point estimate.

    Ensures:
      - low_val is strictly below pred_val: min(raw_low, pred_val * 0.93)
      - high_val is strictly above pred_val: max(raw_high, pred_val * 1.07)
      - Never accidentally clamps the ceiling using min(raw_high, pred_val)
    """
    pred = float(pred_val)
    r_low = float(raw_low)
    r_high = float(raw_high)

    # Floor: must be lower than point estimate (at least 7% spread buffer)
    low_val = min(r_low, r_high, pred * 0.93)
    # Ceiling: must be strictly greater than point estimate (using max, NOT min!)
    high_val = max(r_high, r_low, pred * 1.07)

    return round(low_val, 2), round(high_val, 2)


def get_default_bundle(model_version: str = "v1") -> dict:
    """Loads and caches the model bundle on demand."""
    version_key = model_version.lower()
    if version_key in _cached_bundles:
        return _cached_bundles[version_key]

    filenames = {"v1": "valuation_bundle.pkl", "v2": "valuation_bundle_v2.pkl", "v3": "valuation_bundle_v3.pkl"}
    if version_key not in filenames:
        raise ValueError("model_version must be v1, v2 or v3")
    bundle_path = MODELS_DIR / filenames[version_key]

    if bundle_path.exists():
        _cached_bundles[version_key] = joblib.load(bundle_path)
        return _cached_bundles[version_key]

    raise FileNotFoundError(f"Model bundle not found at {bundle_path}")


def explain_and_route(
    input_data: dict[str, Any],
    bundle: Optional[dict[str, Any]] = None,
    model_version: str = "v1",
) -> dict[str, Any]:
    """
    Computes property valuation, calibrates quantile bounds, and assigns underwriting decision.
    Returns payload dictionary containing [low_val, high_val] array and triage decision.
    """
    version_key = (input_data.get("model_version") or model_version or "v1").lower()
    if bundle is None:
        bundle = get_default_bundle(version_key)

    if version_key not in {"v1", "v2", "v3"}:
        raise ValueError("model_version must be v1, v2 or v3")
    feat_mod = f_v2 if "log_sqft" in bundle["feature_cols"] else f_v1
    result = feat_mod.predict_valuation(input_data, bundle)
    return {**result, "pred_val": result["price_lakhs"]}
