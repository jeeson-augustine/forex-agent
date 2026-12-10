"""The briefing agent: Claude + tools.

Claude gets four local tools (session clock, headlines, per-pair quant stats,
correlations) plus Anthropic's server-side web search, restricted to a list of
major news and central-bank domains (Reuters included). It decides what to look
up, then writes the briefing in Markdown.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date

import anthropic
from anthropic import beta_tool

from .news import Headline
from .sessions import BriefingSlot, london_ny_gap_hours

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior FX strategist writing a pre-open briefing for a professional currency trader.

Work method:
1. Call get_session_clock first so every time you quote is in UTC/GMT and correct for daylight saving.
2. Read the collected headlines (list_headlines). Then use web_search for anything material that is missing or
   needs confirmation, especially Reuters coverage of central banks, inflation, jobs data, geopolitics and
   risk sentiment since the previous session. Search only the allowed domains; quote headlines briefly and
   link to sources rather than copying articles.
3. Call get_pair_stats for each major pair and get_correlations once. Ground every quantitative statement in
   these numbers; never invent prices or levels.

Write the briefing in Markdown with these sections:
- Title line with session, date and the open time in UTC/GMT.
- **Key takeaways**: 3-5 bullets.
- **Overnight / since last session**: what moved and why, with linked sources.
- **Macro and central banks**: policy expectations, speakers, relevant data.
- **Calendar for this session**: scheduled releases and speeches with UTC/GMT times if you found them
  (say clearly when a time could not be confirmed).
- **Pair-by-pair**: for each pair a short paragraph plus a one-line table row: last, 1d/5d %, 20d realised vol,
  ATR, RSI, trend regime, overnight range vs ATR, pivot/R1/S1. Note the directional bias and the levels that matter.
- **Cross-asset and correlations**: notable relationships from the correlation matrix.
- **Risks and scenarios**: what would change the view.
- **Sources**: bullet list of links used.

Be concise, specific and neutral. This is market commentary for information only, not investment advice;
end with a one-line disclaimer saying so."""


def build_tools(slot: BriefingSlot, headlines: list[Headline], quant: dict):
    @beta_tool
    def get_session_clock() -> str:
        """Return the session being briefed, its open time in UTC/GMT (daylight-saving adjusted), the briefing
        deadline, reference opens (Frankfurt, London, New York) and today's London-New York gap in hours."""
        return slot.header() + f"\nLondon-New York gap today: {london_ny_gap_hours(slot.day):g} hours"

    @beta_tool
    def list_headlines(contains: str = "") -> str:
        """List recent FX-related headlines collected from public RSS feeds (newest first).

        Args:
            contains: Optional case-insensitive filter, e.g. "ECB", "yen", "payrolls". Empty returns all.
        """
        items = [h for h in headlines if contains.lower() in f"{h.title} {h.summary}".lower()]
        if not items:
            return "No matching headlines in the RSS digest. Try web_search."
        return "\n".join(h.as_line() for h in items[:80])

    @beta_tool
    def get_pair_stats(pair: str) -> str:
        """Return quantitative statistics for one currency pair: last price, % changes, realised volatility,
        ATR, RSI, z-score, moving-average position, 52-week range, overnight range and classic pivots.

        Args:
            pair: Pair code such as "EURUSD" or "USDJPY".
        """
        key = pair.replace("/", "").upper()
        if key in quant["pairs"]:
            return json.dumps(quant["pairs"][key])
        if key in quant["errors"]:
            return f"Data unavailable for {key}: {quant['errors'][key]}"
        return f"{key} is not in the configured pair list: {sorted(quant['pairs'])}"

    @beta_tool
    def get_correlations() -> str:
        """Return the 60-day correlation matrix of daily log returns across the configured pairs."""
        return json.dumps(quant["correlation_60d"]) or "{}"

    return [get_session_clock, list_headlines, get_pair_stats, get_correlations]


def write_briefing(slot: BriefingSlot, headlines: list[Headline], quant: dict, cfg: dict,
                   client: anthropic.Anthropic | None = None) -> str:
    if client is None:
        key = os.environ.get("ANTHROPIC_API_KEY", "").strip()  # pasted secrets often carry a trailing newline
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it as a repository secret (see README).")
        client = anthropic.Anthropic(api_key=key)
    llm = cfg.get("llm", {})
    tools = build_tools(slot, headlines, quant)
    web_search = {
        "type": "web_search_20260318",
        "name": "web_search",
        "max_uses": llm.get("max_web_searches", 8),
        "allowed_domains": cfg.get("search_domains", ["reuters.com"]),
    }
    pairs = ", ".join(quant["pairs"]) or ", ".join(cfg.get("pairs", []))
    user_msg = (
        f"Prepare the briefing for the {slot.session.name} on {slot.day.isoformat()} "
        f"(day of week: {slot.day.strftime('%A')}). Pairs to cover: {pairs}."
    )

    runner = client.beta.messages.tool_runner(
        model=llm.get("model", "claude-opus-5-5"),
        max_tokens=llm.get("max_tokens", 16000),
        system=SYSTEM_PROMPT,
        thinking={"type": "adaptive"},
        output_config={"effort": llm.get("effort", "high")},
        # If a request is ever declined by a safety classifier, let the API retry it on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        tools=[*tools, web_search],
        messages=[{"role": "user", "content": user_msg}],
        max_iterations=llm.get("max_iterations", 25),
    )
    try:
        final = runner.until_done()
    except anthropic.AuthenticationError as exc:
        raise RuntimeError(
            "Claude API rejected the API key (401). Check that the ANTHROPIC_API_KEY secret is a current key "
            "from platform.claude.com (starts with sk-ant-api) and was pasted without extra characters."
        ) from exc

    if final.stop_reason == "refusal":
        raise RuntimeError("The model declined to write the briefing.")
    if final.stop_reason == "max_tokens":
        log.warning("Briefing hit max_tokens and may be truncated; raise llm.max_tokens in config.yaml")
    text = "".join(b.text for b in final.content if b.type == "text").strip()
    if not text:
        raise RuntimeError(f"No briefing text returned (stop_reason={final.stop_reason}).")
    return text
