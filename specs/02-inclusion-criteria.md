# Inclusion criteria

This specification decides which changes become events in the feed. The feed exists to mark dates on traffic charts, so an event belongs here only when it could plausibly change how many people reach websites from search or AI assistants, or how that traffic is recorded. The review agents read this file on every run, and a person reviewing an event should be able to reach the same decision from it.

## Platforms in scope

An event must be a change made by one of these companies to one of these products:

| Company | Products |
|---|---|
| Google | Google Search (ranking, indexing, serving), Discover, Search Generative Experience (SGE), AI Overviews, AI Mode, Gemini app, Gemini models used in those products |
| Microsoft | Bing, Copilot (formerly Bing Chat) |
| OpenAI | ChatGPT, OpenAI API (search and retrieval features only) |
| Perplexity | Perplexity app, Comet browser, Perplexity API (search and retrieval features only) |
| Anthropic | Claude apps, Claude API (search and retrieval features only) |

Changes to other companies' products are out of scope, even when they use one of these models.

## What qualifies

An event qualifies when it meets all four tests below.

### 1. It belongs to a category

| Category | Include | Examples |
|---|---|---|
| `ranking-update` | Named ranking, spam, helpful content, reviews, Discover and core updates; changes Google or Bing describe as affecting a measurable share of queries | March 2024 core update; BERT in Search |
| `search-feature` | A new or substantially changed search surface, answer format or link presentation that most users of the product see | AI Overviews launch in the US; more inline links in AI Mode |
| `retrieval-change` | A change in where an assistant or answer engine gets web results, how it searches, or how developers ground answers in web results through an API | Bing powers ChatGPT browsing; web search in Claude; Perplexity Search API |
| `model-release` | A new model that becomes the default for a product's users, or a vendor's new most capable model once it reaches the consumer app on a mid-priced paid plan or lower (for example ChatGPT Plus, Claude Pro, Google AI Pro) | GPT-5 as the ChatGPT default; Gemini 3 Pro; Claude Opus 4.5 |
| `availability-expansion` | A search or answer product reaching a major new market, the free tier, or users without an account | AI Overviews in more than 100 countries; ChatGPT search without sign-in |
| `ads` | Ads first appearing in an AI answer product, or expanding to a major new market | Ads test in ChatGPT; ads in AI Mode in ten more countries |
| `measurement` | A change to referrers, tracking tags, domains or link handling that changes how analytics tools record visits | ChatGPT links losing `utm_source`; Bing Chat moving to copilot.microsoft.com |
| `publisher-controls` | A control site owners can use to include or exclude content from search or AI features, once it takes effect | Search Console opt-out for AI features |
| `outage` | A ranking, indexing or serving problem the vendor reports that lasts at least 24 hours, or a model withdrawn from users | Google News indexing issue (June 2023) |

### 2. It reaches a large number of people

At least one of these is true:

- It is the default experience for all users of the product, or for the free tier.
- It reaches every user on a paid plan that a large share of the product's users hold (for example ChatGPT Plus), and it is a flagship model family or a search change.
- It launches or expands in the US, the UK, the EU, India, Japan, Brazil, or worldwide.
- It changes what developer apps retrieve from the web at scale (a new search or grounding API, or the retirement of one).

### 3. It has a date

The start date can be placed to the day, or at worst the week. Record `date_precision` as `day`, `week` or `month`; use `month` only for backfilled events where no closer date exists.

### 4. It has evidence

- `announced`: the vendor published the change on its own site (blog, changelog, release notes, help center, documentation or status dashboard). Link that page.
- `curated`: for Google ranking updates only. Google confirmed the update (in a statement, a social post or to the press) but published nothing on its own site that can be linked. Use the Moz or Search Engine Journal Google update history as the source; both are authoritative for Google update names and dates, which Google has not labeled consistently. When Google did publish a page, link that page and use `announced`.
- `observed`: the vendor did not announce the change, and it is visible across many sites or users. At least two independent reports or datasets must show it. Link the most authoritative page available: primary reporting from a news organization or research publisher on the observed list in `config/allowed_sources.yaml`, or the vendor's own documentation of the mechanism that changed. Never link the reports used to confirm it if they come from marketing, SEO or analytics companies. The summary states that the vendor did not announce the change.

## What does not qualify

