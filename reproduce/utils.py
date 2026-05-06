"""Shared utilities: fetch remote results.json and parse resolution counts."""

import json
import urllib.request
from pathlib import Path
from typing import Optional

# Local cache directory so we don't re-download on every run
_CACHE_DIR = Path(__file__).parent / "_cache"


def fetch_results(url: str, *, cache: bool = True) -> Optional[dict]:
    """Download a results.json from *url*, caching locally.

    Returns the parsed dict, or None if the fetch fails.
    """
    _CACHE_DIR.mkdir(exist_ok=True)
    cache_key = url.replace("https://", "").replace("/", "_").replace(":", "_")
    cache_path = _CACHE_DIR / cache_key

    if cache and cache_path.exists():
        return json.loads(cache_path.read_text())

    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            data = json.loads(resp.read())
        if cache:
            cache_path.write_text(json.dumps(data, indent=2))
        return data
    except Exception as exc:
        print(f"  [warn] Could not fetch {url}: {exc}")
        return None


def count_resolved(results: dict, known_total: int | None = None) -> tuple[int, int]:
    """Return (n_resolved, n_total) from a results.json dict.

    Handles multiple formats emitted by different SWE-bench evaluation tools.
    Pass *known_total* to override the denominator (e.g. 300 for SWE-bench Lite).
    """
    if results is None:
        return 0, 0

    # SWE-bench canonical format:
    # {"no_generation": [...], "generated": [...], "resolved": [...], ...}
    if "resolved" in results and "generated" in results and "no_generation" in results:
        n_resolved = len(results["resolved"])
        if known_total is not None:
            return n_resolved, known_total
        # Derive total: all instances attempted = no_generation + generated
        n_total = len(results["no_generation"]) + len(results["generated"])
        return n_resolved, n_total

    # Format: {"resolved": ["id1", ...], "total": N}
    if "resolved" in results and isinstance(results["resolved"], list):
        n_resolved = len(results["resolved"])
        if known_total is not None:
            return n_resolved, known_total
        n_total = results.get("total", n_resolved + len(results.get("unresolved", [])))
        return n_resolved, n_total

    # Format: {"resolved_ids": [...], "unresolved_ids": [...]}
    if "resolved_ids" in results:
        resolved = results["resolved_ids"]
        unresolved = results.get("unresolved_ids", [])
        n_total = known_total if known_total else len(resolved) + len(unresolved)
        return len(resolved), n_total

    # Format: {"instance_id": true/false, ...}
    booleans = {k: v for k, v in results.items() if isinstance(v, bool)}
    if booleans:
        n_resolved = sum(booleans.values())
        n_total = known_total if known_total else len(booleans)
        return n_resolved, n_total

    # Format: {"stats": {"n_resolved": N, "n_total": M}}
    if "stats" in results:
        s = results["stats"]
        return s.get("n_resolved", 0), known_total or s.get("n_total", 0)

    return 0, 0


def pct(n: int, total: int) -> float:
    return round(100.0 * n / total, 2) if total > 0 else 0.0


def delta_symbol(reproduced: Optional[float], paper: Optional[float]) -> str:
    """Return a short Δ string for display."""
    if reproduced is None or paper is None:
        return "N/A"
    diff = reproduced - paper
    sign = "+" if diff >= 0 else ""
    return f"{sign}{diff:.2f}"


def print_header(title: str) -> None:
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width)
