# Karachi Housing Finder

A Python data engineering and analytics dashboard for cleaning, storing, querying, and exploring Karachi residential property listings. Built with **pandas**, **NumPy**, **SQLite**, **Matplotlib**, **Streamlit**, and tested with **pytest**.

## Features

- **Repeatable ETL Pipeline (`housing_service.py`)**
  - Reads untouched source CSVs from `data/raw/` without mutating them.
  - Removes duplicate `listing_id` rows (`keep="first"`).
  - Normalizes neighborhood aliases (e.g., `dha-6` → `DHA Phase 6`, `gulshan` → `Gulshan-e-Iqbal`) and maps canonical `area_id` values from `areas.csv`.
  - Coerces numeric columns (`bedrooms`, `baths`, `sqft`, `price_crore`), drops invalid/non-positive prices, and removes statistical price outliers above the Tukey upper fence (`Q3 + 1.5 × IQR`).
  - Intentionally retains rows with missing `year_built` values (optional metadata).
  - Calculates `price_per_sqft` (`price_crore × 10,000,000 / sqft`).
  - Saves cleaned `areas` and `listings` tables to SQLite (`data/cleaned/karachi_housing.db`) and exports a repeatable `data/cleaned/quality_report.json`.

- **SQLite Analytical Queries (`housing_service.py`)**
  - `query_all_listings`: `INNER JOIN` returning every clean listing with neighborhood and zone.
  - `query_area_summary`: `INNER JOIN`, `GROUP BY`, and parameterized `HAVING` clause for active neighborhood metrics.
  - `query_empty_areas`: `LEFT JOIN ... IS NULL` identifying neighborhoods with zero clean listings.

- **Similarity Matcher (`housing_service.py`)**
  - `find_similar_homes`: ranks homes by min-max-scaled Euclidean distance across `bedrooms`, `sqft`, and `price_crore`, outputting a relative `match_pct` score.

- **Interactive Streamlit Dashboard (`app.py`)**
  - Rebuilds the SQLite database from `data/raw/` on startup and shows top-level ETL metrics plus a warning banner for neighborhoods with zero listings.
  - **🔎 Find a home**: filter by bedrooms, preferred size (Sq Ft), budget (PKR Crore), and optional neighborhood to view the top 5 closest matches with `Price / Sq Ft` and match percentage.
  - **📊 Market charts**: Matplotlib visualizations for Median Price by Neighborhood, Median Price by Bedroom Count, and Home Size vs Price scatter plot.
  - **🗂️ Neighborhood SQL**: interactive `min_listings` selector for active neighborhood summaries and a table of empty neighborhoods.
  - **🧹 Data quality**: live view of `quality_report.json` and the cleaned listings table.

## Data Quality Summary

From the latest run (`data/cleaned/quality_report.json`):

| Metric | Value |
| --- | --- |
| Raw listings | 23 |
| Duplicates removed | 1 |
| Negative / invalid prices dropped | 1 |
| Price outlier upper limit (PKR Crore) | 11.15 |
| Outlier prices dropped | 1 |
| Missing `year_built` rows kept | 4 |
| Clean listings | 20 |

> **Note:** `Bahria Town` (`A06`) has zero clean listings in the current dataset and is surfaced automatically by the `LEFT JOIN ... IS NULL` check.

## Project Structure

```text
Karachi Housing Finder/
├── app.py                        # Streamlit dashboard
├── housing_service.py            # ETL pipeline, SQLite queries, and similarity matcher
├── README.md                     # Project documentation
├── requirements.txt              # Python dependencies
├── data/
│   ├── raw/
│   │   ├── areas.csv             # Karachi neighborhood lookup (6 areas)
│   │   └── listings_raw.csv      # Raw source listings (read-only input)
│   └── cleaned/
│       ├── karachi_housing.db    # Generated SQLite database
│       └── quality_report.json   # Generated ETL quality metrics
└── tests/
    └── test_housing.py           # Automated pytest test suite
```

## Getting Started

### 1. Prerequisites

- Python 3.10+ (recommended)
- `pip`

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the Streamlit App

From the project root directory:

```bash
streamlit run app.py
```

The app will automatically open in your browser (typically at `http://localhost:8501`) and regenerate `data/cleaned/karachi_housing.db` and `data/cleaned/quality_report.json` from `data/raw/`.

### 4. Run Automated Tests

```bash
pytest -v
```

The test suite in `tests/test_housing.py` verifies:
- `test_etl_cleans_and_is_repeatable`: confirms 20 clean rows, exact cleaning counts, idempotency across two runs, and `quality_report.json` creation.
- `test_sql_joins_and_having`: validates `INNER JOIN`, parameterized `HAVING` (`min_listings=4` → 5 areas), and `LEFT JOIN ... IS NULL` (`["Bahria Town"]`).
- `test_similar_homes_matcher`: checks the Euclidean matcher returns expected closest matches (`H108` and `H109`) with a top match score of at least 95%.

## License

This project is shared for educational and portfolio purposes.
