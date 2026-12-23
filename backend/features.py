from __future__ import annotations

import re
import numpy as np
import pandas as pd

FEATURE_COLS = [
    "sqft", "bhk", "floor", "age_years", "lat", "lon",
    "osm_schools_2km", "osm_hospitals_2km", "osm_metro_dist_km",
    "sqft_per_bhk", "is_high_floor", "amenity_index",
]
CONTEXT_COLS = [
    "lat", "lon", "osm_schools_2km", "osm_hospitals_2km",
    "osm_metro_dist_km", "floor", "age_years",
]
EARTH_RADIUS_KM = 6371.0088
AUTO_ACCEPT_MAX_RELATIVE_WIDTH = 0.40
AUTO_ACCEPT_MIN_LOCALITY_SAMPLES = 5

CITY_ALIASES: dict[str, list[str]] = {
    "mumbai": [
        "mumbai andheri-dahisar", "central mumbai suburbs", "mumbai harbour",
        "south mumbai", "mumbai south west", "mumbai beyond thane",
        "navi mumbai", "thane", "mira road and beyond",
    ],
    "bombay": [
        "mumbai andheri-dahisar", "central mumbai suburbs", "mumbai harbour",
        "south mumbai", "mumbai south west", "mumbai beyond thane",
        "navi mumbai", "thane", "mira road and beyond",
    ],
    "kolkata": [
        "kolkata south", "kolkata north", "kolkata east",
        "kolkata central", "kolkata west",
    ],
    "calcutta": [
        "kolkata south", "kolkata north", "kolkata east",
        "kolkata central", "kolkata west",
    ],
    "gurugram": ["gurgaon"],
    "secunderabad": ["secunderabad", "hyderabad"],
    "hyderabad": ["hyderabad", "secunderabad"],
}


def clean_key(text: str) -> str:
    return " ".join(re.sub(r"[^a-zA-Z0-9\s]", " ", str(text).lower()).split())


def resolve_input_location(city: str, locality: str, lookup_df: pd.DataFrame) -> tuple[str, str]:
    """Resolve exact/formatting aliases without guessing a different location.

    Unknown localities within one supported city retain zero training support.
    Known localities in another city and ambiguous metro aliases are rejected.
    """
    city_str, loc_str = str(city or "").strip(), str(locality or "").strip()
    ck = normalize_key(pd.Series([city_str])).iloc[0]
    cities = set(lookup_df["city_key"])
    candidate_cities = [ck] if ck in cities else [c for c in CITY_ALIASES.get(ck, []) if c in cities]
    if not candidate_cities:
        raise ValueError("Unsupported city; select a city from the supported city list")
    matches = lookup_df[lookup_df["locality_key"].map(clean_key).eq(clean_key(loc_str))]
    local_matches = matches[matches["city_key"].isin(candidate_cities)]
    if len(local_matches) == 1:
        row = local_matches.iloc[0]
        return row["city"], row["locality"]
    if len(local_matches) > 1:
        choices = ", ".join(sorted(local_matches["city"].unique()))
        raise ValueError(f"Ambiguous locality '{loc_str}'; select its exact city/region: {choices}")
    if not matches.empty:
        choices = ", ".join(sorted(matches["city"].unique()))
        raise ValueError(f"Locality '{loc_str}' is listed under {choices}, not {city_str}. Check the city and locality.")
    if len(candidate_cities) != 1:
        raise ValueError(f"Unknown locality in '{city_str}'; select an exact city/region before using a city fallback")
    canonical_city = lookup_df.loc[lookup_df["city_key"].eq(candidate_cities[0]), "city"].iloc[0]
    return canonical_city, loc_str


def normalize_key(values: pd.Series) -> pd.Series:
    return values.fillna("").astype(str).str.replace(r"\s+", " ", regex=True).str.strip().str.lower()


