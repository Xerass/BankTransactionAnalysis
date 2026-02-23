"""
Transforms dashboard_data.csv into a Power BI-ready Star Schema.

Output (data/star_schema/):
  - dim_customer.parquet
  - dim_channel.parquet
  - fact_channel_aggregates.parquet
  - fact_customer_summary.parquet
  - (+ CSV mirrors for direct Power BI Desktop connections)

Strategy:
  DuckDB handles the heavy column-rename + UNION ALL unpivot in pure SQL,
  keeping memory usage flat and execution fast on the 46k-row dataset.
  Pandas finalises dtypes and writes Parquet via PyArrow.
"""

import os
import duckdb
import pandas as pd

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DATA_DIR   = "data"
INPUT_CSV  = os.path.join(DATA_DIR, "dashboard_data.csv")
OUTPUT_DIR = os.path.join(DATA_DIR, "star_schema")
os.makedirs(OUTPUT_DIR, exist_ok=True)

con = duckdb.connect()

# ---------------------------------------------------------------------------
# Load source into DuckDB (zero-copy scan)
# ---------------------------------------------------------------------------
print("Loading dashboard_data.csv …")
con.execute(f"CREATE VIEW raw AS SELECT * FROM read_csv_auto('{INPUT_CSV}', header=true)")
row_count = con.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
print(f"  Source rows: {row_count:,}")


# ---------------------------------------------------------------------------
# Dim_Customer
#    Grain: one row per customer (cust_num is the natural PK)
# ---------------------------------------------------------------------------
print("\nBuilding Dim_Customer …")
dim_customer_sql = """
SELECT
    CAST(cust_num        AS VARCHAR)  AS cust_num,
    CAST(province        AS VARCHAR)  AS province,
    CAST(region          AS VARCHAR)  AS region,
    CAST(education       AS VARCHAR)  AS education,
    CAST(age             AS SMALLINT) AS age,
    CAST(tenure          AS FLOAT)    AS tenure,
    CAST(business_owner  AS VARCHAR)  AS business_owner,
    CAST(digital_flag    AS VARCHAR)  AS digital_flag,
    CAST(income_source   AS VARCHAR)  AS income_source,
    CAST(gender          AS VARCHAR)  AS gender,
    CAST(marital_status  AS VARCHAR)  AS marital_status
FROM raw
"""
dim_customer = con.execute(dim_customer_sql).df()
print(f"  Shape: {dim_customer.shape}  |  Nulls: {dim_customer.isnull().sum().sum()}")


# ---------------------------------------------------------------------------
# Dim_Channel
#    Static 5-row lookup — hardcoded, no source dependency
# ---------------------------------------------------------------------------
print("\nBuilding Dim_Channel …")
dim_channel = pd.DataFrame([
    {"channel_id": 1, "channel_code": "cc",     "channel_name": "Credit Card",         "flow_direction": "Outflow"},
    {"channel_id": 2, "channel_code": "dc",     "channel_name": "Debit Card",           "flow_direction": "Outflow"},
    {"channel_id": 3, "channel_code": "dig",    "channel_name": "Financial Digital",    "flow_direction": "Outflow"},
    {"channel_id": 4, "channel_code": "ip_in",  "channel_name": "InstaPay Incoming",    "flow_direction": "Inflow"},
    {"channel_id": 5, "channel_code": "ip_out", "channel_name": "InstaPay Outgoing",    "flow_direction": "Outflow"},
])
dim_channel["channel_id"] = dim_channel["channel_id"].astype("int8")
print(f"  Shape: {dim_channel.shape}")


# ---------------------------------------------------------------------------
# Fact_Channel_Aggregates
#
#    Each channel block SELECTs from `raw`, renames its specific columns into
#    the canonical schema, and carries NULLs for dimensions it doesn't have.
#    The five blocks are UNION ALL'd into one tall table.
#
#    Canonical columns:
#      cust_num, channel_id,
#      Txn_Count, Total_Volume, Avg_Volume, Max_Volume,
#      Unique_Dimension_1, Unique_Dimension_2, Unique_Dimension_3,
#      Recency_Days, Active_Span
#
#    Unique_Dimension semantics per channel:
#      CC  : Dim1=merchants, Dim2=categories, Dim3=countries
#      DC  : Dim1=channels,  Dim2=NULL,       Dim3=NULL
#      DIG : Dim1=channels,  Dim2=types,      Dim3=NULL
#      IPIN: Dim1=sources,   Dim2=acct_types, Dim3=NULL
#      IPOUT: Dim1=dest,     Dim2=NULL,       Dim3=NULL
# ---------------------------------------------------------------------------
print("\nBuilding Fact_Channel_Aggregates …")

