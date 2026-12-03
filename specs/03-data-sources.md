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

Perplexity's site refuses many automated requests. The update job falls back to ScrapingBee or Firecrawl for those pages when the matching API key is set (see `specs/01-update-process.md`).

## Lead trackers

These third-party trackers are read only to notice events sooner. Their pages are never linked, their text is never copied, and every event found through them is checked against the vendor's own page before it is accepted.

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
| News and research | Observed events only | theinformation.com, reuters.com, apnews.com, bloomberg.com, wsj.com, nytimes.com, ft.com, washingtonpost.com, arxiv.org, acm.org, nature.com |
| Blocked | Never | Marketing, SEO and analytics companies and their blogs, agencies, newsletters, and social media. The current list is in `config/allowed_sources.yaml`. |

Any domain not listed is rejected by the validator. Add a domain only when it is the vendor's own site or a primary record, and record the reason in the file.

## Backfill sources

The first version of the feed was built from:

- The Google Search Status Dashboard ranking, indexing and serving history, which begins in February 2022.
- Google Search Central and Google blog posts for ranking changes before 2022 that Google announced on its own sites (Panda, Penguin, the mobile-friendly update, mobile-first indexing, BERT, the 2021 product reviews, page experience and link spam updates).
- Vendor blogs, release notes and help center pages for Bing, Copilot, ChatGPT, OpenAI, Perplexity, Claude, Gemini, SGE, AI Overviews and AI Mode from 2019 onward.
- The Momentic and Evertune trackers, used only as lead lists. Each event was checked against and linked to the vendor's page.

Google core updates from 2018 to 2021 are not in the feed because Google announced them on social media rather than on its own sites, and the Status Dashboard history does not cover them.
