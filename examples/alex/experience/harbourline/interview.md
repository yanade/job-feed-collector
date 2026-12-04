# Interview log: Operations Data Analyst, Harbourline Freight (HF)

| Topic | Answer | Source | Facts |
|---|---|---|---|
| Daily load | A Python script loads the daily CSV exports of all 12 depots into PostgreSQL | CV, P | HF-F1 |
| Time saved | "Hours" was about 2 hours of copy-paste by an analyst every working day | CV, P | HF-F2 |
| Scheduling | cron on an on-premises Linux server in the office; there was never any Airflow | P | HF-F3, HF-X2 |
| Reports | SQL views with joins, window functions and CTEs behind the weekly delivery reports | CV, P | HF-F4 |
| Data quality | Checks email the team when a depot file is missing or has under half its usual rows | CV, P | HF-F5 |
| Dashboard | Power BI on the SQL views, opened by the operations manager every week | CV, P | HF-F6 |
| Version control | Scripts are in a Git repository on the company's GitLab | P | HF-F7 |
| "Led" | Built it alone on own initiative; nobody reported to Alex | CV, P | HF-X1 |
| "Cloud" | Server and database are on premises; nothing runs in a cloud | CV, P | HF-X3 |

## Open questions

