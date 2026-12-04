# Interview log: Bike-share data pipeline (BS)

| Topic | Answer | Source | Facts |
|---|---|---|---|
| Ingestion | A Python job downloads the monthly open-data trip files and loads them into DuckDB | CV, P | BS-F1 |
| Modelling | dbt Core star schema: one fact table, three dimensions | CV, P | BS-F2 |
| Tests | dbt tests for unique and not-null keys and accepted values | P | BS-F3 |
| Scheduling | Monthly runs in GitHub Actions, not Airflow | CV, P | BS-F4, BS-X2 |
| Docker | A Docker image for running it locally | CV, P | BS-F5 |
| Repository | Public, with a README that explains the design | CV, P | BS-F6 |
| "Production-grade" | A learning project; it has no users | CV, P | BS-X1 |

## Open questions

