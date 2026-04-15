# Bank Transactions Analysis

Customer segmentation and behavioral analytics pipeline built on multi-channel banking transaction data. The project spans data preparation, exploratory analysis, feature engineering, unsupervised clustering, star schema transformation, and executive dashboard delivery via Power BI.

## Data Sources

Six raw Excel files under `data/`:

| File | Records | Key Columns |
|---|---|---|
| `customer_info.xlsx` | 138,444 (46,150 unique) | Demographics: age, tenure, province, region, education, gender, etc. |
| `credit_card.xlsx` | 33,126 | Merchant group, merchant name, amount, channel, country |
| `debit_card.xlsx` | 369,594 | Channel, date, time, amount |
| `financial_digital.xlsx` | 174,613 | Amount, date/time, channel, transaction type |
| `incoming_instapay.xlsx` | 80,042 | Amount, source bank, BPI account type |
| `outgoing_instapay.xlsx` | 40,829 | Amount, channel, receiving bank |

Customer info contained exact-duplicate rows (copy-pasted 3x), which the pipeline removes during preparation.

## Pipeline

### 1. Data Preparation and Feature Engineering (`agg-clean.ipynb`, `data-prep.ipynb`)

- Loads all six raw Excel files and standardizes column names to snake_case.
- Replaces disguised nulls (`NO_DATA`) with proper NA values and fills missing categoricals with `UNKNOWN`.
- Deduplicates `customer_info` (66.7% exact duplicates, confirmed as copy-paste artifact).
- Normalizes dates across all transaction tables.
- Aggregates each channel per customer into monetary, behavioral, and temporal features (e.g., txn count, avg spend, recency days, active span, unique merchants/banks).
- Merges all channel aggregations onto the customer base via left join, producing a 74-column feature matrix for 46,150 customers.
- Engineers cross-channel features: `channels_used`, `total_outflow`, `total_inflow`, `net_flow`, channel share ratios, `instapay_direction`.
- Outputs `data/customer_features.csv`.

### 2. Exploratory Data Analysis (`eda.ipynb`)

- Drops zero-variance columns (`idv_or_org`, `segment`, `subsegment`).
- Investigates anomalous ages (0 and 122); concludes they are legitimate edge cases (parental accounts, long-tenured seniors) with negligible population impact.
- Performs correlation analysis (Pearson and Spearman) to identify and drop 18 redundant features with high inter-correlation.
- Detects extreme skew in spend and count features (skew up to 44.9), confirming the need for transformation before clustering.
- Runs IQR-based outlier detection across all numeric columns.
- Outputs `data/cleaned_data.parquet` (53 features after pruning).

### 3. Data Cleaning for Clustering (`agg-clean.ipynb`)

- Analyzes skewness, kurtosis, and zero-percentage for all numeric features.
- Creates binary activity flags (`cc_active`, `dc_active`, `dig_active`, `ip_in_active`, `ip_out_active`) to separate "never-used" from "active-user" distributions.
- Imputes recency/span features for inactive users using the 99th percentile of active users.
- Filters near-constant features (>70% same value), dropping 31 features.
- Performs spearman correlation filtering (threshold 0.85), dropping 3 more.
- Runs VIF multicollinearity check (threshold 10), dropping 1 more (`dc_avg_time`).
- Final model feature set: 18 features mixing numeric behavioral, binary channel flags, and categorical demographics.
- Outputs `data/clustering_data.csv`.

### 4. Clustering (`cluster.ipynb`)

- Uses K-Prototypes (from `kmodes`) to handle mixed numeric and categorical features natively.
- Validates clusterability via Hopkins statistic (H = 0.89, strongly clusterable).
- Sweeps k=2..8 across gamma values {0.5, 1.0, 2.0}, evaluating cost (elbow), silhouette, and Calinski-Harabasz.
- Selects k=4, gamma=0.5 based on best silhouette (0.32) and acceptable interpretability.
- Profiles each cluster on numeric means, channel activity rates, and categorical modes.
- Exports `data/cluster_assignments.csv` mapping each `cust_num` to a cluster label.