fact_channel_sql = """
-- ── Credit Card (channel_id = 1) ──────────────────────────────────────────
SELECT
    CAST(cust_num              AS VARCHAR)  AS cust_num,
    CAST(1                     AS TINYINT)  AS channel_id,
    CAST(cc_txn_count          AS INTEGER)  AS Txn_Count,
    CAST(cc_total_spend        AS DOUBLE)   AS Total_Volume,
    CAST(cc_avg_spend          AS DOUBLE)   AS Avg_Volume,
    CAST(cc_max_spend          AS DOUBLE)   AS Max_Volume,
    CAST(cc_unique_merchants   AS SMALLINT) AS Unique_Dimension_1,
    CAST(cc_unique_categories  AS SMALLINT) AS Unique_Dimension_2,
    CAST(cc_unique_countries   AS SMALLINT) AS Unique_Dimension_3,
    CAST(cc_recency_days       AS SMALLINT) AS Recency_Days,
    CAST(cc_active_span        AS SMALLINT) AS Active_Span
FROM raw

UNION ALL

-- ── Debit Card (channel_id = 2) ───────────────────────────────────────────
SELECT
    CAST(cust_num              AS VARCHAR)  AS cust_num,
    CAST(2                     AS TINYINT)  AS channel_id,
    CAST(dc_txn_count          AS INTEGER)  AS Txn_Count,
    CAST(dc_total_spend        AS DOUBLE)   AS Total_Volume,
    CAST(dc_avg_spend          AS DOUBLE)   AS Avg_Volume,
    CAST(dc_max_spend          AS DOUBLE)   AS Max_Volume,
    CAST(dc_unique_channels    AS SMALLINT) AS Unique_Dimension_1,
    CAST(NULL                  AS SMALLINT) AS Unique_Dimension_2,   -- not applicable
    CAST(NULL                  AS SMALLINT) AS Unique_Dimension_3,   -- not applicable
    CAST(dc_recency_days       AS SMALLINT) AS Recency_Days,
    CAST(dc_active_span        AS SMALLINT) AS Active_Span
FROM raw

UNION ALL

-- ── Financial Digital (channel_id = 3) ────────────────────────────────────
SELECT
    CAST(cust_num              AS VARCHAR)  AS cust_num,
    CAST(3                     AS TINYINT)  AS channel_id,
    CAST(dig_txn_count         AS INTEGER)  AS Txn_Count,
    CAST(dig_total_spend       AS DOUBLE)   AS Total_Volume,
    CAST(dig_avg_spend         AS DOUBLE)   AS Avg_Volume,
    CAST(dig_max_spend         AS DOUBLE)   AS Max_Volume,
    CAST(dig_unique_channels   AS SMALLINT) AS Unique_Dimension_1,
    CAST(dig_unique_types      AS SMALLINT) AS Unique_Dimension_2,
    CAST(NULL                  AS SMALLINT) AS Unique_Dimension_3,   -- not applicable
    CAST(dig_recency_days      AS SMALLINT) AS Recency_Days,
    CAST(dig_active_span       AS SMALLINT) AS Active_Span
FROM raw

UNION ALL

-- ── InstaPay Incoming (channel_id = 4) ────────────────────────────────────
SELECT
    CAST(cust_num               AS VARCHAR)  AS cust_num,
    CAST(4                      AS TINYINT)  AS channel_id,
    CAST(ip_in_txn_count        AS INTEGER)  AS Txn_Count,
    CAST(ip_in_total_received   AS DOUBLE)   AS Total_Volume,
    CAST(ip_in_avg_received     AS DOUBLE)   AS Avg_Volume,
    CAST(ip_in_max_received     AS DOUBLE)   AS Max_Volume,
    CAST(ip_in_unique_sources   AS SMALLINT) AS Unique_Dimension_1,
    CAST(ip_in_unique_acct      AS SMALLINT) AS Unique_Dimension_2,
    CAST(NULL                   AS SMALLINT) AS Unique_Dimension_3,  -- not applicable
    CAST(ip_in_recency_days     AS SMALLINT) AS Recency_Days,
    CAST(ip_in_active_span      AS SMALLINT) AS Active_Span
FROM raw

UNION ALL

-- ── InstaPay Outgoing (channel_id = 5) ────────────────────────────────────
SELECT
    CAST(cust_num               AS VARCHAR)  AS cust_num,
    CAST(5                      AS TINYINT)  AS channel_id,
    CAST(ip_out_txn_count       AS INTEGER)  AS Txn_Count,
    CAST(ip_out_total_sent      AS DOUBLE)   AS Total_Volume,
    CAST(ip_out_avg_sent        AS DOUBLE)   AS Avg_Volume,
    CAST(ip_out_max_sent        AS DOUBLE)   AS Max_Volume,
    CAST(ip_out_unique_dest     AS SMALLINT) AS Unique_Dimension_1,
    CAST(NULL                   AS SMALLINT) AS Unique_Dimension_2,  -- not applicable
    CAST(NULL                   AS SMALLINT) AS Unique_Dimension_3,  -- not applicable
    CAST(ip_out_recency_days    AS SMALLINT) AS Recency_Days,
    CAST(ip_out_active_span     AS SMALLINT) AS Active_Span
FROM raw
"""
fact_channel = con.execute(fact_channel_sql).df()

