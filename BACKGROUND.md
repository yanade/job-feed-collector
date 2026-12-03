# Background: why and how this project was built

## Why I built it

I am looking for my first commercial data engineering role in the UK. I wanted to automate my job search from start to finish: find open junior vacancies every morning, then tailor my CV to each role I decide to apply for. This repository is the first half, the vacancy collection. The CV half stays private because it is built on my personal data.

Checking every job board by hand took a lot of time and gave very little back. The same vacancy appeared on several sites, searches for junior roles returned senior ones, and some adverts had already closed by the time I opened them. I wanted one short list each morning with only new, open roles at my level.

I planned it in two stages from the start: first a tool that works for my own search, then a proper data project I could show. That is why it has a clear rule for what counts as open, state between runs, tests, and settings kept out of the code.

## What went wrong first, and what changed

My first version did not use code for collection at all. An AI agent ran web searches every morning, opened the vacancy pages, judged each one and showed me a shortlist.

The first runs gave almost nothing I could apply for. In one trial run the agent read 32 candidate vacancies: 21 of them were closed or their pages would not load, and none of the 12 it showed me was worth taking. In a later run, 275 search results were narrowed down to 5 shortlisted vacancies, and only 1 of the 5 was still open.

When I looked at why, the causes were in the method itself:

- **The search returned stale pages.** Its index still held adverts that employers had already removed.
- **The agent could not read many pages.** Some job sites build the page with JavaScript, some block automated reading, and some links led to auto-apply pages or redirects instead of the vacancy.
- **The agent misjudged what it read.** Several times it marked a vacancy as open, and when I opened the link myself it was closed.
- **The search ignored instructions.** Queries limited to one site often returned other sites, and many results were lists of jobs rather than single adverts.

I decided this could not be fixed by tuning the search rules, so I changed the approach. Collection is now done by code that calls job APIs and ATS feeds directly, and runs in GitHub Actions. It follows one rule: **a vacancy counts as open only if it is in today's feed from the source itself**.

## Sources

### Why these sources

The collector uses only sources with an official API or a public job feed: Reed, Adzuna, a data engineering job board and the public ATS feeds of selected employers. A vacancy that is in the source's own feed today is open; there is no page scraping and no guessing.

### Job alert emails (outside this repository for now)

Some sites have no API that allows automated collection, but they send job alerts by email. In my own search these alerts go to a separate mailbox and are read in a separate step that is not part of this repository yet:

| Source | Why email |
|---|---|
| LinkedIn | No public jobs API, and its terms forbid automated access to the site. Its own job alert emails are the legitimate way to receive its vacancies |
| Civil Service Jobs | Public sector job site; its vacancies arrive through its own alert emails |
| NHS Jobs | Public sector job site; its vacancies arrive through its own alert emails |

### Sources I chose not to use

| Source | Reason |
|---|---|
| Indeed | Not suitable for automated collection; in search results its pages were lists of adverts, not single adverts |
| Glassdoor | Its listings sync from Indeed, it has no public API, and it needs a login |
| Totaljobs | Not suitable for automated collection |
| WeAreDevelopers | Aggregator with unreliable level and salary data |
| Aggregators with auto-apply | Unreliable posting dates; one showed a vacancy already closed at the employer |

## Design decisions

- **Feed presence means open.** No page scraping and no guessing from dates in search snippets.
- **Employer watch list in a separate file.** Employers are listed in their own file (`settings/employers.csv`, with an example in the repository), and the feeds of active employers are checked on every run, so new vacancies appear even when they are not on job boards.
- **Settings outside the code, checked strictly.** Locations, posting age, filter words and limits live in `settings/collector_settings.yaml` (with an example in the repository). An unknown key or a word where a number is expected stops the run instead of silently falling back to a default.
- **No data committed to the repository.** Collected vacancies belong to their publishers, so results go to an artifact, and run state goes to the Actions cache.
- **State behind one module.** All reads and writes of state go through `scripts/state_store.py`, so the storage can change without touching the collector logic. State is written through a temporary file, so a failed run cannot leave half a JSON file.
- **No third-party packages.** Everything runs on the Python standard library.

## How I used AI in this project

In this project I made a deliberate choice: Claude Code wrote the code and the tests. I wanted to see how well AI works with minimal human control, when it is given only a general outline of the task. My part was to set the requirements, make the design decisions described above and review the work.

I read all the code after Claude Code wrote it and checked the key parts. I also checked facts: I compared the output with the real vacancies and their sources, and when something looked wrong, I asked Claude Code to add local tests that would catch it.

The result answered my question. The first version, built on a general outline, gave confident results that were mostly wrong: in one run 21 of 32 vacancies it read were closed or would not open, and in another only 1 of 5 shortlisted vacancies was still open. Once I described how the collection should work from a data engineering point of view (official APIs and feeds, one clear rule for what counts as open, state between runs), the AI produced a much more reliable result. In its first full run the new collector gathered 93 vacancies, 83 of them with the full advert text, so most did not need to be opened page by page. Knowing how a system should work made the AI far more effective.

## Next steps

- Store run state in Amazon S3 instead of the Actions cache, with access from GitHub Actions through OIDC.
- Read job alert emails (LinkedIn, Civil Service Jobs, NHS Jobs) in the collector itself through the Gmail API, so that vacancies from email go through the same cleaning, deduplication and state as the API sources.
