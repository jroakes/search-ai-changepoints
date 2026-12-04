# Search and AI changepoints

When organic or referral traffic shifts, the first question is usually whether something changed at Google, Bing or an AI assistant that week. Answering it means checking a dozen vendor blogs, changelogs and status pages, and the dates are easy to get wrong. This repository keeps one curated, dated list of those changes so they can be laid over traffic charts in Google Analytics 4 (GA4), Looker Studio, notebooks or any other analytics tool.

The feed covers Google Search (including Discover, SGE, AI Overviews, AI Mode and the Gemini models behind them), Bing and Copilot, ChatGPT, Perplexity and Claude. It records ranking updates, changes to search and retrieval, model releases that change what most users get, ads launches, and changes to how AI referrals are tracked. Minor features and small tests are left out on purpose; the rules are in [specs/02-inclusion-criteria.md](specs/02-inclusion-criteria.md).

Every event links to the vendor's own announcement (blog post, changelog, release notes, help center page, status dashboard, or for some older Google updates the official Google Search accounts on X). We do not link to competitors, marketing agencies or general marketing blogs. Two exceptions are labeled in the data: Google updates that Google confirmed but never published a page about link to the Moz or Search Engine Journal update history (`"evidence": "curated"`), and changes a vendor never announced link to primary reporting or the vendor's documentation of what changed (`"evidence": "observed"`).

## Data files and feeds

The data files hold one row per event with the same columns in every format, so a query written against one works on the others.

| File | URL | Use |
|---|---|---|
| CSV | https://jroakes.github.io/search-ai-changepoints/events.csv | Google Sheets, Looker Studio (formerly Data Studio), Excel, pandas |
| JSON Lines | https://jroakes.github.io/search-ai-changepoints/events.jsonl | BigQuery and other warehouses (one event per line) |
| JSON | https://jroakes.github.io/search-ai-changepoints/events.json | Notebooks, scripts and dashboards (one array of events) |
| RSS 2.0 | https://jroakes.github.io/search-ai-changepoints/feed.xml | Feed readers, Slack and email alerts |
| Web page | https://jroakes.github.io/search-ai-changepoints/ | Browsing with platform, search type and impact filters |

### Columns

| Column | Meaning |
|---|---|
| `event_id` | Stable identifier: start date plus a slug of the title. |
| `start_date`, `end_date` | First and last day of the change (YYYY-MM-DD). `end_date` is set for rollouts and outages and empty for permanent changes. Use `start_date` for chart overlays. |
| `announced_date` | The day the vendor first described the change. |
| `date_precision` | `day`, `week` or `month`. |
| `title`, `summary` | What changed, in one line and in one to three sentences. |
| `company` | Who made the change. |
| `platforms` | Where the traffic comes from: `google`, `bing`, `gemini`, `copilot`, `chatgpt`, `perplexity`, `claude`. |
| `search_types` | `traditional-search`, `ai-search`, `ai-assistant` or `developer-api`. |
| `products` | Products affected, for example `google-ai-overviews` or `chatgpt`. `platforms` and `search_types` are derived from it. |
| `category` | `ranking-update`, `search-feature`, `retrieval-change`, `model-release`, `availability-expansion`, `ads`, `measurement`, `publisher-controls` or `outage`. |
| `impact` | `high` when the change is likely to move traffic for many sites, otherwise `medium`. |
| `evidence` | `announced` by the vendor; `curated` for confirmed Google updates sourced from the Moz or Search Engine Journal history; `observed` when the vendor did not announce the change. |
| `regions` | `global`, `EU`, or two-letter country codes. |
| `source_url`, `source_publisher` | The page the event links to and who published it. |
| `other_source_urls` | Other official pages with dates or detail. |
| `found_via_name`, `found_via_url` | Credit for the tracker or update history that pointed us to the event, when that is not the source page itself. Empty otherwise. |
| `added_date`, `last_verified_date` | When the event entered the data and when it was last checked. |

`platforms`, `search_types`, `products`, `regions` and `other_source_urls` can hold more than one value. They are arrays in the JSON files (REPEATED STRING columns in BigQuery) and semicolon-separated in the CSV.

