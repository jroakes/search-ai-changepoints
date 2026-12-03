# Search and AI changepoints

When organic or referral traffic shifts, the first question is usually whether something changed at Google, Bing or an AI assistant that week. Answering it means checking a dozen vendor blogs, changelogs and status pages, and the dates are easy to get wrong. This repository keeps one curated, dated list of those changes so they can be laid over traffic charts in Google Analytics 4 (GA4), Looker Studio, notebooks or any other analytics tool.

The feed covers Google Search (including Discover, SGE, AI Overviews, AI Mode and the Gemini models behind them), Bing and Copilot, ChatGPT, Perplexity and Claude. It records ranking updates, changes to search and retrieval, model releases that change what most users get, ads launches, and changes to how AI referrals are tracked. Minor features and small tests are left out on purpose; the rules are in [specs/02-inclusion-criteria.md](specs/02-inclusion-criteria.md).

Every event links to the vendor's own announcement (blog post, changelog, release notes, help center page, status dashboard, or for some older Google updates the official Google Search accounts on X). We do not link to competitors, marketing agencies or general marketing blogs. Two exceptions are labeled in the data: Google updates that Google confirmed but never published a page about link to the Moz or Search Engine Journal update history (`"evidence": "curated"`), and changes a vendor never announced link to primary reporting or the vendor's documentation of what changed (`"evidence": "observed"`).

## Feeds

| Format | URL | Use |
|---|---|---|
| JSON Feed 1.1 | https://jroakes.github.io/search-ai-changepoints/feed.json | Feed readers, scripts; full event fields in `_changepoints` |
| RSS 2.0 | https://jroakes.github.io/search-ai-changepoints/feed.xml | Feed readers, Slack and email alerts |
| CSV | https://jroakes.github.io/search-ai-changepoints/events.csv | Spreadsheets and Looker Studio |
| JSON array | https://jroakes.github.io/search-ai-changepoints/events.json | Notebooks and dashboards |
| Web page | https://jroakes.github.io/search-ai-changepoints/ | Browsing with platform, search type and impact filters |

### Feeds filtered by platform or search type

Each platform and search type has its own JSON Feed and RSS feed, so a dashboard or feed reader can subscribe to only the changes that matter for the traffic it shows.

