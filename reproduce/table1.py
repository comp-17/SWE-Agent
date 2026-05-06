"""Reproduce Table 1: Main SWE-bench results (SWE-agent paper, arxiv 2405.15793).

Table 1 compares % resolved on SWE-bench Lite (300 instances) and
SWE-bench Full (2294 instances) across SWE-agent and baseline methods.
"""

from reproduce.constants import TABLE_1_ARTIFACT_URLS, TABLE_1_PAPER
from reproduce.utils import count_resolved, delta_symbol, fetch_results, pct, print_header


def reproduce_table_1() -> dict:
    """Download pre-computed evaluation artifacts and reproduce Table 1.

    Returns a dict mapping method name -> {"lite_pct", "full_pct",
    "lite_paper", "full_paper", "lite_resolved", "lite_total",
    "full_resolved", "full_total"}.
    """
    print_header("Table 1 — Main SWE-bench Results (% Resolved)")

    col_w = 30
    print(f"\n{'Method':<{col_w}} {'Lite %':>8} {'Paper':>8} {'Δ':>7}  {'Full %':>8} {'Paper':>8} {'Δ':>7}")
    print("-" * 72)

    rows = {}
    for method, (lite_url, full_url) in TABLE_1_ARTIFACT_URLS.items():
        paper_full, paper_lite, _, _ = TABLE_1_PAPER[method]

        # --- Lite (300 instances) ---
        lite_data = fetch_results(lite_url) if lite_url else None
        lite_res, lite_tot = count_resolved(lite_data, known_total=300)
        lite_computed = pct(lite_res, lite_tot) if lite_tot > 0 else None

        # --- Full: Verified split (500 instances) used as proxy ---
        full_data = fetch_results(full_url) if full_url else None
        full_res, full_tot = count_resolved(full_data, known_total=500)
        full_computed = pct(full_res, full_tot) if full_tot > 0 else None

        lite_str   = f"{lite_computed:.2f}" if lite_computed is not None else "—"
        paper_l    = f"{paper_lite:.2f}"    if paper_lite  is not None else "—"
        delta_l    = delta_symbol(lite_computed, paper_lite)

        full_str   = f"{full_computed:.2f}" if full_computed is not None else "—"
        paper_f    = f"{paper_full:.2f}"    if paper_full  is not None else "—"
        delta_f    = delta_symbol(full_computed, paper_full)

        print(f"{method:<{col_w}} {lite_str:>8} {paper_l:>8} {delta_l:>7}  {full_str:>8} {paper_f:>8} {delta_f:>7}")

        rows[method] = {
            "lite_pct":     lite_computed,
            "full_pct":     full_computed,
            "lite_paper":   paper_lite,
            "full_paper":   paper_full,
            "lite_resolved": lite_res,
            "lite_total":   lite_tot,
            "full_resolved": full_res,
            "full_total":   full_tot,
        }

    print()
    print("Note: 'Full %' uses the SWE-bench Verified split (500 instances) as a proxy")
    print("      for the original paper's full test split (2294 instances).")
    print("      The original 2294-instance split is no longer the primary benchmark.")
    return rows


if __name__ == "__main__":
    reproduce_table_1()