### Search types

- **Traditional search:** ranked results in Google and Bing, including Google Discover.
- **AI search:** AI answers inside a search engine or answer engine (SGE, AI Overviews, AI Mode, Bing generative search, Copilot Search, Perplexity).
- **AI assistant:** chat assistants (ChatGPT, the Gemini app, Copilot, Claude).
- **Developer API:** search and grounding features in developer APIs.

### RSS feeds by platform or search type

| Filter | RSS |
|---|---|
| Google | [platform-google.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-google.xml) |
| Bing | [platform-bing.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-bing.xml) |
| Gemini | [platform-gemini.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-gemini.xml) |
| Copilot | [platform-copilot.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-copilot.xml) |
| ChatGPT | [platform-chatgpt.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-chatgpt.xml) |
| Perplexity | [platform-perplexity.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-perplexity.xml) |
| Claude | [platform-claude.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-claude.xml) |
| Traditional search | [type-traditional-search.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-traditional-search.xml) |
| AI search | [type-ai-search.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-ai-search.xml) |
| AI assistant | [type-ai-assistant.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-ai-assistant.xml) |
| Developer API | [type-developer-api.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-developer-api.xml) |

### Coverage

The backfill runs from November 2003 (the Google Florida update) to today. Google ranking updates come from the Moz and Search Engine Journal update histories (confirmed updates only) and the Google Search Status Dashboard, which covers ranking, indexing and serving incidents from February 2022.

## Using the data

### Python or Colab

The example reads a daily sessions export from Google Analytics 4 (GA4), a CSV with `date` and `sessions` columns, and marks high-impact traditional search events on the chart. Rollouts with an end date are shaded; single-day changes are drawn as lines.

```python
import pandas as pd
import matplotlib.pyplot as plt

traffic = pd.read_csv("ga4_daily_sessions.csv", parse_dates=["date"])
events = pd.read_csv("https://jroakes.github.io/search-ai-changepoints/events.csv",
                     parse_dates=["start_date", "end_date"])

# Keep high-impact traditional search events inside the chart's date range.
lo, hi = traffic["date"].min(), traffic["date"].max()
events = events[(events["impact"] == "high")
                & events["search_types"].str.contains("traditional-search")
                & events["start_date"].between(lo, hi)]

fig, ax = plt.subplots(figsize=(14, 5))
ax.plot(traffic["date"], traffic["sessions"], color="#333")
for _, ev in events.iterrows():
    if pd.notna(ev["end_date"]) and ev["end_date"] > ev["start_date"]:
        ax.axvspan(ev["start_date"], ev["end_date"], alpha=0.12, color="tab:blue")
    else:
        ax.axvline(ev["start_date"], linestyle="--", linewidth=1, color="tab:red")
    ax.annotate(ev["title"], (ev["start_date"], ax.get_ylim()[1]), rotation=90,
                fontsize=7, va="top", ha="right")
ax.set_ylabel("Sessions")
plt.tight_layout()
plt.show()
```

Match the filter to the traffic you are charting: `traditional-search` events against Google organic sessions, `chatgpt` events against ChatGPT referral sessions, and so on. A changepoint on the same date as a traffic shift is a lead to investigate, not proof that the change caused it.

### Looker Studio

1. In a Google Sheet, put `=IMPORTDATA("https://jroakes.github.io/search-ai-changepoints/events.csv")` in cell A1. Sheets refreshes it about once an hour.
2. Add the sheet as a data source in Looker Studio and set `start_date` to the Date type.
3. Blend it with your GA4 source, joining `start_date` to `Date`, and add a count of `event_id` as a second series (bars work well) on the traffic chart. Add filter controls on `platforms`, `search_types` and `impact` (use "contains" for the first two, since a row can list several values).

### BigQuery

```bash
curl -sO https://jroakes.github.io/search-ai-changepoints/events.jsonl
bq load --replace --autodetect --source_format=NEWLINE_DELIMITED_JSON your_dataset.changepoints events.jsonl
```