def with_keys(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()
    for column in ("city", "locality"):
        if column not in result:
            raise ValueError(f"Missing required column: {column}")
        result[f"{column}_key"] = normalize_key(result[column])
    return result


def build_locality_lookup(train: pd.DataFrame) -> pd.DataFrame:
    keyed = with_keys(train)
    aggregations = {column: (column, "median") for column in CONTEXT_COLS}
    return keyed.groupby(["city_key", "locality_key"], sort=True).agg(
        city=("city", "first"), locality=("locality", "first"),
        **aggregations,
        locality_sample_count=("price_per_sqft", "size"),
        locality_median_ppsqft=("price_per_sqft", "median"),
    ).reset_index()


def resolve_context(df: pd.DataFrame, localities_df: pd.DataFrame) -> pd.DataFrame:
    if localities_df.empty:
        raise ValueError("The training locality lookup must not be empty")
    result = with_keys(df).reset_index(drop=True)
    lookup = with_keys(localities_df)
    if lookup.duplicated(["city_key", "locality_key"]).any():
        raise ValueError("Locality lookup keys must be unique")
    columns = [column for column in CONTEXT_COLS if column in lookup]
    merged = result[["city_key", "locality_key"]].merge(
        lookup[["city_key", "locality_key", *columns, "locality_sample_count"]],
        on=["city_key", "locality_key"], how="left", validate="many_to_one", sort=False,
    )
    lat = pd.to_numeric(result.get("lat", pd.Series(np.nan, index=result.index)), errors="coerce")
    lon = pd.to_numeric(result.get("lon", pd.Series(np.nan, index=result.index)), errors="coerce")
    swap = lat.between(68, 97) & lon.between(8, 35)
    lat, lon = lat.where(~swap, lon), lon.where(~swap, lat)
    valid = lat.between(8, 35) & lon.between(68, 97)
    result["lat"], result["lon"] = lat.where(valid), lon.where(valid)
    city_medians = lookup.groupby("city_key")[columns].median()
    for column in columns:
        values = pd.to_numeric(result.get(column, pd.Series(np.nan, index=result.index)), errors="coerce")
        result[column] = (
            values.replace([np.inf, -np.inf], np.nan)
            .fillna(merged[column])
            .fillna(result["city_key"].map(city_medians[column]))
            .fillna(lookup[column].median())
        )
    result["locality_sample_count"] = merged["locality_sample_count"].fillna(0).astype(int)
    return result


def build_features(df: pd.DataFrame, localities_df: pd.DataFrame) -> pd.DataFrame:
    result = resolve_context(df, localities_df)
    for column in FEATURE_COLS[:9]:
        if column not in result:
            raise ValueError(f"Missing required feature: {column}")
        result[column] = pd.to_numeric(result[column], errors="coerce")
    if not result["sqft"].between(300, 10000).all():
        raise ValueError("sqft must be between 300 and 10000")
    if not result["bhk"].between(1, 10).all():
        raise ValueError("bhk must be between 1 and 10")
    if not result["floor"].between(-5, 150).all() or not result["age_years"].between(0, 120).all():
        raise ValueError("floor or age_years is outside the supported range")
    if not result["lat"].between(8, 35).all() or not result["lon"].between(68, 97).all():
        raise ValueError("Valid Indian coordinates or training coordinate fallbacks are required")
    infrastructure = result[["osm_schools_2km", "osm_hospitals_2km", "osm_metro_dist_km"]]
    if not infrastructure.ge(0).all().all():
        raise ValueError("Infrastructure proxies must be nonnegative")
    result["sqft_per_bhk"] = result["sqft"] / result["bhk"]
    result["is_high_floor"] = (result["floor"] >= 10).astype(float)
    result["amenity_index"] = (
        result["osm_schools_2km"] + 1.5 * result["osm_hospitals_2km"]
        + 2.0 / (1.0 + result["osm_metro_dist_km"])
    )
    features = result[FEATURE_COLS].astype(float)
    if not np.isfinite(features.to_numpy()).all():
        raise ValueError("Features contain missing or non-finite values")
    features.index = df.index
    return features


def haversine_km(lat: float, lon: float, other_lat, other_lon) -> np.ndarray:
    lat1, lon1 = np.radians([lat, lon])
    lat2, lon2 = np.radians(np.asarray(other_lat)), np.radians(np.asarray(other_lon))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def get_3_comparables(input_row_dict: dict, X_row_df: pd.DataFrame, bundle: dict) -> list[dict]:
    if len(X_row_df) != 1 or list(X_row_df.columns) != FEATURE_COLS:
        raise ValueError("Comparables require one row in FEATURE_COLS order")
    candidates = bundle["comparables"].reset_index(drop=True)
    city_key = normalize_key(pd.Series([input_row_dict["city"]])).iloc[0]
    eligible = normalize_key(candidates["city"]).eq(city_key)
    if input_row_dict.get("row_id"):
        eligible &= candidates["row_id"].ne(input_row_dict["row_id"])
    if not eligible.any():
        return []
    scaled = bundle["scaler"].transform(X_row_df)
    count = min(100, len(candidates))
    distances, indices = bundle["nn"].kneighbors(scaled, n_neighbors=count)
    mask = eligible.iloc[indices[0]].to_numpy()
    if mask.sum() < min(3, int(eligible.sum())) and count < len(candidates):
        distances, indices = bundle["nn"].kneighbors(scaled, n_neighbors=len(candidates))
        mask = eligible.iloc[indices[0]].to_numpy()
    selected = candidates.iloc[indices[0][mask]].copy()
    selected["feature_distance"] = distances[0][mask]
    selected["distance_km"] = haversine_km(
        float(X_row_df.iloc[0]["lat"]), float(X_row_df.iloc[0]["lon"]),
        selected["lat"], selected["lon"],
    )
    selected["score"] = selected["feature_distance"] + np.minimum(selected["distance_km"] / 5, 20)
    selected = selected.sort_values(["score", "row_id"]).head(3)
    records = []
    for _, row in selected.iterrows():
        records.append({
            "row_id": row["row_id"], "city": row["city"], "locality": row["locality"],
            "sqft": round(float(row["sqft"]), 2), "bhk": int(row["bhk"]),
            "floor": float(row["floor"]), "age_years": float(row["age_years"]),
            "lat": float(row["lat"]), "lon": float(row["lon"]),
            "price_lakhs": round(float(row["price_lakhs"]), 2),
            "price_per_sqft": round(float(row["price_per_sqft"]), 2),
            "distance_km": round(float(row["distance_km"]), 3),
            "feature_distance": round(float(row["feature_distance"]), 3),
        })
    return records


def ordered_interval(point, low, high):
    return np.minimum(np.minimum(low, high), point), np.maximum(np.maximum(low, high), point)


def served_interval(point, raw_low, raw_high, bundle):
    """The rounded bounds used by the API, routing and serving evaluation."""
    low, high = ordered_interval(point, raw_low, raw_high)
    if "calibration_log_correction" in bundle:
        correction = bundle["calibration_log_correction"]
        low, high = low * np.exp(-correction), high * np.exp(correction)
    else:
        low, high = np.minimum(low, np.asarray(point) * .93), np.maximum(high, np.asarray(point) * 1.07)
    return np.round(low, 2), np.round(high, 2)


def auto_accept_mask(point, low, high, locality_sample_count):
    return (
        ((np.asarray(high) - np.asarray(low)) / np.asarray(point) <= AUTO_ACCEPT_MAX_RELATIVE_WIDTH)
        & (np.asarray(locality_sample_count) >= AUTO_ACCEPT_MIN_LOCALITY_SAMPLES)
    )


def predict_valuation(input_row_dict: dict, bundle: dict) -> dict:
    lookup = bundle["localities_lookup"]
    resolved_input = dict(input_row_dict)
    city = resolved_input.get("city", "")
    locality = resolved_input.get("locality", "")
    resolved_city, resolved_locality = resolve_input_location(city, locality, lookup)
    resolved_input["city"] = resolved_city
    resolved_input["locality"] = resolved_locality

    row = pd.DataFrame([resolved_input])
    city_key = normalize_key(row["city"]).iloc[0]
    if city_key not in set(lookup["city_key"]):
        raise ValueError("Unsupported city; use one of the cities in localities_lookup.csv")
    X = build_features(row, lookup)
    point, raw_low, raw_high = [
        np.exp(bundle[name].predict(X)) for name in ("model_point", "model_low", "model_high")
    ]
    low, high = served_interval(point, raw_low, raw_high, bundle)
    pred_val = float(point[0])
    clamped_low, clamped_high = float(low[0]), float(high[0])
    context = resolve_context(row, lookup)
    sample_count = int(context.iloc[0]["locality_sample_count"])
    accepted = bool(auto_accept_mask([round(pred_val, 2)], [clamped_low], [clamped_high], [sample_count])[0])
    return {
        "model_version": bundle["model_version"], "currency": "INR", "unit": "lakh",
        "price_lakhs": round(pred_val, 2),
        "point_estimate": round(pred_val, 2),
        "estimated_value": round(pred_val, 2),
        "range_low_lakhs": clamped_low, "range_high_lakhs": clamped_high,
        "low_val": clamped_low, "high_val": clamped_high,
        "range": [clamped_low, clamped_high],
        "prediction_interval": [clamped_low, clamped_high],
        "nominal_interval_coverage": 0.8, "auto_accept": accepted,
        "review_reason": None if accepted else (
            "insufficient_locality_support" if sample_count < AUTO_ACCEPT_MIN_LOCALITY_SAMPLES else "wide_prediction_interval"
        ),
        "locality_sample_count": sample_count,
        "resolved_city": resolved_city, "resolved_locality": resolved_locality,
        "data_vintage": "2023", "price_basis": "historical_asking_prices",
        "location_source": "provided_or_training_lookup" if sample_count else "provided_or_city_fallback",
        "infrastructure_source": "99acres_landmark_proxies_not_measured_osm",
        "comparables": get_3_comparables(resolved_input, X, bundle),
    }
