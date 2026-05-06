#!/usr/bin/env python3
"""Compare BM25-enhanced results against the baseline.

Usage:
    python reproduce/improvement/analyze_results.py \\
        --baseline_url <url-or-path>  \\
        --improved_dir trajectories/bm25_enhanced

Prints a side-by-side resolution rate table and updates results.md.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[2]))

from reproduce.utils import count_resolved, pct, fetch_results, print_header
from reproduce.constants import TABLE_1_ARTIFACT_URLS

_BASELINE_URL = TABLE_1_ARTIFACT_URLS["SWE-agent (GPT-4 Turbo)"][0]
_BASELINE_PAPER = 18.00
_LITE_TOTAL = 300


def load_local_results(path: Path) -> dict | None:
    results_json = path / "results.json"
    preds_json = path / "preds.json"

    if results_json.exists():
        return json.loads(results_json.read_text())
    if preds_json.exists():
        # Count resolved from preds: any patch is a submission; resolved must come from eval
        print(f"  [info] Only preds.json found at {path}. Run sb-cli to get results.json first.")
        return None
    return None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--improved_dir", type=Path, default=Path("trajectories/bm25_enhanced"),
                   help="Directory containing improved run results")
    p.add_argument("--baseline_url", default=_BASELINE_URL, help="URL or path for baseline results.json")
    args = p.parse_args()

    print_header("BM25 Improvement vs Baseline — SWE-bench Lite")

    # Baseline
    if args.baseline_url.startswith("http"):
        baseline_data = fetch_results(args.baseline_url)
    else:
        baseline_data = json.loads(Path(args.baseline_url).read_text())
    base_res, base_tot = count_resolved(baseline_data, known_total=_LITE_TOTAL)
    base_pct = pct(base_res, base_tot)

    # Improved
    improved_data = load_local_results(args.improved_dir)
    imp_res, imp_tot = count_resolved(improved_data, known_total=_LITE_TOTAL) if improved_data else (0, 0)
    imp_pct = pct(imp_res, imp_tot) if imp_tot > 0 else None

    print(f"\n{'Configuration':<35} {'Resolved':>9} {'Total':>7} {'%':>8}  {'Δ vs paper':>12}")
    print("-" * 74)
    print(f"{'SWE-agent baseline (paper)':35} {'54':>9} {'300':>7} {'18.00':>8}  {'—':>12}")
    print(f"{'SWE-agent baseline (artifact)':35} {base_res:>9} {base_tot:>7} {base_pct:>8.2f}  "
          f"{base_pct - _BASELINE_PAPER:>+11.2f}")

    if imp_pct is not None:
        delta = imp_pct - _BASELINE_PAPER
        delta_artifact = imp_pct - base_pct
        print(f"{'BM25-Enhanced (ours)':35} {imp_res:>9} {imp_tot:>7} {imp_pct:>8.2f}  "
              f"{delta:>+11.2f}")
        print(f"\n  Δ vs artifact baseline: {delta_artifact:+.2f} pp")
        if delta_artifact > 0:
            print("  ✓ Improvement confirmed.")
        elif delta_artifact == 0:
            print("  → No change vs baseline.")
        else:
            print("  ✗ Performance degraded vs baseline.")
    else:
        print(f"{'BM25-Enhanced (ours)':35} {'—':>9} {'—':>7} {'—':>8}  {'pending':>12}")
        print("\n  Run the improvement first:")
        print("  python reproduce/improvement/run_improvement.py")


if __name__ == "__main__":
    main()