```sql
SELECT start_date, title, impact
FROM your_dataset.changepoints
WHERE 'google' IN UNNEST(platforms) AND impact = 'high'
ORDER BY start_date DESC;
```

## How the feed stays current

A GitHub Actions job runs every day. It checks the vendor channels in [config/sources.yaml](config/sources.yaml), sends anything new to a drafting agent running on GitHub Copilot, validates the result, and has a second agent check each proposed event against the source page and the inclusion criteria before it is published. The full process is in [specs/01-update-process.md](specs/01-update-process.md) and the sources are in [specs/03-data-sources.md](specs/03-data-sources.md).

### How you know it ran

- **Email.** Each run that adds or changes events, has items for a person, or falls on a Monday opens a GitHub issue assigned to the repository owner, and GitHub emails the assignee. Reports with nothing to decide are closed as soon as they are opened, so the issue list only shows open items that need a person. A failed run opens a `job-failed` issue the same way.
- **Report contents.** Each report lists the events added (with date, source link and impact), the events updated and which fields changed, candidates the agents could not settle, and sources that failed to load.
- **Other places.** The same report is on the job's summary page under Actions, the commit message for each update names the counts, every decision is logged in `state/decisions.jsonl`, and new events appear in the RSS feed.

Emails go out under GitHub's default notification settings (Settings, Notifications, with email turned on for participating). Watching the repository is not required.

### Setup for the automated job

1. In Settings, Pages, publish from the `main` branch, `/docs` folder.
2. In Settings, Secrets and variables, Actions, add the secret `SCRAPINGBEE_API_KEY`. The agents use it to search Google and to read pages that refuse direct requests (Perplexity's site does).
3. The agents run on GitHub Copilot through the Copilot CLI and sign in with the workflow's own token, so no model key is needed. Usage counts against the repository owner's Copilot plan.
4. Optional: on a paid Copilot plan, set the variables `CHANGEPOINTS_DRAFT_MODEL` and `CHANGEPOINTS_VERIFY_MODEL` to choose the models (Copilot Free uses its default model). `CHANGEPOINTS_MAX_CANDIDATES` caps each run.

### Running locally

```bash
pip install -r requirements.txt
python scripts/collect.py          # find new candidates (written to work/candidates.json)
npm install -g @github/copilot     # Copilot CLI, signed in with your GitHub account
python scripts/agent.py            # draft and check events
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

- Google updates before 2022 depend on the Moz history and Google's own posts. Updates Google never confirmed are left out, even when many sites saw ranking changes.
- Vendors sometimes change things without saying so. The weekly search for unannounced changes catches some of these, but not all.
- Dates are the vendor's dates. A rollout can reach a given country or site days after the stated start.

## Credits

Each event links to its source. These sources also helped build the data, and the events they pointed us to name them in `found_via_name` and `found_via_url`:

- [Moz Google Algorithm Update History](https://moz.com/google-algorithm-change): the reference list for confirmed Google updates from 2003 to early 2022.
- [Search Engine Journal History of Google Algorithm Updates](https://www.searchenginejournal.com/google-algorithm-history/): checked daily for confirmed Google updates.
- [Google Search Status Dashboard](https://status.search.google.com/): ranking, indexing and serving incidents from 2022.
- [Momentic AI platform updates](https://momenticmarketing.com/ai-updates) and [Evertune AI Model Release Tracker](https://models.evertune.ai/): lead lists used during the backfill and checked daily to notice AI platform changes sooner.
- Vendor blogs, changelogs and release notes from Google, Microsoft, OpenAI, Perplexity and Anthropic, listed in [specs/03-data-sources.md](specs/03-data-sources.md).

Events found through Momentic or Evertune during the initial backfill were not recorded one by one, so those events do not carry a `found_via` credit; the list above credits both trackers for that work. Events found through them by the daily job are credited individually.

## License

Code is under the [MIT License](LICENSE). Event data and feeds are under [CC BY 4.0](LICENSE-DATA). Corrections and suggestions are welcome as issues or pull requests; please link the vendor's own announcement.
