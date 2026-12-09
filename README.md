# jobnow

[![CI](https://github.com/patrykcodeofficial/job-now/actions/workflows/ci.yml/badge.svg)](https://github.com/patrykcodeofficial/job-now/actions/workflows/ci.yml)

An MCP server (stdio), interactive **MCP App** ([SEP-1865](https://github.com/modelcontextprotocol/ext-apps)), and REST API for searching 16k+ IT jobs in Poland.

The server keeps a local copy of the offers from [czyjesteldorado.pl](https://czyjesteldorado.pl) in SQLite and refreshes it in the background. Searches read only from that database, so they send no requests to the network.

It also helps with applying. It ranks offers by how well they match your profile, and turns a CV that an AI client tailored to one offer into a one-page PDF, checking in code that nothing was added to the profile. It remembers where you have already applied, so `match_jobs` stops suggesting those offers.

The CV text is written by the AI client you connect over MCP (for example Claude Desktop, Claude Code, or Google Antigravity). The server itself calls no LLM API. For interactive browser-based CV editing, high-reasoning LLM tailoring (Groq / NVIDIA / Gemini), and server-side PDF export, see the companion web app **[cvforge](https://cv.agreeablesky-03c23a1f.polandcentral.azurecontainerapps.io)**.

![JobNow MCP App demo in Claude Desktop](docs/mcp-claude.gif)

## Interactive MCP App UI

`search_jobs` and `match_jobs` ship a self-contained **MCP App** (`ui://jobnow/offers-list.html`, MIME `text/html;profile=mcp-app`) rendered directly inline inside MCP Apps-capable clients such as **Claude Desktop** and **Google Antigravity**:

- Compact summary bar (`Showing X of Y offers`, indexed DB count, quick `All` / `Remote` filter chips, and `Show more` expansion within the returned page, 5 cards at a time).
- Offer cards with salary ranges, work mode, seniority, source tag, and (for `match_jobs`) match `%` badge with matched and missing skill pills.
- Click any offer to lazily fetch its full formatted description via `get_job`, open the source listing (`Open ↗`), request a tailored 1-page ATS CV (`Tailor CV`), or record an application via `mark_applied`.
- Automatically adapts to the host's light/dark theme variables with zero external network or CDN requests.

## Tools

| tool | what it does |
|---|---|
| `search_jobs` | search offers with filters, newest first |
| `get_job` | one offer with its full description |
| `match_jobs` | offers ranked by how many of their technologies are in your profile |
| `get_profile` | your candidate profile, the only source of facts for a CV |
| `render_cv` | checks a tailored CV against the profile and saves it as PDF + HTML |
| `mark_applied` | records that you sent an application for an offer |
| `list_applications` | offers you have applied to, newest first |

### `search_jobs`

| parameter | type | description |
|---|---|---|
| `keyword` | string 1–100, optional | whole words in the title, company, technologies, roles and categories, e.g. `TypeScript`, `React Native`, `node.js`; every word must match; `java` does not match `javascript`; omit to list the newest offers |
| `seniority` | `intern \| junior \| mid \| senior \| lead \| c_level`, optional | level |
| `remote` | boolean, optional | `true` = remote work possible, `false` = hybrid/office only |
| `city` | string, optional | city in Polish, e.g. `Wrocław`; case and Polish letters do not matter (`wroclaw` works) |
| `contractType` | `b2b \| employment_contract \| mandate_contract \| internship \| agency_contract`, optional | contract type |
| `minSalary` | positive integer, optional | minimum monthly salary in PLN: the **lower** end of the range must reach it (for `contractType`, if given); hourly rates count ×160, daily ×20, yearly ÷12; offers without a PLN salary are excluded |
| `limit` | 1–50, default 20 | page size |
| `offset` | ≥ 0, default 0 | pagination |

Filters combine with AND. Each offer has `id`, `title`, `company`, `seniority`, `salaries` (one entry per contract type, empty = not disclosed), `keywords`, `workModes`, `contractTypes`, `cities`, `postedAt`, `url` and `source` (the original job board). The result also has `shown`, `offset`, `total` and `database`:

- `offers`: offers in the local copy;
- `sitemapOffers`: offers listed by the source at the last sync;
- `lastSitemapAt`: when the offer list was last read, so offers published later are not in the database yet;
- `lastSyncAt`: when the database last caught up with the whole source; `null` = the first sync is still running.

### `get_job`

`id` from `search_jobs`. Returns the fields from `search_jobs` plus `workloadTypes`, `categories` and `description` (markdown: requirements, responsibilities, benefits). An unknown or expired offer gives an error the model can read.

### `match_jobs`

The same filters as `search_jobs`. Each result has `match`:

- `score`: the share of the offer's technologies (`keywords`) that are in your profile's `skills`, 0 to 1; offers without technologies score 0;
- `matched` and `missing`: technologies you have and do not have.

Order: score, then number of matched technologies, then newest. Names are compared ignoring case and Polish letters. A `.js` or `js` suffix is ignored (`React.js`, `ReactJS` and `React` are one skill), and `JS`, `TS` and `Postgres` count as `JavaScript`, `TypeScript` and `PostgreSQL`. Other variants are different names: `React Native` does not match `React`.

Offers you have applied to are skipped; `includeApplied: true` brings them back.

### `get_profile`

Returns the profile (contact, summary, skills, experience, projects, education, languages). It is read on every call, so edits work without a restart. A missing or invalid profile gives an error that says what to fix.

### `render_cv`

Input: a CV tailored to one offer, written by the AI client.

| field | description |
|---|---|
| `offerId` | offer `id` |
| `language` | `pl` or `en`: the offer's language |
| `headline` | job title under the name |
| `summary` | 2–3 sentences for this offer, at most 80 words |
| `skills` | `[{ name, skills }]`: profile skills in named groups (e.g. Languages, Frameworks, Tools), the most relevant first |
| `experience` | `[{ id, highlights, location? }]`: every position from the profile with chosen, reworded points |
| `projects` | `[{ id, highlights, description? }]`: chosen projects from the profile, in print order |
| `education`, `languages` | optional: every entry of the profile, translated |
| `consent` | optional data-processing consent printed at the bottom: the offer's own clause, or a short one for an employer in Poland |

`location`, `description`, `education` and `languages` are given only when the CV language differs from the profile's: the same text, translated. The server checks that only entries the profile has are translated, not how well.

Output: `pdfPath`, `htmlPath`, `fitsOnePage`, `pageFill` (content height / one A4 page) and, when the CV is too long, a `hint` on how much to cut.

### `mark_applied` and `list_applications`

`mark_applied(offerId)` records the offer's title, company and URL with today's date, because the sync removes expired offers from the database. Marking the same offer again returns the saved entry with `alreadyMarked: true`. The AI client should call it only after you confirm the application was sent: rendering a PDF is not sending it.

`list_applications()` returns every marked offer, newest first, with `total`.

Applications live in their own file, `.data/applications.json`, not in the offer database: the database is a copy that can be deleted and rebuilt. Every write rereads the file and replaces it in one step (temporary file + rename), so several server processes can share it. An invalid file gives an error and is never overwritten.

## CV generator

```
match_jobs → choose offers → get_job + get_profile → tailored text → render_cv → PDF → you send it → mark_applied
```

### Profile

```bash
cp profile.example.json .data/profile.json
```

Write down everything you actually do and have done: skills, every position with points (achievements, ideally with numbers), projects, education and languages. Tailored CVs refer to positions and projects by `id`. `.data/` is ignored by git, so the profile stays on your machine.

### What the AI may change

- **May:** rewrite the headline and summary for the offer, put the skills the offer asks for first, choose and reword points, choose and order projects, write everything in the offer's language.
- **May not:** `render_cv` rejects skills that are not in the profile, unknown position and project `id`s, a missing position, more points than the profile entry has, a summary over 80 words, common buzzwords (passionate, results-driven, skutecznie...) and any number that is not in the profile. It lists every problem at once, so the client can fix them in one go.
- **Copied from the profile unchanged:** name, contact, positions, companies, dates, project names, links, and educational institutions. When translating into another language, the client may supply translated `location`, project `description`, `education` degree/field, and `languages` entries (validated for exact count and presence against the profile).

Reworded points cannot be checked word for word. The rule "no new facts, numbers or technologies" is in the tool description and in the workflow.

### Output

`render_cv` writes `.data/cv/<YYYY-MM-DD>-<company>-<offerId>.pdf` and the same CV as `.html`. Layout: one clean A4 column with the name, headline and one contact line, then Summary, Skills (in groups), Experience, Projects, Education and Languages (labels in Polish or English). Positions and education are printed newest first, all dates as MM.YYYY. The PDF holds real text only: no photo, tables, icons or colours. A consent clause is printed at the bottom only when the CV gives one. `fitsOnePage` says whether it fits on one page; if not, the client shortens it and renders again.

The PDF is printed by an installed **Chrome or Edge** through Playwright (found in the usual install paths or set with `BROWSER_PATH`). No browser is downloaded. Without a browser the HTML is still saved and the error says where.

## Connecting an MCP client

### Claude Desktop

Add the server to `claude_desktop_config.json` (on Windows `%APPDATA%\Claude\claude_desktop_config.json`, on macOS `~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "jobnow": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/job-now", "jobnow-mcp"]
    }
  }
}
```

### Google Antigravity

Add the server to `~/.gemini/config/mcp_config.json` (or `.agents/mcp_config.json` in a workspace):

```json
{
  "mcpServers": {
    "jobnow-python": {
      "command": "C:/path/to/job-now/.venv/Scripts/jobnow-mcp.exe"
    }
  }
}
```

*(On macOS/Linux use `/path/to/job-now/.venv/bin/jobnow-mcp`, or `"command": "uv"` with `"args": ["run", "--directory", "/path/to/job-now", "jobnow-mcp"]`.)*

Use the absolute path on your machine (that is why this file is not in the repository). `env` takes any variable from [Configuration](#configuration). Several clients can start the server at once; only one syncs.

Then run the workflow [`.agents/workflows/cv.md`](.agents/workflows/cv.md) as `/cv` in the agent panel, e.g. *"/cv for the 3 best junior React offers in Wrocław"*.

### Claude Code

```bash
claude mcp add jobnow-python -- uv run --directory /path/to/job-now jobnow-mcp
```

## REST API

The same functions over HTTP, for a future website:

```bash
uv run jobnow-api
```

| method | path | tool |
|---|---|---|
| GET | `/jobs` | `search_jobs` (query parameters) |
| GET | `/jobs/{offer_id}` | `get_job` |
| GET | `/match` | `match_jobs` |
| GET | `/profile` | `get_profile` |
| POST | `/cv` | `render_cv` |
| GET | `/applications` | `list_applications` |
| POST | `/applications` | `mark_applied` (JSON body `{"offerId": <int>}`) |

Interactive docs: `http://127.0.0.1:8000/docs`. It listens on localhost only by default. Do not expose it publicly: the profile is personal data, and serving the offers to others would republish the source's data.

## Data and sync

Source: czyjesteldorado.pl, an aggregator of justjoin.it, pracuj.pl, theprotocol.it, nofluffjobs.com, SOLID.Jobs, rocketjobs.pl and others. We take the offers in its sitemap (the last 30 days, about 15 000).

The sync loop starts with the server. Each pass:

1. Downloads the sitemap (`/sitemap.xml` → `/sitemap/jobs/N.xml`): the full list of offers.
2. Removes offers that are no longer in the sitemap. Safety guard: if the sitemap has less than half of the stored offers, nothing is removed.
3. Downloads pages of new offers (newest first), at most `MAX_PAGES_PER_PASS` per pass, one every `PAGE_DELAY_MS`. Details come from the page's Next.js data, or from JSON-LD when that is missing. Expired offers and 404s are removed and remembered, so later passes don't download them again while the sitemap still lists them.

While pages are left, the next pass starts after 30 s; once everything is fetched, after `SYNC_INTERVAL_HOURS`. Short passes reread the sitemap often, so a new offer jumps the queue even during the first, hours-long download.

- **New offers only:** stored offers are not refetched when their sitemap `lastmod` changes. Eldorado bumps that date almost daily for most offers without changing the page. Offers found expired are not refetched either: they are skipped until they leave the sitemap.
- **Stop and resume:** a sync can be stopped at any time; the next one continues where it left off.
- **Several processes:** they can share one database. A lock in SQLite makes sure only one syncs.
- **Polite crawling:** on 429 the server waits (`Retry-After` or `RETRY_BACKOFF_MS`), sends its own User-Agent and never visits `/redirect/` or `/api/` (disallowed in their robots.txt).
- **First download:** about 15 000 pages × 1.5 s, roughly 6–7 hours. After that only new offers are fetched.

The database schema is the same as in the Node version of this project, so an existing `jobnow.sqlite` can be copied into `.data/` and used as is.

## Requirements

- Python ≥ 3.13
- [uv](https://docs.astral.sh/uv/)
- for PDFs from `render_cv`: an installed Chrome or Edge

## Running

```bash
uv sync
uv run jobnow-mcp      # MCP server over stdio
uv run jobnow-api      # REST API
```

Without uv: `python -m venv .venv`, then `.venv/Scripts/pip install -e .` (Windows) or `.venv/bin/pip install -e .`.

Try the MCP server in the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector uv run jobnow-mcp
```

## Development

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
uv run mypy
```

Tests use no network; `tests/fixtures/` holds saved real pages.

## Configuration

Environment variables, all optional.

| variable | default | description |
|---|---|---|
| `DB_PATH` | `.data/jobnow.sqlite` | database file |
| `SYNC_ENABLED` | `true` | `false` = search only, no sync |
| `SYNC_INTERVAL_HOURS` | `1` | pause between passes when the database is up to date |
| `MAX_PAGES_PER_PASS` | `500` | offer pages per pass (about 15 min) |
| `PAGE_DELAY_MS` | `1500` | pause between offer pages |
| `RETRY_BACKOFF_MS` | `30000` | wait after 429/5xx without `Retry-After` |
| `ELDORADO_BASE_URL` | `https://czyjesteldorado.pl` | source address |
| `USER_AGENT` | `jobnow-python/<version> (personal job search tool)` | request User-Agent |
| `REQUEST_TIMEOUT_MS` | `15000` | request timeout |
| `PROFILE_PATH` | `.data/profile.json` | candidate profile (template: `profile.example.json`) |
| `CV_OUTPUT_DIR` | `.data/cv` | where `render_cv` writes PDF and HTML |
| `BROWSER_PATH` | detected | Chrome or Edge executable for PDFs |
| `APPLICATIONS_PATH` | `.data/applications.json` | offers you applied to |
| `API_HOST` | `127.0.0.1` | REST API host |
| `API_PORT` | `8000` | REST API port |
| `JOBNOW_APP_HTML` | bundled | optional custom path to the self-contained MCP App HTML bundle |

Paths default to `.data/` in a git checkout (or `~/.jobnow/` in installed wheels). Logs go to stderr, because stdout carries the MCP protocol.

## Changing the database schema

The database stores its version in `PRAGMA user_version`. On start the server runs the missing steps from `MIGRATIONS` in [`src/jobnow/db/migrations.py`](src/jobnow/db/migrations.py), each in a transaction.

- **New change:** append a new SQL step to the list.
- **Existing steps:** never edit them; existing databases have already run them.
- **New columns:** old rows get `NULL`. Fill them in the same step from data already in the database, or delete those rows so the next sync fetches them again.

## Layout

```
src/jobnow/
  main.py               MCP server (stdio): wires the modules
  api.py                REST API (FastAPI) over the same functions
  wiring.py             builds the services shared by both
  config.py             settings from environment variables
  model.py              base Pydantic model (camelCase JSON)
  errors.py             errors shown to the user / AI client
  tools/                MCP tool definitions and registry
  ui/                   SEP-1865 MCP App HTML bundle and resource registration
  jobs/                 search_jobs, get_job, search tokens, salaries
  db/                   SQLite: offers, filters, meta, lock, migrations
  http/                 GET with timeout and Retry-After
  sources/eldorado/     sitemap and offer page parsing (Next.js / JSON-LD)
  sync/                 diff, crawl with retries, sync loop
  cv/                   profile, skill match, tailored CV rules, HTML template, PDF, render_cv
  applications/         applications file (atomic writes), mark_applied
  util/                 time, rounding, logging, sleep
tests/                  pytest, no network
```

## License

MIT