### 5. Star Schema Transformation (`transform_to_star.py`)

- Transforms raw Excel data into a Power BI-ready star schema using DuckDB for in-memory SQL.
- Produces three tables under `data/star_schema/`:
  - `dim_customer.parquet` -- one deduplicated row per customer with demographics and cluster ID.
  - `dim_channel.parquet` -- static lookup mapping channel IDs to names and flow direction.
  - `fact_transactions.parquet` -- atomic (one row per transaction) fact table unioning all five channel sources. Channel-specific metadata is mapped into generic `detail_1`, `detail_2`, and `sub_channel` columns.
- Keeping transactions atomic allows DAX to compute dynamic aggregations (avg ticket size, weekend vs weekday, merchant-level counts) on the fly.
- Also exports CSV copies for compatibility.

### 6. Power BI Dashboard (`BIDashboard.pbix`)

Three-page executive dashboard consuming the star schema output:

- Customer overview and demographic breakdowns.
- Channel-level transaction analytics with drill-down capability.
- Market intelligence: competitor liquidity flow and merchant spending patterns using DAX measures on `fact_transactions`.

## Project Structure

```
BankTransactionsAnalysis/
  data/
    credit_card.xlsx
    debit_card.xlsx
    financial_digital.xlsx
    incoming_instapay.xlsx
    outgoing_instapay.xlsx
    customer_info.xlsx
    customer_features.csv
    cleaned_data.parquet
    clustering_data.csv
    cluster_assignments.csv
    dashboard_data.csv
    star_schema/
      dim_customer.parquet / .csv
      dim_channel.parquet / .csv
      fact_transactions.parquet / .csv
  agg-clean.ipynb          # Data prep, feature engineering, cleaning
  data-prep.ipynb          # Initial inspection and aggregation
  eda.ipynb                # Exploratory data analysis
  cluster.ipynb            # K-Prototypes clustering
  transform_to_star.py     # Star schema ETL script
  BIDashboard.pbix         # Power BI dashboard
  markdowns/               # Exported notebook markdowns
```

## Requirements

- Python 3.10+
- pandas, numpy, matplotlib, seaborn, scipy
- scikit-learn
- kmodes
- duckdb
- pyarrow (for parquet I/O)
- statsmodels (for VIF analysis)
- Power BI Desktop (for viewing the dashboard)

Install Python dependencies:

```bash
pip install pandas numpy matplotlib seaborn scipy scikit-learn kmodes duckdb pyarrow statsmodels openpyxl
```

## Usage

1. Place the six raw Excel files in `data/`.
2. Run `data-prep.ipynb` to inspect raw data and produce initial aggregations.
3. Run `agg-clean.ipynb` to engineer features, clean, and export clustering-ready data.
4. Run `eda.ipynb` for exploratory analysis and feature pruning.
5. Run `cluster.ipynb` to perform K-Prototypes clustering and export cluster assignments.
6. Run `transform_to_star.py` to build the star schema for Power BI.
7. Open `BIDashboard.pbix` in Power BI Desktop and point it at the `data/star_schema/` directory.

## Key Findings

- 46,150 unique customers across five banking channels (credit card, debit card, financial digital, InstaPay in, InstaPay out).
- Debit card is the most widely used channel (55.5% of active customers), while credit card usage is sparse (4.6%).
- Transaction amounts are heavily right-skewed across all channels, requiring log-like transformations for modeling.
- Four distinct customer segments were identified:
  - Cluster 0 (45.3%): Debit-dominant, traditional, low channel diversity.
  - Cluster 1 (18.5%): Multi-channel power users, heavy outbound InstaPay, digitally flagged.
  - Cluster 2 (18.0%): Inbound-focused, high InstaPay receiving activity.
  - Cluster 3 (18.2%): Digital-first, active across digital and InstaPay channels but minimal outbound transfers.
