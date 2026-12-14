"""LLM judge for definitions (FR-BEN-23): optional, labelled, never gating.

For every predicted term aligned to a gold term (relaxed alignment) where both have a
definition, a judge model rates how well the predicted definition conveys the gold one, on
the 1-5 rubric in ``prompts/judge_definitions_<version>.md``. It runs only on request
(``lakeloom-bench judge``). Its results go to ``<session>/judge.json`` and a report section
labelled "LLM-judged", never into ``results.json``, the aggregates or the regression gate.

- **Endpoint:** the judge uses OpenRouter's OpenAI-compatible chat API, temperature 0, with
  several pairs per request. The key is the agent's (env or key file), never logged.
- **Cache:** every rating is cached by (model, rubric version, both texts) in
  ``.bench-data/judge-cache.json``, so a repeated judgement costs nothing and returns the
  same score.
- **Budget:** ``max_pairs`` caps the number of pairs judged per run, and ``max_cost_usd``
  stops the judge when the key's usage grows by that much.
"""

import hashlib
import json
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.score.predict import read_prediction

__all__ = ["JUDGE_VERSION", "JudgeConfig", "Pair", "judge_session", "pairs_for_run", "rubric"]

JUDGE_VERSION = "v1"
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"


def rubric(version: str = JUDGE_VERSION) -> str:
    return (PROMPTS_DIR / f"judge_definitions_{version}.md").read_text(encoding="utf-8").strip()


@dataclass(frozen=True)
class JudgeConfig:
    model: str
    key: str
    max_pairs: int = 200
    max_cost_usd: float = 0.25
    batch: int = 10


@dataclass(frozen=True)
class Pair:
    run: str
    track: str
    pred: str
    gold: str
    candidate: str
    reference: str

    @property
    def cache_key(self) -> str:
        text = json.dumps([self.candidate, self.reference], ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()


def pairs_for_run(folder: Path, gold: GoldFile) -> list[Pair]:
    """Aligned (relaxed) term pairs where both sides have a definition."""
    run: dict[str, Any] = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    alignment_path = folder / "alignment.json"
    if not alignment_path.exists():
        return []
    alignment: dict[str, Any] = json.loads(alignment_path.read_text(encoding="utf-8"))
    pred = read_prediction(folder / "exports", run["model"])
    pred_defs = {t.id: t.definition for t in pred.terms}
    pairs: list[Pair] = []
    for track_name, track in sorted(gold.tracks.items()):
        gold_defs = {t.id: t.definition for t in track.terms}
        for pred_id, gold_id, _tier in (alignment.get(track_name) or {}).get("relaxed", []):
            candidate, reference = pred_defs.get(pred_id), gold_defs.get(gold_id)
            if candidate and reference:
                pairs.append(Pair(folder.name, track_name, pred_id, gold_id, candidate, reference))
    return pairs


Post = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


def _openrouter(key: str) -> Post:
    async def post(body: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=120) as http:
            response = await http.post(
                ENDPOINT, json=body, headers={"Authorization": f"Bearer {key}"}
            )
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    return post


def _parse(text: str) -> dict[str, tuple[int, str]]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {}
    out: dict[str, tuple[int, str]] = {}
    for item in data.get("ratings") or []:
        try:
            score = int(item["score"])
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= score <= 5:
            out[str(item.get("id"))] = (score, str(item.get("reason") or "")[:200])
    return out


async def _judge(
    pairs: list[Pair], config: JudgeConfig, cache: dict[str, Any], post: Post
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    ratings: list[dict[str, Any]] = []
    counts = {"cached": 0, "judged": 0, "unparsed": 0, "requests": 0}
    todo: list[Pair] = []
    for pair in pairs:
        hit = cache.get(f"{config.model}|{JUDGE_VERSION}|{pair.cache_key}")
        if hit:
            ratings.append({**_row(pair), "score": hit["score"], "reason": hit["reason"]})
            counts["cached"] += 1
        else:
            todo.append(pair)
    for start in range(0, len(todo), config.batch):
        chunk = todo[start : start + config.batch]
        listing = "\n\n".join(
            f"id: p{i}\nREFERENCE: {p.reference}\nCANDIDATE: {p.candidate}"
            for i, p in enumerate(chunk)
        )
        body = {
            "model": config.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": rubric()},
                {"role": "user", "content": listing},
            ],
        }
        counts["requests"] += 1
        reply = await post(body)
        text = str(((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
        parsed = _parse(text)
        for i, pair in enumerate(chunk):
            got = parsed.get(f"p{i}")
            if got is None:
                counts["unparsed"] += 1
                continue
            score, reason = got
            cache[f"{config.model}|{JUDGE_VERSION}|{pair.cache_key}"] = {
                "score": score,
                "reason": reason,
            }
            ratings.append({**_row(pair), "score": score, "reason": reason})
            counts["judged"] += 1
    return ratings, counts


def _row(pair: Pair) -> dict[str, Any]:
    return {"run": pair.run, "track": pair.track, "pred": pair.pred, "gold": pair.gold}


async def judge_session(
    session: Path,
    gold_for: Callable[[str], GoldFile],
    config: JudgeConfig,
    cache_path: Path,
    *,
    post: Post | None = None,
    usage: Callable[[], Awaitable[float | None]] | None = None,
) -> dict[str, Any]:
    """Judge every run of a session; write and return ``judge.json``."""
    meta = json.loads((session / "session.json").read_text(encoding="utf-8"))
    cache: dict[str, Any] = (
        json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    )
    send = post or _openrouter(config.key)
    before = await usage() if usage else None
    runs: dict[str, Any] = {}
    stopped: str | None = None
    for name in meta["runs"]:
        folder = session / name
        dataset = json.loads((folder / "run.json").read_text(encoding="utf-8"))["dataset"]
        pairs = pairs_for_run(folder, gold_for(dataset))[: config.max_pairs]
        ratings, counts = await _judge(pairs, config, cache, send)
        scores = [r["score"] for r in ratings]
        runs[name] = {
            "pairs": len(pairs),
            "mean_score": round(statistics.fmean(scores), 3) if scores else None,
            "distribution": {str(k): scores.count(k) for k in range(1, 6)},
            "counts": counts,
            "ratings": sorted(ratings, key=lambda r: (r["track"], r["gold"])),
        }
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, indent=1, sort_keys=True), encoding="utf-8")
        if usage and before is not None:
            now = await usage()
            if now is not None and now - before >= config.max_cost_usd:
                stopped = f"cost budget {config.max_cost_usd} USD reached after {name}"
                break
    result = {
        "label": "LLM-judged",
        "judge_model": config.model,
        "rubric_version": JUDGE_VERSION,
        "runs": runs,
        "stopped": stopped,
        # OpenRouter's usage counter lags a little: approximate, never below zero.
        "cost_usd_approx": max(round((await usage() or 0) - before, 6), 0.0)
        if usage and before is not None
        else None,
    }
    (session / "judge.json").write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return result
