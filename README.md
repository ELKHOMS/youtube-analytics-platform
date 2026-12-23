# YouTube Analytics Platform

Analytics for YouTube creators: which videos over-perform and why, which title styles, topics and formats work on *your* channel, when to publish, how fast the channel is growing, and how a planned video is likely to do. Every finding comes with the number of videos behind it and a significance test, so you can tell a real pattern from luck.

**Live demo:** https://elkhoms-youtube-analytics.streamlit.app (opens on a synthetic sample channel; use your own YouTube Data API key or YouTube Studio export for real data)

It works with three sources:

| Source | What you get |
|---|---|
| **YouTube Data API v3** (any public channel, free API key) | Views, likes, comments, duration, publish time, title, description, tags, category |
| **YouTube Studio export** (your own channel) | All of the above **plus** retention (average % viewed, average view duration), impressions, click-through rate and subscribers gained |
| **CSV / Excel** in this project's column names | Whatever columns you provide |

The app never invents metrics the source doesn't give. Retention, impressions and click-through rate appear only when they come from your own Studio export; for public API data those screens say they're unavailable.

![tests](https://github.com/ELKHOMS/youtube-analytics-platform/actions/workflows/tests.yml/badge.svg)
![python](https://img.shields.io/badge/python-3.10%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)

> **About the sample data:** the built-in "Sample Data Academy" channel is **synthetic** (`scripts/make_sample_data.py`, fixed seed). It doesn't exist. A few patterns were built in on purpose so the analysis has something to find: titles with numbers do better, question titles do worse, interview videos do better, Shorts get views but fewer likes, and longer videos keep a smaller share of viewers. Upload day was **not** given any effect, and the app correctly reports that no day is clearly better.

## Features

- **Overview:** KPIs (views, median views, engagement rate, uploads per week, Shorts share), every video on one chart, uploads per month, format comparison
- **Videos:** searchable table, side-by-side comparison of 2-5 videos, over- and under-performers
- **Content:** title styles (numbers, questions, brackets, emoji, ALL-CAPS, length), title words and two-word phrases, hashtags, categories, video length, retention by length (Studio data)
- **Timing:** performance by upload day and hour in your time zone, with a Kruskal-Wallis test; the hour chart is hidden when the source has dates only
- **Growth:** daily views gained, measured from saved snapshots, the videos gaining most this week, and a 30-day projection at the current pace
- **Forecast:** type a planned title, pick format and category, and see the expected views next to your recent videos, with a likely range and the model's measured error
- **Recommendations:** generated from the tests above; each one shows its evidence
- **Export:** Excel workbook, single-file HTML report, CSV
- **REST API (FastAPI):** the same analysis for uploaded files or a channel URL, plus stored channels and growth

## Screenshots

Charts rendered from the synthetic sample with the app's own code (`scripts/make_readme_images.py`):

| Every video, sized by performance | Title styles |
|---|---|
| ![videos](docs/images/videos.png) | ![titles](docs/images/titles.png) |

| Title words and phrases | Upload day (no clear winner) |
|---|---|
| ![keywords](docs/images/keywords.png) | ![weekday](docs/images/weekday.png) |

| Retention by length (Studio export) | Growth from snapshots |
|---|---|
| ![retention](docs/images/retention.png) | ![growth](docs/images/growth.png) |

<!-- App screenshots: run `streamlit run app.py`, save the Overview, Content and Recommendations tabs
to docs/screenshots/ and uncomment:
![Overview](docs/screenshots/overview.png)
![Content](docs/screenshots/content.png)
![Recommendations](docs/screenshots/recommendations.png)
-->

## How the analysis stays honest

**1. Comparing videos fairly.** A three-year-old video has had more time to collect views than last week's, and Shorts collect views differently from long videos. Comparing raw view counts would just say "old videos win". The app fits `log(views) ~ log(age) + format` on the channel's videos older than 7 days and uses each video's **relative performance**: actual views divided by the views expected for its age and format. `1.0` is typical; `1.5` means 50% more views than expected. A test checks that relative performance has no correlation left with age.

**2. Saying when there's no pattern.** Group comparisons use non-parametric tests (Mann-Whitney U for yes/no title features, Kruskal-Wallis across days, hours and categories), require at least 5 videos per group, and only become recommendations when p < 0.05. Otherwise the app says "no clear best upload day" instead of picking the day with the highest bar.

**3. Growth needs history.** One download of lifetime view counts can't separate "the channel grew" from "older videos had more time". The app saves a snapshot of every video's views each time you refresh, and growth is computed from the differences between days.

**4. Forecasts with their error.** The planned-video model predicts relative performance from format, title features and category, using the channel's own videos. Cross-validated median error on the sample is 40%, against 45% for always guessing "typical". YouTube is noisy, and the app shows both numbers. Expected views are that multiplier times the median of your last 10 videos of the same format. The 30-day channel projection carries the last 14 days' average forward, because a straight-line trend would turn one viral video into a promise of endless growth.

## Results on the sample channel

218 videos (46 Shorts), Jan 2023 to Dec 2025, 1.65M views, engagement rate 3.5%, 1.4 uploads per week.

Recommendations the app produces, word for word:

- *Number in title: +37% views.* Long videos with a number got a median 1.16× typical views (82 videos) vs 0.85× without (88 videos), p = 0.019.
- *Question in title: −37% views.* 0.62× (30 videos) vs 0.99× (140 videos), p = 0.032.
- *'People & Blogs' videos do best.* Median 1.54× typical over 20 videos, vs 0.85× for 'Science & Technology' (Kruskal-Wallis p = 0.001).
- *Shorts bring views; long videos bring engagement.* Median like rate 1.6% on Shorts vs 4.5% on long videos.
- *Viewers watch a smaller share of longer videos* (Studio export): 48% for 3-8 min, 45% for 8-15 min, 36% for 15-25 min, 26% for 25+ min (Spearman ρ = −0.84).
- *No clear best upload day* (p = 0.59) and *no clear best upload hour* (p = 0.21).

Each of these matches a pattern the generator built in, and nothing it left out (like upload day) was reported. One planted pattern was missed: evening uploads (17:00-20:00) were given +30%, but with 218 noisy videos the test can't separate it from chance (p = 0.21), so the app doesn't claim it. That is the intended behaviour: with too little data it says nothing rather than guess.

## Architecture

```mermaid
flowchart LR
    API[(YouTube Data API v3)] --> C[youtube_api.py<br/>channel, uploads, videos<br/>quota-aware]
    F[Studio export .zip/.csv<br/>or CSV/Excel] --> I[importers.py]
    C --> S[schema.py<br/>one common video table]
    I --> S
    S --> AN[analysis.py<br/>relative performance, tests,<br/>titles, keywords, hashtags, timing]
    AN --> R[recommendations.py]
    AN --> FC[forecast.py<br/>planned-video model,<br/>30-day projection]
    S --> ST[(store.py<br/>SQLite / PostgreSQL<br/>daily snapshots)]
    ST --> G[growth]
    AN & R & FC & G --> UI[Streamlit app]
    AN & R & FC & G --> REST[FastAPI]
    AN & R --> REP[report.py<br/>Excel, HTML]
```

```
youtube-analytics-platform/
├── app.py                    Streamlit dashboard (8 tabs)
├── ytanalytics/
│   ├── schema.py             common video table; public vs owner-only columns
│   ├── youtube_api.py        YouTube Data API v3 client
│   ├── importers.py          Studio export (.zip / Table data.csv), CSV, Excel
│   ├── analysis.py           relative performance, comparisons, titles, keywords, hashtags, timing, retention
│   ├── recommendations.py    evidence-based recommendations
│   ├── forecast.py           planned-video model, channel projection
│   ├── store.py              snapshot database and growth
│   ├── charts.py             Plotly figures
│   ├── report.py             Excel and HTML reports
│   └── api.py                FastAPI
├── data/                     synthetic sample channel, Studio-format sample, 30 days of snapshots
├── scripts/                  sample generator, README chart renderer
└── tests/                    40 tests
```

### Database

```mermaid
erDiagram
    CHANNEL ||--o{ VIDEO : has
    CHANNEL ||--o{ SNAPSHOT : has
    CHANNEL { string key string title string source datetime updated_at }
    VIDEO { string video_id string title datetime published_at float duration_s string category }
    SNAPSHOT { string video_id date day int views int likes int comments }
```

One snapshot row per video per day (saving twice on the same day replaces that day).

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/ELKHOMS/youtube-analytics-platform.git
cd youtube-analytics-platform
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The sample channel works with no setup.

**Analyse any public channel:** create a free API key at [Google Cloud Console](https://console.cloud.google.com/) (enable *YouTube Data API v3*, then *Credentials → Create credentials → API key*). Paste it in the sidebar, or put it in `YOUTUBE_API_KEY` (see `.env.example`). The key stays in your session and is never written to disk. Analysing 300 videos uses about 14 of the 10,000 free daily quota units.

**Analyse your own channel with retention data:** YouTube Studio → Analytics → *Advanced mode* → *Content* tab → choose the period → *Export current view* → CSV. Upload the downloaded .zip (or the `Table data.csv` inside it).

**Track growth:** press *Save today's snapshot* each day, or call `GET /api/channel?ref=...` from a daily scheduled job. The Growth tab fills in from the second day.

### REST API

```bash
uvicorn ytanalytics.api:app --reload        # docs at http://localhost:8000/docs
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status and whether an API key is configured |
| POST | `/api/analyze` | Upload a Studio export / CSV / Excel, get the full analysis as JSON |
| GET | `/api/channel?ref=@handle` | Fetch a public channel (needs `YOUTUBE_API_KEY`), analyse it and save a snapshot |
| GET | `/api/channels` | Stored channels |
| GET | `/api/channels/{key}/growth` | Daily views gained, top videos this week, 30-day projection |

## Testing

```bash
pip install -r requirements-dev.txt
pytest
```

40 tests:

- **YouTube API client** against a fake YouTube server (`httpx.MockTransport` with responses in the documented API format): URL, handle and ID parsing, pagination, duration parsing, hidden like counts kept empty (not zero), quota-exceeded and invalid-key errors, no owner metrics from public data
- **Importers:** Studio CSV and .zip (Total row dropped, `0:04:30` and percent columns converted), Excel, duplicate and invalid rows, clear errors for wrong files
- **Analysis:** engagement and time zone handling on hand-made data, relative performance is centred on 1 and independent of age, the planted effects are found, and no best upload day is claimed where none was planted
- **Forecast and growth:** the model beats the "typical" baseline, number titles score above question titles, snapshots give the right totals, missing days carry forward, same-day saves replace
- **REST API** and **Streamlit app** (run headlessly with `AppTest`) on both sample formats and on the no-key empty state

## Limitations and next steps

- The public API gives lifetime totals only, so a single fetch can't say how many views a video got in its first week. Growth and "trending now" need daily snapshots over time.
- Hour-of-day analysis needs publish times; Studio exports give dates only.
- Title analysis is English-first. Arabic words are counted as keywords, but there's no Arabic stemming yet.
- Next: OAuth with the YouTube Analytics API for owner metrics without a manual export, a scheduled snapshot job, thumbnail analysis, and comment sentiment.

## License

MIT. See [LICENSE](LICENSE).
