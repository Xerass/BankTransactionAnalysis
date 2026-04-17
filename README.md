# Bank Transactions Analysis

Customer segmentation and behavioral analytics pipeline built on multi-channel banking transaction data. This project transforms raw transaction logs into actionable business intelligence through a complete data science lifecycle, culminating in a high-impact Power BI dashboard.

## Data Sources

The analysis integrates six distinct data streams representing core banking channels:

| Channel | Focus |
|---|---|
| **Customer Info** | Demographics and account metadata for 46,150 unique clients. |
| **Credit Card** | Merchant-level spending, country-specific transactions, and channel usage. |
| **Debit Card** | High-volume daily transactions and temporal spending patterns. |
| **Digital/Financial** | Mobile app interactions and specialized digital service usage. |
| **InstaPay (In/Out)** | Inter-bank liquidity flows and P2P transfer behaviors. |

## Analytics Pipeline

The project follows a structured sequence from raw data ingestion to executive reporting:

1.  **Engineering & Cleaning**: Standardizing disparate schemas, deduplicating records, and handling "NO_DATA" disguised nulls.
2.  **Feature Aggregation**: Engineering a 74-column feature matrix capturing RFM (Recency, Frequency, Monetary) metrics across all channels.
3.  **Exploratory Analysis**: Statistical pruning of redundant features via correlation analysis and VIF multicollinearity checks.
4.  **Behavioral Clustering**: Implementing K-Prototypes to handle mixed numerical and categorical data, identifying four distinct customer personas.
5.  **Star Schema ETL**: Transforming cleaned data into a high-performance relational model (Fact and Dimension tables) using DuckDB.

## Dashboard Visuals

The final output is an executive Power BI dashboard that provides both macro-level trends and micro-level segment deep dives.

### Executive Overview
![Executive Overview](./imgs/overview.png)
*This view provides a comprehensive look at the bank's health, highlighting the dominance of debit card transactions (55.5% active users) and the overall distribution of customer demographics across regions.*

### Customer Personas
![Customer Personas](./imgs/personaview.png)
*A granular breakdown of the four identified clusters. This enables targeted marketing by distinguishing between "Multi-channel power users" who drive digital growth and "Debit-dominant traditionalists" who may require different engagement strategies.*

### Market Intelligence
![Market Intelligence](./imgs/marketintelligence.png)
*A deep dive into capital flight and merchant spending. By tracking InstaPay flows to receiving banks and identifying top merchant categories, the bank can pinpoint where liquidity is leaving the ecosystem and which merchant partnerships to prioritize.*

## Project Structure

```bash
BankTransactionsAnalysis/
├── data/                  # Raw Excel sources and star schema outputs
├── imgs/                  # Dashboard screenshots and assets
├── agg-clean.ipynb        # Feature engineering and cleaning
├── cluster.ipynb          # K-Prototypes clustering implementation
├── eda.ipynb              # Exploratory data analysis and pruning
├── transform_to_star.py   # DuckDB ETL pipeline for Power BI
└── BIDashboard.pbix       # Final Power BI Dashboard
```

## Key Insights

- **Segment Diversity**: Identified four clear personas, including a highly profitable "Digital-first" segment (18.2% of base).
- **Channel Adoption**: Discovered significant growth opportunities in credit card products, currently utilized by only 4.6% of the base.
- **Liquidity Tracking**: Mapped outbound InstaPay patterns, identifying the top three competitor banks capturing customer funds.
- **Data Quality**: Resolved major duplication issues in raw customer records, ensuring a single source of truth for demographics.