| Filter | JSON Feed | RSS |
|---|---|---|
| Google | [platform-google.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-google.json) | [platform-google.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-google.xml) |
| Bing | [platform-bing.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-bing.json) | [platform-bing.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-bing.xml) |
| Gemini | [platform-gemini.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-gemini.json) | [platform-gemini.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-gemini.xml) |
| Copilot | [platform-copilot.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-copilot.json) | [platform-copilot.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-copilot.xml) |
| ChatGPT | [platform-chatgpt.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-chatgpt.json) | [platform-chatgpt.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-chatgpt.xml) |
| Perplexity | [platform-perplexity.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-perplexity.json) | [platform-perplexity.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-perplexity.xml) |
| Claude | [platform-claude.json](https://jroakes.github.io/search-ai-changepoints/feeds/platform-claude.json) | [platform-claude.xml](https://jroakes.github.io/search-ai-changepoints/feeds/platform-claude.xml) |
| Traditional search | [type-traditional-search.json](https://jroakes.github.io/search-ai-changepoints/feeds/type-traditional-search.json) | [type-traditional-search.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-traditional-search.xml) |
| AI search | [type-ai-search.json](https://jroakes.github.io/search-ai-changepoints/feeds/type-ai-search.json) | [type-ai-search.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-ai-search.xml) |
| AI assistant | [type-ai-assistant.json](https://jroakes.github.io/search-ai-changepoints/feeds/type-ai-assistant.json) | [type-ai-assistant.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-ai-assistant.xml) |
| Developer API | [type-developer-api.json](https://jroakes.github.io/search-ai-changepoints/feeds/type-developer-api.json) | [type-developer-api.xml](https://jroakes.github.io/search-ai-changepoints/feeds/type-developer-api.xml) |

The search types are:

- **Traditional search:** ranked results in Google and Bing, including Google Discover.
- **AI search:** AI answers inside a search engine or answer engine (SGE, AI Overviews, AI Mode, Bing generative search, Copilot Search, Perplexity).
- **AI assistant:** chat assistants (ChatGPT, the Gemini app, Copilot, Claude).
- **Developer API:** search and grounding features in developer APIs.

### Coverage

The backfill runs from November 2003 (the Google Florida update) to today. Google ranking updates come from the Moz update history (confirmed updates only) and the Google Search Status Dashboard, which covers ranking, indexing and serving incidents from February 2022.

## Event fields

Each event is one file in [data/events/](data/events/), checked against [schema/event.schema.json](schema/event.schema.json).

| Field | Meaning |
|---|---|
| `start`, `end` | First and last day of the change. `end` is set for rollouts and outages and null for permanent changes. |
| `announced` | The day the vendor first described the change. |
| `date_precision` | `day`, `week` or `month`. |
| `platforms` | Where the traffic comes from: `google`, `bing`, `gemini`, `copilot`, `chatgpt`, `perplexity`, `claude`. |
| `search_types` | `traditional-search`, `ai-search`, `ai-assistant` or `developer-api`. |
| `company`, `products` | Who made the change and which products it affects (for example `google-ai-overviews`, `chatgpt`). `platforms` and `search_types` are derived from `products`. |
| `category` | `ranking-update`, `search-feature`, `retrieval-change`, `model-release`, `availability-expansion`, `ads`, `measurement`, `publisher-controls` or `outage`. |
| `impact` | `high` when the change is likely to move traffic for many sites, otherwise `medium`. |
| `regions` | `global`, `EU`, or two-letter country codes. |
| `evidence` | `announced` by the vendor; `curated` for confirmed Google updates sourced from the Moz or Search Engine Journal history; `observed` when the vendor did not announce the change. |
| `source`, `additional_sources` | The vendor's announcement and any other official pages. |

## Overlaying changepoints on a traffic chart

The example below reads a daily sessions export from GA4 (a CSV with `date` and `sessions` columns), loads the feed, and marks high-impact events on the chart. Rollouts with an end date are shaded; single-day changes are drawn as lines.

```python
import pandas as pd
import matplotlib.pyplot as plt

traffic = pd.read_csv("ga4_daily_sessions.csv", parse_dates=["date"])
events = pd.read_csv("https://jroakes.github.io/search-ai-changepoints/events.csv",
                     parse_dates=["start", "end"])

# Keep high-impact traditional search events inside the chart's date range.
lo, hi = traffic["date"].min(), traffic["date"].max()
events = events[(events["impact"] == "high")
                & events["search_types"].str.contains("traditional-search")
                & events["start"].between(lo, hi)]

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

Filter on `platforms` or `search_types` to match the traffic you are charting: `traditional-search` events against Google organic sessions, `chatgpt` events against ChatGPT referral sessions, and so on. Both columns hold semicolon-separated values in the CSV. A changepoint on the same date as a traffic shift is a lead to investigate, not proof that the change caused it.

## How the feed stays current

A GitHub Actions job runs every day. It checks the vendor channels in [config/sources.yaml](config/sources.yaml), sends anything new to a drafting agent running on GitHub Copilot, validates the result, and has a second agent check each proposed event against the source page and the inclusion criteria before it is published. Items the agents cannot settle are opened as a GitHub issue for a person. The full process is in [specs/01-update-process.md](specs/01-update-process.md) and the sources are in [specs/03-data-sources.md](specs/03-data-sources.md).

### Setup for the automated job

1. In Settings, Pages, publish from the `main` branch, `/docs` folder.
2. In Settings, Secrets and variables, Actions, add the secret `SCRAPINGBEE_API_KEY`. The agents use it to search Google and to read pages that refuse direct requests (Perplexity's site does).
3. The agents run on GitHub Copilot through the Copilot CLI and sign in with the workflow's own token, so no model key is needed. Usage counts against the repository owner's Copilot plan.
4. Optional: set the variables `CHANGEPOINTS_DRAFT_MODEL` and `CHANGEPOINTS_VERIFY_MODEL` to choose the Copilot models, and `CHANGEPOINTS_MAX_CANDIDATES` to cap each run.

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

## License

Code is under the [MIT License](LICENSE). Event data and feeds are under [CC BY 4.0](LICENSE-DATA). Corrections and suggestions are welcome as issues or pull requests; please link the vendor's own announcement.
