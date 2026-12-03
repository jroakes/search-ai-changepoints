# Search and AI changepoints

When organic or referral traffic shifts, the first question is usually whether something changed at Google, Bing or an AI assistant that week. Answering it means checking a dozen vendor blogs, changelogs and status pages, and the dates are easy to get wrong. This repository keeps one curated, dated list of those changes so they can be laid over traffic charts in Google Analytics 4 (GA4), Looker Studio, notebooks or any other analytics tool.

The feed covers Google Search (including Discover, SGE, AI Overviews, AI Mode and the Gemini models behind them), Bing and Copilot, ChatGPT, Perplexity and Claude. It records ranking updates, changes to search and retrieval, model releases that change what most users get, ads launches, and changes to how AI referrals are tracked. Minor features and small tests are left out on purpose; the rules are in [specs/02-inclusion-criteria.md](specs/02-inclusion-criteria.md).

Every event links to the vendor's own announcement (blog post, changelog, release notes, help center page or status dashboard). We never link to competitors, marketing agencies, SEO tool vendors or general marketing blogs. A small number of events the vendor never announced are included with `"evidence": "observed"` and link to primary reporting or the vendor's documentation of what changed.

## Feeds

| Format | URL | Use |
|---|---|---|
| JSON Feed 1.1 | https://jroakes.github.io/search-ai-changepoints/feed.json | Feed readers, scripts; full event fields in `_changepoints` |
| RSS 2.0 | https://jroakes.github.io/search-ai-changepoints/feed.xml | Feed readers, Slack and email alerts |
| CSV | https://jroakes.github.io/search-ai-changepoints/events.csv | Spreadsheets and Looker Studio |
| JSON array | https://jroakes.github.io/search-ai-changepoints/events.json | Notebooks and dashboards |
| Web page | https://jroakes.github.io/search-ai-changepoints/ | Browsing; each event has an anchor |

The backfill runs from February 2011 (Google Panda) to today, with full coverage of Google ranking, indexing and serving updates from February 2022, when the Google Search Status Dashboard history begins.

## Event fields

Each event is one file in [data/events/](data/events/), checked against [schema/event.schema.json](schema/event.schema.json).

| Field | Meaning |
|---|---|
| `start`, `end` | First and last day of the change. `end` is set for rollouts and outages and null for permanent changes. |
| `announced` | The day the vendor first described the change. |
| `date_precision` | `day`, `week` or `month`. |
| `company`, `products` | Who made the change and which products it affects (for example `google-ai-overviews`, `chatgpt`). |
| `category` | `ranking-update`, `search-feature`, `retrieval-change`, `model-release`, `availability-expansion`, `ads`, `measurement`, `publisher-controls` or `outage`. |
| `impact` | `high` when the change is likely to move traffic for many sites, otherwise `medium`. |
| `regions` | `global`, `EU`, or two-letter country codes. |
| `evidence` | `announced` by the vendor, or `observed` when the vendor did not announce it. |
| `source`, `additional_sources` | The vendor's announcement and any other official pages. |

## Overlaying changepoints on a traffic chart

The example below reads a daily sessions export from GA4 (a CSV with `date` and `sessions` columns), loads the feed, and marks high-impact events on the chart. Rollouts with an end date are shaded; single-day changes are drawn as lines.

```python
import pandas as pd
import matplotlib.pyplot as plt

traffic = pd.read_csv("ga4_daily_sessions.csv", parse_dates=["date"])
events = pd.read_csv("https://jroakes.github.io/search-ai-changepoints/events.csv",
                     parse_dates=["start", "end"])

# Keep high-impact events inside the chart's date range.
lo, hi = traffic["date"].min(), traffic["date"].max()
events = events[(events["impact"] == "high") & events["start"].between(lo, hi)]

fig, ax = plt.subplots(figsize=(14, 5))
ax.plot(traffic["date"], traffic["sessions"], color="#333")
for _, ev in events.iterrows():
    if pd.notna(ev["end"]) and ev["end"] > ev["start"]:
        ax.axvspan(ev["start"], ev["end"], alpha=0.12, color="tab:blue")
    else:
        ax.axvline(ev["start"], linestyle="--", linewidth=1, color="tab:red")
    ax.annotate(ev["title"], (ev["start"], ax.get_ylim()[1]), rotation=90,
                fontsize=7, va="top", ha="right")
ax.set_ylabel("Sessions")
plt.tight_layout()
plt.show()
```

Filter by `products` or `company` to match the traffic source you are charting (for example `chatgpt` events against ChatGPT referral sessions). A changepoint on the same date as a traffic shift is a lead to investigate, not proof that the change caused it.

## How the feed stays current

A GitHub Actions job runs every day. It checks the vendor channels in [config/sources.yaml](config/sources.yaml), sends anything new to a drafting agent, validates the result, and has a second agent check each proposed event against the source page and the inclusion criteria before it is published. Items the agents cannot settle are opened as a GitHub issue for a person. The full process is in [specs/01-update-process.md](specs/01-update-process.md) and the sources are in [specs/03-data-sources.md](specs/03-data-sources.md).

### Setup for the automated job

1. In Settings, Pages, publish from the `main` branch, `/docs` folder.
2. In Settings, Secrets and variables, Actions, add the secret `ANTHROPIC_API_KEY`.
3. Optional: add `SCRAPINGBEE_API_KEY` or `FIRECRAWL_API_KEY` so the job can read pages that refuse direct requests (Perplexity's site does).
4. Optional: set the variables `CHANGEPOINTS_DRAFT_MODEL`, `CHANGEPOINTS_VERIFY_MODEL` and `CHANGEPOINTS_MAX_CANDIDATES`.

### Running locally

```bash
pip install -r requirements.txt
python scripts/collect.py          # find new candidates (written to work/candidates.json)
python scripts/agent.py            # draft and check events (needs ANTHROPIC_API_KEY)
python scripts/validate.py         # check every event; add --check-links to test source URLs
python scripts/build_feeds.py      # rebuild docs/
```

## Repository layout

| Path | Contents |
|---|---|
| `data/events/` | One JSON file per event |
| `docs/` | Published feeds and web page (served by GitHub Pages) |
| `specs/` | Update process, inclusion criteria, data sources |
| `config/` | Sources to check and domains events may link to |
| `prompts/` | Instructions for the drafting and checking agents |
| `scripts/` | Collector, agents, validator, feed builder |
| `state/` | What each source looked like at the last run, and every decision the agents made |

## Limits

- Google core updates from 2018 to 2021 are missing because Google announced them on social media rather than on its own sites, and the Status Dashboard history starts in 2022.
- Vendors sometimes change things without saying so. The weekly search for unannounced changes catches some of these, but not all.
- Dates are the vendor's dates. A rollout can reach a given country or site days after the stated start.

## License

Code is under the [MIT License](LICENSE). Event data and feeds are under [CC BY 4.0](LICENSE-DATA). Corrections and suggestions are welcome as issues or pull requests; please link the vendor's own announcement.
