# Forex pre-open briefing agent

An agentic AI that writes a currency-market briefing **before the European open** and **before the New York open**. It collects Forex news from Reuters and other major sources, runs a quantitative analysis of the major currency pairs, and uses Claude to write the briefing.

**Author:** Jeeson Augustine  
**Co-author:** Claude (Anthropic)

## What it does

1. **Works out the session times in UTC/GMT, adjusting for daylight saving** (`forex_agent/sessions.py`).
   Each open is defined in local exchange time: London 08:00 and New York 08:00 ET. These are converted to UTC with the IANA time-zone database. Europe and the US change their clocks on different dates, and this is handled automatically:

   | Period (example: 2027) | European open | Briefing | New York open | Briefing | Gap |
   |---|---|---|---|---|---|
   | Winter (GMT / EST) | 08:00 UTC | 07:00 | 13:00 UTC | 12:00 | 5h |
   | 14–27 Mar (US already on summer time) | 08:00 UTC | 07:00 | 12:00 UTC | 11:00 | **4h** |
   | Summer (BST / EDT) | 07:00 UTC | 06:00 | 12:00 UTC | 11:00 | 5h |
   | 31 Oct–6 Nov (UK back on winter time) | 08:00 UTC | 07:00 | 12:00 UTC | 11:00 | **4h** |

   Run `python -m forex_agent schedule --year 2027` to print this table for any year.

2. **Gathers news** (`forex_agent/news.py`) from public RSS feeds: FXStreet, Investing.com, CNBC, BBC Business, the ECB, the Federal Reserve and the Bank of England. It keeps only recent, FX-relevant items. Reuters no longer publishes public RSS, so Claude's **web search tool** fills the gap. The search is limited to reuters.com, bloomberg.com, ft.com, wsj.com, CNBC, FXStreet and central-bank sites (edit `search_domains` in `config.yaml` to change this).

3. **Runs a quantitative analysis** (`forex_agent/quant.py`) of EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, USDCAD, NZDUSD, EURGBP and EURJPY. For each pair it computes:
   - 1-, 5- and 20-day % change
   - 20-day realised volatility
   - ATR(14)
   - RSI(14)
   - 20-day z-score
   - 20/50/200-day moving-average position and trend regime
   - distance from the 52-week high and low
   - the overnight (Asian-session) range compared with ATR
   - classic pivots (P, R1/R2, S1/S2)

   It also builds a 60-day correlation matrix of returns.

4. **Writes the briefing with Claude** (`forex_agent/agent.py`). Claude (`claude-opus-5-5` by default) gets four tools: session clock, headlines, pair stats and correlations, plus web search. It decides what to look up, then writes a Markdown briefing with these sections: key takeaways, overnight news, macro and central banks, session calendar, pair-by-pair view with levels, correlations, risks, and sources.

Briefings are saved to `briefings/YYYY/MM/YYYY-MM-DD_europe.md` and `..._newyork.md`.

## Set-up

```bash
git clone -b forex https://github.com/<your-username>/forex-agent.git
cd forex-agent
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

You need a Claude API key from the Claude Console (https://platform.claude.com):

```bash
export ANTHROPIC_API_KEY=sk-ant-...         # Windows PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-..."
```

## Running it

```bash
python -m forex_agent run --session europe --print     # European pre-open briefing now
python -m forex_agent run --session newyork --print    # New York pre-open briefing now
python -m forex_agent run --session auto               # only runs if a briefing is due right now
python -m forex_agent schedule --year 2027             # DST-adjusted UTC timetable
pytest -q                                              # tests, including the DST edge weeks
```

## Running it automatically on GitHub

`.github/workflows/briefing.yml` runs on weekdays at every UTC hour when a briefing could be due (06, 07, 11 and 12 UTC). The agent then decides, with the correct daylight-saving rules, whether a briefing is due. GitHub's cron can't follow daylight saving by itself. Each new briefing is committed back to the repository.

To turn it on, go to **Settings → Secrets and variables → Actions → New repository secret** and add `ANTHROPIC_API_KEY`. You can also trigger a run by hand from the **Actions** tab ("Run workflow").

Note: GitHub sometimes starts scheduled jobs a few minutes late. The run window is 59 minutes, so a briefing is still produced, about 55 minutes before the open.

## Configuration (`config.yaml`)

| Key | Meaning |
|---|---|
| `pairs` | Currency pairs to analyse |
| `lead_minutes` | How long before the open the briefing should be ready (default 60) |
| `llm.model` | `claude-opus-5-5` (default, best quality) or `claude-sonnet-5-5` (cheaper) |
| `llm.effort` | `low` … `max`: how hard Claude thinks |
| `search_domains` | Sites Claude's web search may use |
| `feeds` | RSS feeds to read |
| `keywords` | Filter for FX-relevant headlines |

## Data sources and terms

- News is read only from **public RSS feeds** and through Claude's web search on the listed domains. The agent never scrapes paywalled pages. Briefings quote headlines briefly and link to the original article.
- Prices come from Yahoo Finance through `yfinance`. The data is free and delayed, for personal and research use. For live or commercial use, swap `load_prices()` in `quant.py` for a broker or paid feed (for example OANDA, Polygon or LSEG).
- Briefings are market commentary for information only, not investment advice.

## Project layout

```
forex_agent/
  sessions.py   # DST-aware session clock
  news.py       # RSS collection and filtering
  quant.py      # pair analytics and correlations
  agent.py      # Claude agent with tools and web search
  main.py       # command-line interface
config.yaml
tests/
.github/workflows/briefing.yml
briefings/      # generated briefings
```
