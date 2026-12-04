# Update process

This specification describes how the feed stays current without a person in the loop for routine changes. A scheduled GitHub Actions job checks the sources, a drafting agent turns new announcements into events, a separate checking agent confirms each event against the source and the inclusion criteria, and a validator enforces the hard rules before anything is published. Events the agents cannot settle are sent to a person as a GitHub issue.

## Schedule

The `Update feed` workflow (`.github/workflows/update.yml`) runs once a day and can also be started by hand from the Actions tab. The weekly scan for unannounced changes runs on the first scheduled run of each week, or by hand with the `observed_scan` input.

## Steps in each run

1. **Collect.** `scripts/collect.py` checks every source in `config/sources.yaml`.
   - Feeds: each entry not seen before becomes a candidate.
   - Changelog and release-notes pages: the job keeps the page text from the last run; lines that are new become one candidate.
   - Google Search Status Dashboard: new incidents become candidates. When Google closes an incident that is already in the feed, the job sets the event's `end` date directly.
   - Google update histories (Moz and Search Engine Journal): new text becomes a candidate marked `role: curated`, so confirmed Google updates are caught even when Google posts nothing on its own site.
   - Lead trackers: new entries become candidates marked `role: lead`. They point the agent to an event but are never linked.
   - Candidates already decided in an earlier run (`state/decisions.jsonl`) are skipped.
2. **Draft.** `scripts/agent.py` sends each candidate to the drafting agent with the inclusion criteria, the allowed source list and an index of existing events. The agent reads the vendor's page, searches the web when it needs to, and returns one of:
   - `include`, with one or more events written to the schema;
   - `update`, with changes to an existing event (for example an end date or a corrected start date);
   - `skip`, with the reason (does not qualify, duplicate, no official source yet);
   - `needs_review`, when the evidence is unclear.
   For a lead, the agent must find the vendor's own page. If it cannot, it skips the lead.
3. **Validate.** Each drafted event goes through `scripts/validate.py` checks (schema, dates, allowed domains, writing rules, duplicates). If a check fails, the problems go back to the drafting agent once for correction. An event that still fails is dropped and logged.
4. **Verify.** A second agent, with no access to the drafting conversation, receives the event, the criteria and the nearby existing events. It opens the source page itself and checks that:
   - the page is the vendor's own announcement (or an allowed source for an observed event);
   - the page states the change and the dates match;
   - the summary is accurate, in plain words, and not copied;
   - the event meets the inclusion criteria;
   - the event does not duplicate an existing one.
   It returns `pass`, `fail` or `unsure`. Only `pass` events are written.
5. **Record.** Every candidate's outcome is appended to `state/decisions.jsonl` with the date, the decision, the reason and any event ids, so the same item is not reviewed twice and every decision can be traced.
6. **Build.** `scripts/build_feeds.py` rebuilds the data files (`docs/events.csv`, `docs/events.jsonl`, `docs/events.json`), the RSS feeds (`docs/feed.xml` and `docs/feeds/`) and `docs/index.html`.
7. **Publish.** The workflow commits the new events, state and feed files to `main`. GitHub Pages serves the `docs/` folder, so the feeds update as soon as the commit lands.
8. **Report.** `scripts/report.py` lists the events added, updated or removed in the run (with the fields that changed), the candidates that need a person, and the sources that failed to load. The report is written to the job summary, the commit message carries its title, and it is posted as a GitHub issue assigned to the repository owner when the run changed events, has items for a person, or falls on a Monday (a weekly check-in, so a quiet week still produces one message). Issues with nothing for a person are labeled `feed-update` and closed right away; issues with review items are also labeled `needs-review` and stay open until a person decides, edits or adds the event by hand, and closes them.
9. **Failure.** If any step fails, the job opens an issue labeled `job-failed`, assigned to the repository owner, with a link to the job log.

## Unannounced changes

Once a week the drafting agent runs the searches listed under `observed_scan` in `config/sources.yaml` and proposes events with `evidence: observed`. These follow the same validation and verification steps. The checking agent applies the stricter evidence rule for observed events in `specs/02-inclusion-criteria.md`: at least two independent reports or datasets, and a link only to an allowed page.

## Agents, secrets and settings

The drafting and checking agents run on GitHub Copilot through the Copilot command-line tool (Copilot CLI). The workflow grants the `copilot-requests: write` permission, so the CLI signs in with the workflow's own token and no model key is stored in the repository. Usage counts against the repository owner's Copilot plan. The agents search Google and read pages through `scripts/tools.py`, which uses ScrapingBee.

Add these in the repository under Settings, Secrets and variables, Actions:

| Name | Type | Required | Use |
|---|---|---|---|
| `SCRAPINGBEE_API_KEY` | Secret | Yes | Google searches for the agents, and pages that refuse direct requests |
| `CHANGEPOINTS_DRAFT_MODEL` | Variable | No | Copilot model for the drafting agent, for example `claude-sonnet-5.5`; defaults to the plan's default model |
| `CHANGEPOINTS_VERIFY_MODEL` | Variable | No | Copilot model for the checking agent, for example `gpt-6.1-sol`; defaults to the plan's default model |
| `CHANGEPOINTS_MAX_CANDIDATES` | Variable | No | Most candidates reviewed in one run; defaults to 40 |
| `CHANGEPOINTS_AGENT_BACKEND` | Variable | No | `copilot` (default) or `anthropic` to use the Claude API instead |
| `ANTHROPIC_API_KEY` | Secret | Only for `anthropic` | Claude API key when the backend is `anthropic` |

Copilot Free includes only Copilot's default models and a monthly allowance; premium models such as Claude Sonnet and GPT Sol need a paid Copilot plan. On a paid plan, set the two model variables and use a different model for the checking agent than for the drafting agent, so the check does not share the drafting model's blind spots. If Copilot refuses a model, the run continues with the plan's default model and the job log shows Copilot's reason. If the monthly allowance runs out, agent calls fail, and the affected candidates are listed in the run's issue for a person.

When the agents cannot run, the job still collects candidates, updates Status Dashboard end dates and rebuilds the feed, and it lists the unreviewed candidates in the review issue.

## Limits on cost and noise

- Each run reviews at most `CHANGEPOINTS_MAX_CANDIDATES` candidates, official sources first. The rest wait for the next run.
- Each agent call limits web searches and page fetches per candidate.
- Candidates from the same source in one run are reviewed together when they come from one page change.

## Manual changes

- To add or correct an event by hand, edit or add a file in `data/events/`, run `python scripts/validate.py`, then `python scripts/build_feeds.py`, and commit. The `Validate` workflow runs the same checks on every push and pull request.
- To add a source, add an entry to `config/sources.yaml` and run `python scripts/collect.py --bootstrap --only <id>` so existing content is recorded without becoming candidates.
- To allow a new domain, add it to `config/allowed_sources.yaml` in the right group, with a comment saying why.
- To remove an event, delete its file and rebuild the feeds. Feed readers keep items they have already received.

## Link checks

The `Validate` workflow runs `python scripts/validate.py --check-links` once a month and opens an issue if a source link no longer loads. Replace a broken link with the vendor's current page for the same announcement.
