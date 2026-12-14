# Forex Trendy Pair Finder — TrendPulse Market Scanner

An interactive browser-based forex trend scanner for reviewing top-ranked currency pairs across H4 and H1 timeframes.

The dashboard combines trend direction, EMA movement, structural strength, trend duration, breakout state, historical outcomes, and manual review controls in a TradingView-style interface.

## Live Demo

Once GitHub Pages is enabled:

**[Open the live TrendPulse dashboard](https://tonystark4747.github.io/Forex-trendy-pair-finder/)**

The dashboard is also available as [`index.html`](index.html) inside this repository.

## Demo features

- H4 and H1 timeframe switching
- Live mode and historical date navigation
- Top-5 trending pair tabs
- Bullish, bearish, active, paused, win, and loss states
- Trend score and component breakdown
- EMA overlays on interactive candlestick charts
- Breakout and result markers
- Historical daily ranking review
- Manual pair selection workflow
- Interactive chart crosshair
- Ruler/measurement tool
- IST timestamp display
- Responsive dark TradingView-style layout

## How it works

```text
Historical trend-review data
             │
             ▼
Embedded dashboard dataset
             │
             ├── Pair rankings
             ├── Trend direction
             ├── EMA values
             ├── Strength and structure
             └── Historical outcomes
             │
             ▼
Interactive TrendPulse browser dashboard
```

## Repository files

| File | Purpose |
| --- | --- |
| `index.html` | GitHub Pages entry point and interactive dashboard |
| `trendpulse_viewer (13).html` | Original dashboard HTML source |
| `trendpulse_review_sheet (12).csv` | Historical review and ranking data |
| `Dataset trendy pair finder.py` | Dataset/trend-finder processing script |
| `Dataset trendy pair finder (1).py` | Alternate dataset-processing version |

## Run locally

Because the dashboard is a static HTML file, it can be opened directly in a modern browser. A local web server is recommended:

```bash
python -m http.server 8000
```

Then open:

```text
http://localhost:8000
```

## Enable GitHub Pages

1. Open the repository on GitHub.
2. Go to **Settings → Pages**.
3. Under **Build and deployment**, choose **Deploy from a branch**.
4. Select the `main` branch and the `/ (root)` folder.
5. Click **Save**.
6. Open the published URL shown by GitHub.

## Data and methodology

The dashboard is intended for trend research and manual review. Scores combine project-specific trend components such as:

- Direction and trend state
- EMA slope
- Structural strength
- Trend duration
- Breakout status
- Historical outcome labels

These rankings are research outputs, not guaranteed trading signals.

## Responsible use

- Use the dashboard for research and education.
- Verify data quality and timestamps before making decisions.
- Do not treat rankings as investment advice.
- Past outcomes do not guarantee future performance.
- Add independent risk management and validation before any live trading use.

## Technology

`HTML` · `CSS` · `JavaScript` · `Lightweight Charts` · `Python` · `CSV` · `Technical Analysis`

## SEO keywords

Forex trend scanner, trendy forex pair finder, currency pair ranking, H4 forex analysis, H1 forex scanner, TradingView-style dashboard, EMA trend analysis, breakout tracker, forex market dashboard, technical analysis dashboard, interactive candlestick chart, Lightweight Charts, Python forex research.

## License

Add a license before accepting contributions or redistributing the project.
