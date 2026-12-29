"""Data-cleaning, SQLite query, and similarity-matching services for Karachi Housing Finder."""

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

AREA_MAP = {
    "dha phase 6": "DHA Phase 6",
    "dha-6": "DHA Phase 6",
    "clifton": "Clifton",
    "pechs": "PECHS",
    "gulshan-e-iqbal": "Gulshan-e-Iqbal",
    "gulshan": "Gulshan-e-Iqbal",
    "north nazimabad": "North Nazimabad",
    "bahria town": "Bahria Town",
}

MATCH_FEATURE_COLS = ["bedrooms", "sqft", "price_crore"]


def run_housing_etl(
    areas_df: pd.DataFrame,
    raw_listings_df: pd.DataFrame,
    db_path: Path,
) -> tuple[pd.DataFrame, dict]:
    """Clean raw listings, load SQLite tables, and write a repeatable quality report.

    The supplied DataFrames are never mutated. Missing ``year_built`` values are
    intentionally retained because year built is optional listing metadata.
    """
    required_listing_cols = {
        "listing_id", "title", "area_raw", "bedrooms", "baths", "sqft",
        "price_crore", "year_built",
    }
    missing_cols = required_listing_cols.difference(raw_listings_df.columns)
    if missing_cols:
        raise ValueError(f"Raw listings are missing required columns: {sorted(missing_cols)}")
    if not {"area_id", "area_name", "zone"}.issubset(areas_df.columns):
        raise ValueError("areas_df must contain area_id, area_name, and zone columns")

    report: dict[str, int | float] = {"raw_listings": int(len(raw_listings_df))}
    clean = raw_listings_df.copy(deep=True)

    # Remove repeated listing IDs before any other cleaning step.
    before = len(clean)
    clean = clean.drop_duplicates(subset=["listing_id"], keep="first").copy()
    report["duplicates_removed"] = int(before - len(clean))

    # Normalize aliases exactly as specified, then attach the canonical area ID.
    clean["area_name"] = clean["area_raw"].astype("string").str.strip().str.lower().map(AREA_MAP)
    area_lookup = areas_df.set_index("area_name")["area_id"].to_dict()
    clean["area_id"] = clean["area_name"].map(area_lookup)
    unknown_areas = clean[clean["area_id"].isna()]["area_raw"].drop_duplicates().tolist()
    if unknown_areas:
        raise ValueError(f"Unrecognized neighborhood names in area_raw: {unknown_areas}")

    # Coerce numeric columns safely; invalid prices are handled as non-positive.
    for column in ["bedrooms", "baths", "sqft", "price_crore"]:
        clean[column] = pd.to_numeric(clean[column], errors="coerce")

    before = len(clean)
    clean = clean[clean["price_crore"].notna() & (clean["price_crore"] > 0)].copy()
    report["negative_prices_dropped"] = int(before - len(clean))

    # Tukey upper fence: Q3 + 1.5 * IQR.
    q1 = float(clean["price_crore"].quantile(0.25))
    q3 = float(clean["price_crore"].quantile(0.75))
    iqr = q3 - q1
    upper_limit = q3 + 1.5 * iqr
    before = len(clean)
    clean = clean[clean["price_crore"] <= upper_limit].copy()
    report["price_outlier_upper_limit_crore"] = round(float(upper_limit), 4)
    report["outlier_prices_dropped"] = int(before - len(clean))

    # Do not drop rows for missing year_built: those four records are valid homes.
    report["missing_year_built_kept"] = int(clean["year_built"].isna().sum())
    report["clean_listings"] = int(len(clean))

    clean["price_per_sqft"] = np.where(
        clean["sqft"].gt(0), clean["price_crore"] * 10_000_000 / clean["sqft"], np.nan
    )
    clean = clean[
        [
            "listing_id", "title", "area_id", "area_name", "bedrooms", "baths",
            "sqft", "price_crore", "price_per_sqft", "year_built",
        ]
    ].reset_index(drop=True)

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        areas_df.to_sql("areas", conn, if_exists="replace", index=False)
        clean.to_sql("listings", conn, if_exists="replace", index=False)

    report_path = db_path.parent / "quality_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return clean, report


def query_all_listings(db_path: Path) -> pd.DataFrame:
    """Return every clean listing with its neighborhood and zone."""
    sql = """
        SELECT l.listing_id, l.title, a.area_name, a.zone,
               l.bedrooms, l.baths, l.sqft, l.price_crore,
               l.price_per_sqft, l.year_built
        FROM listings AS l
        INNER JOIN areas AS a ON l.area_id = a.area_id
        ORDER BY l.listing_id ASC
    """
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query(sql, conn)


def query_area_summary(db_path: Path, min_listings: int = 1) -> pd.DataFrame:
    """Summarize active neighborhoods using a parameterized HAVING clause."""
    sql = """
        SELECT a.area_name, a.zone,
               COUNT(l.listing_id) AS listing_count,
               ROUND(AVG(l.price_crore), 2) AS avg_price_crore,
               ROUND(AVG(l.sqft), 0) AS avg_sqft
        FROM listings AS l
        INNER JOIN areas AS a ON l.area_id = a.area_id
        GROUP BY a.area_name, a.zone
        HAVING COUNT(l.listing_id) >= ?
        ORDER BY avg_price_crore DESC
    """
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query(sql, conn, params=(int(min_listings),))


def query_empty_areas(db_path: Path) -> pd.DataFrame:
    """Return areas with no clean listings using LEFT JOIN ... IS NULL."""
    sql = """
        SELECT a.area_id, a.area_name, a.zone
        FROM areas AS a
        LEFT JOIN listings AS l ON a.area_id = l.area_id
        WHERE l.listing_id IS NULL
        ORDER BY a.area_name ASC
    """
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query(sql, conn)


def find_similar_homes(
    listings_df: pd.DataFrame,
    target_bedrooms: int,
    target_sqft: int,
    target_price_crore: float,
    top_n: int = 5,
) -> pd.DataFrame:
    """Rank homes by min-max-scaled Euclidean distance from a buyer's target."""
    if top_n <= 0:
        return listings_df.head(0).assign(match_pct=pd.Series(dtype=float))

    missing = set(MATCH_FEATURE_COLS).difference(listings_df.columns)
    if missing:
        raise ValueError(f"Listings are missing matcher columns: {sorted(missing)}")

    ranked = listings_df.copy()
    if ranked.empty:
        ranked["match_pct"] = pd.Series(dtype=float)
        return ranked

    raw_matrix = ranked[MATCH_FEATURE_COLS].to_numpy(dtype=np.float64)
    if not np.isfinite(raw_matrix).all():
        raise ValueError("Matcher features must contain only finite numeric values")

    col_min = raw_matrix.min(axis=0)
    col_max = raw_matrix.max(axis=0)
    span = col_max - col_min
    safe_span = np.where(span == 0, 1.0, span)
    scaled_homes = (raw_matrix - col_min) / safe_span

    target_raw = np.array(
        [float(target_bedrooms), float(target_sqft), float(target_price_crore)],
        dtype=np.float64,
    )
    scaled_target = (target_raw - col_min) / safe_span

    distances = np.linalg.norm(scaled_homes - scaled_target, axis=1)
    max_distance = float(np.sqrt(len(MATCH_FEATURE_COLS)))
    ranked["match_pct"] = np.clip(1.0 - distances / max_distance, 0.0, 1.0) * 100
    ranked["match_pct"] = ranked["match_pct"].round(1)
    return ranked.sort_values("match_pct", ascending=False, kind="mergesort").head(top_n).reset_index(drop=True)