- Features limited to the most expensive plan tier (for example Google AI Ultra, Claude Max or ChatGPT Pro), except the first release of a new model family such as Gemini 4.
- Smaller model variants (mini, nano, Haiku, Flash-Lite and similar) unless they become a default.
- Image, video, music, voice and real-time audio models; coding-only, cybersecurity-only and other specialty models.
- Agent and assistant features that do not change search results or links: memory, personalization, connectors, computer use, scheduled tasks, health and finance features, browser extensions, desktop apps.
- Third-party models added to a model picker (for example a new OpenAI model in Perplexity or Copilot) unless it becomes the default.
- Price and plan changes, other than ads.
- Search Labs or beta experiments, except the first public test of a new search surface (for example SGE in 2023 and AI Mode in 2025).
- Small language or country additions outside the major markets listed above.
- Reporting features in Search Console, Bing Webmaster Tools or vendor dashboards. These show traffic; they do not change it.
- Policy statements, lawsuits and business deals that do not change the product on a known date.
- Outages shorter than 24 hours.
- Rumors, single reports, and tests seen by only a few users.

When a change is borderline, ask whether a traffic analyst seeing a shift on this date would want to know about it. If the answer is only "possibly, for a few sites," leave it out.

## Platforms and search types

Each event lists `products`. The validator derives two filter fields from them, so analysts can choose which events to overlay on a chart:

| Product | Platform | Search type |
|---|---|---|
| `google-search`, `google-discover` | `google` | `traditional-search` |
| `google-sge`, `google-ai-overviews`, `google-ai-mode` | `google` | `ai-search` |
| `gemini-app` | `gemini` | `ai-assistant` |
| `gemini-api` | `gemini` | `developer-api` |
| `bing` | `bing` | `traditional-search` |
| `bing-ai-search` | `bing` | `ai-search` |
| `bing-api` | `bing` | `developer-api` |
| `copilot` | `copilot` | `ai-assistant` |
| `chatgpt` | `chatgpt` | `ai-assistant` |
| `openai-api` | `chatgpt` | `developer-api` |
| `perplexity` | `perplexity` | `ai-search` |
| `perplexity-api` | `perplexity` | `developer-api` |
| `claude` | `claude` | `ai-assistant` |
| `claude-api` | `claude` | `developer-api` |

List every product the change reaches. List an API product only for changes to developer search or grounding features, or for releases that reach the API and no consumer product, so the `developer-api` filter is not crowded with model launches.

## One event per change

- Record one event per change. Several announcements about the same change (a preannouncement, the start and the completion of a rollout) update one event.
- A later expansion becomes a separate event only when it passes the tests on its own (for example, a launch in the US and a later expansion to 100 countries).
- When a vendor ships several qualifying changes in one post, record each change as its own event with the same source.
- When a rollout ends, set `end` on the existing event and update `last_verified`.

## Dates

- `start`: the first day the change reached users. For a model release, the day it became available in the consumer product named in `products`. For a ranking update, the first day of the rollout.
- `end`: the last day of a rollout or outage, when the vendor states it. Leave it null for permanent changes with no rollout window, or when the vendor has not said.
- `announced`: the day the vendor first described the change. It can be earlier than `start`, never more than a month later.

## Impact

- `high`: likely to move traffic for many sites. Use it for core and helpful content updates, launches and expansions of AI answers in search, changes to the default model in ChatGPT, AI Mode or AI Overviews, and measurement changes that misattribute a large traffic source.
- `medium`: notable but with narrower reach. Everything else that qualifies.

## Writing the event

- Title: a plain statement of the change, under 100 characters. Name the product. No clever phrasing.
- Summary: one to three sentences in your own words saying what changed, for whom, and where. Attribute figures and claims to the vendor ("Google said..."). Do not predict effects on traffic.
- Do not copy more than a few words in a row from the source.
- Never reuse wording from a third-party tracker that pointed to the event, including its titles. The check is described in the data sources spec.
- No em dashes, emojis, first person, hype words, or the word "honest".
- Define an acronym the first time it appears unless it is a product name.

## Linking

- Link only to the vendor's own site for announced events, to the Moz or Search Engine Journal Google update history for curated Google events, or to a page allowed for observed events. Official Google Search accounts on X count as Google's own channel for updates Google announced only there.
- Never link to competitors, marketing agencies, SEO or analytics tool vendors, newsletters, other social media posts, or general marketing blogs, including when they reported the change first.
- Credit is separate from sourcing. When a tracker or update history pointed us to an event, the event names it in `found_via`. That credit link is allowed for any tracker, because it is not presented as the source.
- The main source is the page that announces this specific change. Add other official pages (a model page, a developer post) to `additional_sources` when they add dates or detail.
