# Bike-share data pipeline (personal project)

## Story

A personal project to learn the modern tools. A city publishes its bike-share trips as open data. I
wrote a small Python job that downloads the monthly files, loads them into DuckDB and models them
with dbt Core into a star schema, with dbt tests on keys. It runs monthly in GitHub Actions and the
code and README are public on GitHub.

## Facts

- [BS-F1] Wrote a Python job that downloads monthly open-data bike-share trip files and loads them into DuckDB.
- [BS-F2] Modelled the data with dbt Core into a star schema (one fact table, three dimensions).
- [BS-F3] Added dbt tests for unique and not-null keys and for accepted values.
- [BS-F4] Scheduled the pipeline monthly with GitHub Actions.
- [BS-F5] Packaged the job in a Docker image for local runs.
- [BS-F6] The repository is public with a README that explains the design.
