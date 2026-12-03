# Operations Data Analyst, Harbourline Freight

## Story

Harbourline Freight is a regional haulage firm with 12 depots. When I joined, every depot emailed a
CSV export of the day's deliveries and an analyst pasted them into one spreadsheet each morning.
I wrote a Python script that loads the exports into a PostgreSQL database, scheduled it with cron on
an office server, and moved the weekly reports onto SQL views. Later I added simple checks that warn
when a depot's file is missing or has far fewer rows than usual, and built a Power BI dashboard on
top of the views for the operations manager.

## Facts

- [HF-F1] Wrote a Python script that loads the daily CSV exports of 12 depots into PostgreSQL.
- [HF-F2] The script replaced a manual copy-paste that took about 2 hours each working day.
- [HF-F3] Scheduled the script with cron on an on-premises Linux server.
- [HF-F4] Wrote the SQL views behind the weekly delivery reports (joins, window functions, CTEs).
- [HF-F5] Added data checks that email the team when a depot file is missing or has under half its usual row count.
- [HF-F6] Built a Power BI dashboard on the SQL views, used by the operations manager every week.
- [HF-F7] Keep the scripts in a Git repository on the company's GitLab.
