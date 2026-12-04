# Data sources

This specification lists where events come from and which pages events may link to. It covers three kinds of sources: vendor channels the update job checks on every run, third-party trackers used only to notice events, and the pages that may appear as an event's source link. The machine-readable versions are `config/sources.yaml` and `config/allowed_sources.yaml`.

## Vendor channels checked on every run

| Company | Source | Kind | URL |
|---|---|---|---|
| Google | Search Status Dashboard incidents | JSON | https://status.search.google.com/incidents.json |
| Google | Search Central blog | RSS | https://developers.google.com/search/blog/feed.xml |
| Google | The Keyword, Search | RSS | https://blog.google/products/search/rss/ |
| Google | The Keyword, Gemini | RSS | https://blog.google/products/gemini/rss/ |
| Google | The Keyword, AI | RSS | https://blog.google/technology/ai/rss/ |
| Google | Gemini app release notes | Page | https://gemini.google/release-notes/ |
| Google | Gemini API changelog | Page | https://ai.google.dev/gemini-api/docs/changelog |
| Microsoft | Bing Search blog | RSS | https://blogs.bing.com/search/feed |
| Microsoft | Bing Webmaster blog | RSS | https://blogs.bing.com/webmaster/feed |
| OpenAI | OpenAI news | RSS | https://openai.com/news/rss.xml |
| OpenAI | ChatGPT release notes | Page | https://help.openai.com/en/articles/6825453-chatgpt-release-notes |
| OpenAI | Model release notes | Page | https://help.openai.com/en/articles/9624314-model-release-notes |
| OpenAI | Publishers and developers FAQ | Page | https://help.openai.com/en/articles/12627856-publishers-and-developers-faq |
| OpenAI | API changelog | Page | https://platform.openai.com/docs/changelog |
| Perplexity | Blog | Page | https://www.perplexity.ai/hub |
| Perplexity | Changelog | Page | https://www.perplexity.ai/changelog |
| Perplexity | API changelog | Page | https://docs.perplexity.ai/changelog/changelog |
| Perplexity | Research | Page | https://research.perplexity.ai/ |
| Anthropic | News | Page | https://www.anthropic.com/news |
| Anthropic | Claude app release notes | Page | https://support.claude.com/en/articles/12138966-release-notes |
| Anthropic | Claude Platform release notes | Page | https://platform.claude.com/docs/en/release-notes/overview |

Perplexity's site refuses many automated requests. The update job reads those pages through ScrapingBee (see `specs/01-update-process.md`).

## Google update histories

Two human-curated histories are authoritative sources for Google ranking updates. Google has not named or labeled its updates consistently over the years, and these histories record the names, dates and confirmation status that analysts use. The update job reads both on every run.

| History | URL |
|---|---|
| Moz Google Algorithm Update History | https://moz.com/google-algorithm-change |
| Search Engine Journal History of Google Algorithm Updates | https://www.searchenginejournal.com/google-algorithm-history/ |

Only updates the history marks as confirmed by Google are added. Each event links Google's own announcement when there is one (Search Central blog, The Keyword, Status Dashboard, Search Central Community, or the official Google Search Liaison and Search Central accounts on X). When Google confirmed an update without publishing anything that can be linked, the event links the history page and uses `evidence: curated`.

## Lead trackers

These third-party trackers are read only to notice events sooner. They are never an event's source, and every event found through them is checked against the vendor's own page before it is accepted. An event found through a tracker or a Google update history credits it in `found_via` (name and link), and the README and web page list every such source under Credits.

Titles and summaries are written from the vendor's page, not from the tracker. Before an event from a lead is accepted, the agent compares its title and summary with the tracker's text and sends it back for a rewrite when more than 25% of its six-word phrases match or any run of ten or more words matches. Short matches such as model names are expected. The feed's own structure (field names, categories, file formats and page layout) is defined in this repository and does not follow any tracker's format.

| Tracker | Format | URL |
|---|---|---|
| Momentic AI platform updates | JSON Feed | https://momenticmarketing.com/ai-updates.json |
| Evertune AI Model Release Tracker | JSON | https://models.evertune.ai/ai-model-tracker.json |

## Weekly search for unannounced changes

The drafting agent runs the searches listed under `observed_scan` in `config/sources.yaml` once a week. These look for changes vendors did not announce, such as a change in where an assistant gets its search results or how its links are tagged for analytics. Results must meet the evidence rule for observed events in `specs/02-inclusion-criteria.md`.

## Pages an event may link to

| Group | Who may link | Domains |
|---|---|---|
| Vendor sites | Any event | Google (blog.google, google.com and its subdomains, googleblog.com, gemini.google, ai.google.dev, deepmind.google); Microsoft (microsoft.com, bing.com, windows.com); OpenAI (openai.com); Perplexity (perplexity.ai); Anthropic (anthropic.com, claude.com, claude.ai) |
| Primary records | Any event, when the document is the record of the change | ietf.org, rfc-editor.org, justice.gov, courtlistener.com, europa.eu |
| Official Google accounts on X | Any Google event Google announced only there | x.com/searchliaison, x.com/googlesearchc, x.com/googlewmc |
| Curated Google update histories | Confirmed Google updates with no Google page (`evidence: curated`) | moz.com/google-algorithm-change, searchenginejournal.com/google-algorithm-history |
| News and research | Observed events only | theinformation.com, reuters.com, apnews.com, bloomberg.com, wsj.com, nytimes.com, ft.com, washingtonpost.com, arxiv.org, acm.org, nature.com |
| Blocked | Never | Marketing, SEO and analytics companies and their blogs, agencies, newsletters, and social media. The current list is in `config/allowed_sources.yaml`. |

Any domain not listed is rejected by the validator. Add a domain only when it is the vendor's own site or a primary record, and record the reason in the file.

## Sources for checking accuracy

When an agent checks an event's facts, during the daily run or in a full audit, it may read:

| Source | Use |
|---|---|
| The vendor's own pages (the domains in `config/allowed_sources.yaml`) | First choice for every fact |
| Moz Google Algorithm Update History | Trusted. Moz has tracked Google updates for more than a decade |
| Search Engine Journal | Trusted. Editorial publication for the search industry |
| Search Engine Land | Trusted. Editorial publication for the search industry |
| Momentic AI platform updates, Evertune AI Model Release Tracker | Cross-check only. They can point to a possible error, which is then confirmed on the vendor's page |

No other agency, tool vendor, marketing blog, newsletter, forum or social media site is used for checking. When the vendor's page and a trusted source disagree, the vendor's page wins and the disagreement is recorded. This list governs what agents read; what an event may link to is set under "Pages an event may link to" and has not changed.

## Backfill sources

The first version of the feed was built from:

- The Moz Google Algorithm Update History (confirmed entries, 2003 onward) as the reference list for Google ranking updates, with Google's own announcement linked wherever Google published one.
- The Google Search Status Dashboard ranking, indexing and serving history, which begins in February 2022.
- Vendor blogs, release notes and help center pages for Bing, Copilot, ChatGPT, OpenAI, Perplexity, Claude, Gemini, SGE, AI Overviews and AI Mode from 2019 onward.
- The Momentic and Evertune trackers, used only as lead lists. Each event was checked against and linked to the vendor's page.

Unconfirmed Google updates (volatility that Google never acknowledged) are not included.
