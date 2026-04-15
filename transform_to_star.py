"""
Transforms RAW Excel files into a clean Power BI-ready Star Schema using raw transactional data.

Output (data/star_schema/):
  - dim_customer.parquet
  - dim_channel.parquet
  - fact_transactions.parquet

Goals:
1. Drill-Down Capability: PowerBI can now see individual merchants, days, and destination banks.
2. Complete Deduplication: customer_info.xlsx inherently contained exact duplicate rows (copy-pasted 3x). 
   This script drops all exact duplicates via Pandas before passing them to the Star Schema.
3. Pure Unpivoted Fact Table: Instead of aggregations like `Total_Spend`, we present individual rows
   in `Fact_Transactions` allowing DAX measures to calculate average ticket sizes, weekend vs weekday spending,
   and dynamic merchant-level distinct counts on the fly!
"""

import os
import duckdb
import pandas as pd
#configs
DATA_DIR   = "data"
CLUSTER_CSV = os.path.join(DATA_DIR, "cluster_assignments.csv")
OUTPUT_DIR = os.path.join(DATA_DIR, "star_schema")
os.makedirs(OUTPUT_DIR, exist_ok=True)
#load raw excels and deduplicate them
print("Loading and deduplicating raw Excel files (this may take a moment)...")

def load_and_dedupe(filename):
    path = os.path.join(DATA_DIR, filename)
    df = pd.read_excel(path).drop_duplicates()
    # Standardize column headers to uppercase for safe duckdb mapping
    df.columns = df.columns.str.strip().str.upper()
    return df

customer = load_and_dedupe("customer_info.xlsx")
cc       = load_and_dedupe("credit_card.xlsx")
dc       = load_and_dedupe("debit_card.xlsx")
dig      = load_and_dedupe("financial_digital.xlsx")
ip_in    = load_and_dedupe("incoming_instapay.xlsx")
ip_out   = load_and_dedupe("outgoing_instapay.xlsx")

# load cluster assignments if available
if os.path.exists(CLUSTER_CSV):
    print("Loading cluster_assignments.csv...")
    clusters = pd.read_csv(CLUSTER_CSV)
    clusters.columns = clusters.columns.str.strip().str.upper()
    if "CUST_NUM" in clusters.columns:
        clusters["CUST_NUM"] = pd.to_numeric(clusters["CUST_NUM"], errors="coerce").astype("Int64").astype(str)
else:
    print("WARNING: cluster_assignments.csv not found. All customers will default to Cluster -1.")
    clusters = pd.DataFrame(columns=["CUST_NUM", "CLUSTER"])

#setup connection to a duckdb instance
con = duckdb.connect()


# Dim_Customer
# grain: one deduplicated row per customer + AI Cluster tag
print("\nBuilding Dim_Customer …")

dim_customer_sql = """
SELECT
    CAST(c.CUST_NUM AS VARCHAR)       AS cust_num,
    CAST(c.PROVINCE AS VARCHAR)       AS province,
    CAST(c.REGION AS VARCHAR)         AS region,
    CAST(c.EDUCATION AS VARCHAR)      AS education,
    CAST(c.AGE AS SMALLINT)           AS age,
    CAST(c.TENURE AS FLOAT)           AS tenure,
    CAST(c.BUSINESS_OWNER AS VARCHAR) AS business_owner,
    CAST(c.DIGITAL_FLAG AS VARCHAR)   AS digital_flag,
    CAST(c.INCOME_SOURCE AS VARCHAR)  AS income_source,
    CAST(c.GENDER AS VARCHAR)         AS gender,
    CAST(c.MARITAL_STATUS AS VARCHAR) AS marital_status,
    CAST(COALESCE(cls.CLUSTER, -1) AS INTEGER) AS cluster_id
FROM customer c
LEFT JOIN clusters cls 
  ON CAST(c.CUST_NUM AS VARCHAR) = CAST(cls.CUST_NUM AS VARCHAR)
"""
dim_customer = con.execute(dim_customer_sql).df()
print(f"  Shape: {dim_customer.shape}")

# Dim_Channel
# Static lookup table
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

# 4. Fact_Transactions (The core raw unpivot)
#    Grain: one row per single transaction.

# REASONING:
#   By keeping transactions atomic, PowerBI can execute dynamic Time Intelligence
#   We dynamically map the bespoke metadata columns (Merchants, Destination Banks) 
#   into three generic string slots: detail_1, detail_2, and sub_channel.
print("\nBuilding Fact_Transactions …")