# Enforce precise dtypes for Power BI compatibility
fact_channel["cust_num"]            = fact_channel["cust_num"].astype("string")
fact_channel["channel_id"]          = fact_channel["channel_id"].astype("int8")
fact_channel["Txn_Count"]           = fact_channel["Txn_Count"].astype("Int32")
fact_channel["Total_Volume"]        = fact_channel["Total_Volume"].astype("Float64")
fact_channel["Avg_Volume"]          = fact_channel["Avg_Volume"].astype("Float64")
fact_channel["Max_Volume"]          = fact_channel["Max_Volume"].astype("Float64")
fact_channel["Unique_Dimension_1"]  = fact_channel["Unique_Dimension_1"].astype("Int16")
fact_channel["Unique_Dimension_2"]  = fact_channel["Unique_Dimension_2"].astype("Int16")
fact_channel["Unique_Dimension_3"]  = fact_channel["Unique_Dimension_3"].astype("Int16")
fact_channel["Recency_Days"]        = fact_channel["Recency_Days"].astype("Int16")
fact_channel["Active_Span"]         = fact_channel["Active_Span"].astype("Int16")

# Only keep rows where there was at least one transaction (Txn_Count > 0)
# Customers with no activity in a channel remain in Dim_Customer; the absence
# of a fact row is more BI-idiomatic than a row full of zeros.
pre_filter = len(fact_channel)
fact_channel = fact_channel[fact_channel["Txn_Count"] > 0].reset_index(drop=True)
print(f"  Rows pre-filter  : {pre_filter:,}  (= {row_count:,} customers × 5 channels)")
print(f"  Rows post-filter : {len(fact_channel):,}  (active channel-customer combinations only)")
print(f"  Nulls            : {fact_channel[['Total_Volume','Txn_Count']].isnull().sum().sum()}  "
      f"(NULLs in Dim columns are intentional)")


# ---------------------------------------------------------------------------
# Fact_Customer_Summary
#    Grain: one row per customer — cross-channel KPIs
#    These replicate the pre-computed summary columns from agg.ipynb so
#    they are available for row-level ML filtering without DAX.
# ---------------------------------------------------------------------------
print("\nBuilding Fact_Customer_Summary …")

fact_summary_sql = """
SELECT
    CAST(cust_num            AS VARCHAR)  AS cust_num,
    CAST(channels_used       AS TINYINT)  AS Channels_Used,
    CAST(total_txn_count     AS INTEGER)  AS Total_Txn_Count,
    CAST(total_inflow        AS DOUBLE)   AS Total_Inflow,
    CAST(total_outflow       AS DOUBLE)   AS Total_Outflow,
    CAST(net_flow            AS DOUBLE)   AS Net_Flow,
    CAST(cc_share            AS FLOAT)    AS CC_Share,
    CAST(dc_share            AS FLOAT)    AS DC_Share,
    CAST(dig_share           AS FLOAT)    AS Dig_Share,
    CAST(instapay_direction  AS FLOAT)    AS InstaPay_Direction
FROM raw
"""
fact_summary = con.execute(fact_summary_sql).df()
fact_summary["cust_num"] = fact_summary["cust_num"].astype("string")
print(f"  Shape: {fact_summary.shape}  |  Nulls: {fact_summary.isnull().sum().sum()}")


