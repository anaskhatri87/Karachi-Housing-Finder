"""Streamlit dashboard for exploring cleaned Karachi residential listings."""

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from housing_service import (
    find_similar_homes,
    query_all_listings,
    query_area_summary,
    query_empty_areas,
    run_housing_etl,
)

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "data" / "raw"
DB_PATH = BASE_DIR / "data" / "cleaned" / "karachi_housing.db"

st.set_page_config(page_title="Karachi Housing Finder", page_icon="🏠", layout="wide")
st.title("🏠 Karachi Housing Finder")
st.caption("Explore cleaned property listings, compare neighborhoods, and find homes closest to your budget and space requirements.")

# Rebuild from the untouched raw CSVs on each app start so the database always reflects source data.
areas_raw_df = pd.read_csv(RAW_DIR / "areas.csv")
listings_raw_df = pd.read_csv(RAW_DIR / "listings_raw.csv")
_, report = run_housing_etl(areas_raw_df, listings_raw_df, DB_PATH)
listings_df = query_all_listings(DB_PATH)
empty_areas_df = query_empty_areas(DB_PATH)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Raw listings", f"{report['raw_listings']:,}")
m2.metric("Duplicates removed", f"{report['duplicates_removed']:,}")
m3.metric("Invalid / outlier prices removed", f"{report['negative_prices_dropped'] + report['outlier_prices_dropped']:,}")
m4.metric("Clean homes", f"{report['clean_listings']:,}")

if not empty_areas_df.empty:
    st.warning("No clean listings currently found in: " + ", ".join(empty_areas_df["area_name"].tolist()))

matcher_tab, market_tab, sql_tab, audit_tab = st.tabs(
    ["🔎 Find a home", "📊 Market charts", "🗂️ Neighborhood SQL", "🧹 Data quality"]
)

with matcher_tab:
    st.subheader("Find homes closest to your requirements")
    c1, c2, c3 = st.columns(3)
    with c1:
        bedrooms = st.selectbox("Bedrooms", [2, 3, 4, 5], index=1)
    with c2:
        sqft = st.slider("Preferred size (Sq Ft)", 900, 4500, 1800, 50)
    with c3:
        budget = st.slider("Budget (PKR Crore)", 1.0, 12.0, 3.8, 0.1)

    area_choices = ["All neighborhoods"] + sorted(listings_df["area_name"].unique().tolist())
    chosen_area = st.selectbox("Neighborhood (optional)", area_choices)
    candidates = listings_df if chosen_area == "All neighborhoods" else listings_df[listings_df["area_name"] == chosen_area]
    matches = find_similar_homes(candidates, bedrooms, sqft, budget, top_n=5)

    st.markdown("#### Your closest matches")
    if matches.empty:
        st.info("No homes are available for this neighborhood filter.")
    else:
        display = matches.copy()
        display["price_crore"] = display["price_crore"].map(lambda x: f"{x:.2f} Cr")
        display["price_per_sqft"] = display["price_per_sqft"].map(lambda x: f"PKR {x:,.0f}" if pd.notna(x) else "—")
        display["match_pct"] = display["match_pct"].map(lambda x: f"{x:.1f}%")
        display = display.rename(columns={
            "listing_id": "Listing ID", "title": "Property", "area_name": "Neighborhood",
            "bedrooms": "Beds", "baths": "Baths", "sqft": "Sq Ft",
            "price_crore": "Price", "price_per_sqft": "Price / Sq Ft",
            "year_built": "Year Built", "match_pct": "Match",
        })
        show_cols = ["Listing ID", "Property", "Neighborhood", "Beds", "Baths", "Sq Ft", "Price", "Price / Sq Ft", "Year Built", "Match"]
        st.dataframe(display[show_cols], use_container_width=True, hide_index=True)
        st.caption("Match percentage is a relative similarity score based on scaled bedrooms, area, and price. It is not a guarantee of property suitability.")

with market_tab:
    st.subheader("Karachi housing market overview")
    st.caption("Charts use the cleaned listings only. Invalid prices and statistical price outliers are excluded.")

    median_by_area = (
        listings_df.groupby("area_name", as_index=False)["price_crore"]
        .median().sort_values("price_crore", ascending=False)
    )
    fig, ax = plt.subplots(figsize=(9, 4.5))
    bars = ax.bar(median_by_area["area_name"], median_by_area["price_crore"])
    ax.set_ylim(bottom=0)
    ax.set_title("Median Price by Neighborhood")
    ax.set_xlabel("Neighborhood")
    ax.set_ylabel("Median price (PKR Crore)")
    ax.tick_params(axis="x", rotation=25)
    ax.bar_label(bars, labels=[f"{v:.2f}" for v in median_by_area["price_crore"]], padding=3)
    fig.tight_layout()
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)
    st.caption("How to read: Each bar shows the median listed price in that neighborhood. Taller bars indicate a higher typical asking price; the vertical axis starts at zero.")

    median_by_bed = listings_df.groupby("bedrooms")["price_crore"].median().reindex([2, 3, 4, 5]).dropna()
    bed_labels = [f"{int(n)} Bed" for n in median_by_bed.index]
    fig, ax = plt.subplots(figsize=(7, 4))
    bars = ax.bar(bed_labels, median_by_bed.values)
    ax.set_ylim(bottom=0)
    ax.set_title("Median Price by Bedroom Count")
    ax.set_xlabel("Bedrooms")
    ax.set_ylabel("Median price (PKR Crore)")
    ax.bar_label(bars, labels=[f"{v:.2f}" for v in median_by_bed.values], padding=3)
    fig.tight_layout()
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)
    st.caption("How to read: Each bar shows the median price for homes with 2, 3, 4, or 5 bedrooms. Compare the bars to see how typical asking prices vary by bedroom count.")

    fig, ax = plt.subplots(figsize=(9, 5))
    for area_name, group in listings_df.groupby("area_name", sort=True):
        ax.scatter(group["sqft"], group["price_crore"], s=75, alpha=0.8, label=area_name)
    ax.set_title("Home Size vs Price")
    ax.set_xlabel("Area (Sq Ft)")
    ax.set_ylabel("Price (PKR Crore)")
    ax.legend(title="Neighborhood", bbox_to_anchor=(1.02, 1), loc="upper left")
    fig.tight_layout()
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)
    st.caption("How to read: Each dot represents one home. Moving right means more floor area; moving up means a higher asking price. Color identifies the neighborhood.")

with sql_tab:
    st.subheader("Neighborhood summary from SQLite")
    minimum = st.selectbox("Minimum listings per neighborhood", [1, 2, 3, 4, 5], index=0)
    st.markdown("**Active neighborhoods (INNER JOIN, GROUP BY, parameterized HAVING)**")
    st.dataframe(query_area_summary(DB_PATH, minimum), use_container_width=True, hide_index=True)
    st.markdown("**Neighborhoods with zero listings (LEFT JOIN, IS NULL)**")
    if empty_areas_df.empty:
        st.success("Every neighborhood has at least one clean listing.")
    else:
        st.dataframe(empty_areas_df, use_container_width=True, hide_index=True)

with audit_tab:
    st.subheader("ETL quality report")
    st.json(report)
    st.markdown("**Cleaned listings**")
    st.dataframe(listings_df, use_container_width=True, hide_index=True)
    st.caption("The source files in data/raw/ are read-only inputs. The ETL writes only to data/cleaned/.")