fact_txn_sql = """
-- ── Credit Card ───────────────────────────────────────────────────────────
SELECT
    CAST(CUST_NUM AS VARCHAR)       AS cust_num,
    CAST(1 AS TINYINT)              AS channel_id,
    CAST(DATE AS TIMESTAMP)         AS txn_datetime,
    CAST(AMOUNT AS DOUBLE)          AS amount,
    CAST(CHANNEL AS VARCHAR)        AS sub_channel,
    CAST(MERCH_GROUP AS VARCHAR)    AS detail_1,
    CAST(MERCH_NAME AS VARCHAR)     AS detail_2
FROM cc

UNION ALL

-- ── Debit Card ────────────────────────────────────────────────────────────
SELECT
    CAST(CUST_NUM AS VARCHAR)       AS cust_num,
    CAST(2 AS TINYINT)              AS channel_id,
    CAST(DATE AS TIMESTAMP)         AS txn_datetime,
    CAST(AMOUNT AS DOUBLE)          AS amount,
    CAST(CHANNEL AS VARCHAR)        AS sub_channel,
    NULL                            AS detail_1,
    NULL                            AS detail_2
FROM dc

UNION ALL

-- ── Financial Digital ─────────────────────────────────────────────────────
SELECT
    CAST(CUST_NUM AS VARCHAR)       AS cust_num,
    CAST(3 AS TINYINT)              AS channel_id,
    CAST(DATE_AND_TIME AS TIMESTAMP)AS txn_datetime,
    CAST(AMOUNT AS DOUBLE)          AS amount,
    CAST(CHANNEL AS VARCHAR)        AS sub_channel,
    CAST(TRAN_TYPE AS VARCHAR)      AS detail_1,
    NULL                            AS detail_2
FROM dig

UNION ALL

-- ── InstaPay Incoming ─────────────────────────────────────────────────────
SELECT
    CAST(CUST_NUM AS VARCHAR)       AS cust_num,
    CAST(4 AS TINYINT)              AS channel_id,
    CAST(DATE AS TIMESTAMP)         AS txn_datetime,
    CAST(AMOUNT AS DOUBLE)          AS amount,
    NULL                            AS sub_channel,
    CAST(SRC_BANK_NAME AS VARCHAR)  AS detail_1,
    CAST(BPI_ACCT_TYPE AS VARCHAR)  AS detail_2
FROM ip_in

UNION ALL

-- ── InstaPay Outgoing ─────────────────────────────────────────────────────
SELECT
    CAST(CUST_NUM AS VARCHAR)       AS cust_num,
    CAST(5 AS TINYINT)              AS channel_id,
    CAST(DATE AS TIMESTAMP)         AS txn_datetime,
    CAST(AMOUNT AS DOUBLE)          AS amount,
    CAST(CHANNEL AS VARCHAR)        AS sub_channel,
    CAST(RCV_BANK_NAME AS VARCHAR)  AS detail_1,
    NULL                            AS detail_2
FROM ip_out
"""
fact_transactions = con.execute(fact_txn_sql).df()

fact_transactions["cust_num"]     = fact_transactions["cust_num"].astype("string")
fact_transactions["sub_channel"]  = fact_transactions["sub_channel"].astype("string")
fact_transactions["detail_1"]     = fact_transactions["detail_1"].astype("string")
fact_transactions["detail_2"]     = fact_transactions["detail_2"].astype("string")

print(f"  Shape: {fact_transactions.shape[0]:,} total transactions successfully unpivoted.")

#details on detail1 and detail2:
#Credit Card (Channel 1)
#detail_1 Merchant Group (e.g., Grocery, Gas, Dining)
#detail_2 Merchant Name (e.g., SM Market, Shell)
#Debit Card (Channel 2)
#(Both are NULL because Debit didn't have extra details in the raw data)
#Financial Digital (Channel 3)
#detail_1 Transaction Type (e.g., Bills Payment, Load)
#detail_2 NULL
#InstaPay Incoming (Channel 4)
#detail_1 Source Bank Name (e.g., BDO, GCash)
#detail_2 BPI Account Category
#InstaPay Outgoing (Channel 5)
#detail_1 Receiving Bank Name (e.g., Maya, UnionBank)
#detail_2 NULL
# 5export to Parquet & CSV
print("\nExporting to Parquet & CSV …")

tables = {
    "dim_customer":       dim_customer,
    "dim_channel":        dim_channel,
    "fact_transactions":  fact_transactions,
}

for name, df in tables.items():
    parquet_path = os.path.join(OUTPUT_DIR, f"{name}.parquet")
    csv_path     = os.path.join(OUTPUT_DIR, f"{name}.csv")
    df.to_parquet(parquet_path, index=False, engine="pyarrow")
    df.to_csv(csv_path, index=False)
    print(f"  {name:<32} → {df.shape[0]:>7,} rows × {df.shape[1]:>2} cols")

con.close()
print("\nRAW DATA Star Schema export complete.")