# ---------------------------------------------------------------------------
# Referential Integrity Checks (fail-fast)
# ---------------------------------------------------------------------------
print("\nRunning referential integrity checks …")

valid_custs    = set(dim_customer["cust_num"])
valid_channels = set(dim_channel["channel_id"])

orphan_custs_fact    = set(fact_channel["cust_num"]) - valid_custs
orphan_channels_fact = set(fact_channel["channel_id"]) - valid_channels
orphan_custs_summary = set(fact_summary["cust_num"]) - valid_custs

assert len(orphan_custs_fact)    == 0, f"Orphan customers in fact_channel: {orphan_custs_fact}"
assert len(orphan_channels_fact) == 0, f"Orphan channel_ids in fact_channel: {orphan_channels_fact}"
assert len(orphan_custs_summary) == 0, f"Orphan customers in fact_summary: {orphan_custs_summary}"
assert len(dim_customer) == len(fact_summary), (
    f"Dim_Customer ({len(dim_customer)}) ≠ Fact_Summary ({len(fact_summary)}) — grain mismatch!"
)
print("  ✓ No orphan cust_num references")
print("  ✓ No orphan channel_id references")
print("  ✓ Fact_Customer_Summary grain matches Dim_Customer")

# Volume reconciliation
raw_df = pd.read_csv(INPUT_CSV, usecols=[
    "cc_total_spend", "dc_total_spend", "dig_total_spend",
    "ip_in_total_received", "ip_out_total_sent"
])
raw_total_vol  = raw_df.sum().sum()
fact_total_vol = fact_channel["Total_Volume"].sum()
vol_diff = abs(raw_total_vol - fact_total_vol)
assert vol_diff < 1.0, f"Volume mismatch: raw={raw_total_vol:.2f}, fact={fact_total_vol:.2f}, diff={vol_diff:.4f}"
print(f"  ✓ Total_Volume reconciliation: ₱{fact_total_vol:,.2f}  (diff from raw: {vol_diff:.4f})")


# ---------------------------------------------------------------------------
# Export to Parquet + CSV mirrors
# ---------------------------------------------------------------------------
print("\nExporting to Parquet & CSV …")

tables = {
    "dim_customer":             dim_customer,
    "dim_channel":              dim_channel,
    "fact_channel_aggregates":  fact_channel,
    "fact_customer_summary":    fact_summary,
}

for name, df in tables.items():
    parquet_path = os.path.join(OUTPUT_DIR, f"{name}.parquet")
    csv_path     = os.path.join(OUTPUT_DIR, f"{name}.csv")
    df.to_parquet(parquet_path, index=False, engine="pyarrow")
    df.to_csv(csv_path, index=False)
    print(f"  {name:<32} → {df.shape[0]:>7,} rows × {df.shape[1]:>2} cols  "
          f"({os.path.getsize(parquet_path) / 1024:.1f} KB parquet)")

con.close()

# ---------------------------------------------------------------------------
# Final Summary
# ---------------------------------------------------------------------------
print("\n" + "="*70)
print("Star Schema export complete.")
print(f"Output directory: {os.path.abspath(OUTPUT_DIR)}")
print("="*70)
print("\nTable summary:")
print(f"  {'Table':<32}  {'Rows':>8}  {'Columns':>8}  {'Notes'}")
print(f"  {'-'*32}  {'-'*8}  {'-'*8}  {'-'*30}")
print(f"  {'dim_customer':<32}  {len(dim_customer):>8,}  {dim_customer.shape[1]:>8}  Natural PK = cust_num")
print(f"  {'dim_channel':<32}  {len(dim_channel):>8,}  {dim_channel.shape[1]:>8}  Static 5-row lookup")
print(f"  {'fact_channel_aggregates':<32}  {len(fact_channel):>8,}  {fact_channel.shape[1]:>8}  Active channel-customer rows only")
print(f"  {'fact_customer_summary':<32}  {len(fact_summary):>8,}  {fact_summary.shape[1]:>8}  1 row per customer (cross-channel KPIs)")
print("\nPower BI load order: Dim_Channel → Dim_Customer → Fact tables")
