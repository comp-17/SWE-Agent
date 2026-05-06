"""Reproduce Table 3: ACI design ablations (SWE-agent paper, arxiv 2405.15793).

Table 3 ablates each component of the Agent-Computer Interface (ACI) on
SWE-bench Lite (300 instances). The default SWE-agent configuration achieves
18.0%. Each row removes or degrades one component and reports the drop.

Pre-computed ablation artifacts are not publicly released in
SWE-bench/experiments. This module reports paper numbers and, for the
default configuration, verifies against the downloadable artifact.
"""

from reproduce.constants import TABLE_3_PAPER, TABLE_1_ARTIFACT_URLS
from reproduce.utils import count_resolved, delta_symbol, fetch_results, pct, print_header

_DEFAULT_LITE_URL = TABLE_1_ARTIFACT_URLS["SWE-agent (GPT-4 Turbo)"][0]


def reproduce_table_3() -> dict:
    """Reproduce Table 3 from paper numbers; verify default row from artifact.

    Returns a dict mapping ablation name -> {"category", "resolved_pct", "source"}.
    """
    print_header("Table 3 — ACI Design Ablations on SWE-bench Lite (% Resolved)")

    # Verify the default row (18.0%) from the downloadable artifact
    default_data = fetch_results(_DEFAULT_LITE_URL)
    default_res, default_tot = count_resolved(default_data, known_total=300)
    default_computed = pct(default_res, default_tot) if default_tot > 0 else None

    col_w = 32
    print(f"\n{'Ablation':<{col_w}} {'Category':<14} {'% Resolved':>10} {'Paper':>8} {'Δ':>7}  {'Source':>10}")
    print("-" * 84)

    rows = {}
    current_category = None
    category_order = ["Editor", "Search", "File Viewer", "Context"]

    for category in category_order:
        category_rows = {
            k: v for k, v in TABLE_3_PAPER.items() if v["category"] == category
        }
        # Print default (is_default=True) first, then ablations
        sorted_rows = sorted(category_rows.items(), key=lambda x: (not x[1]["is_default"]))

        for ablation, info in sorted_rows:
            paper_pct = info["resolved_pct"]
            is_default = info["is_default"]

            if is_default and default_computed is not None:
                computed = default_computed
                source = "artifact"
            else:
                computed = None
                source = "paper"

            display_pct = computed if computed is not None else paper_pct
            paper_str   = f"{paper_pct:.1f}"
            display_str = f"{display_pct:.1f}" if display_pct is not None else "—"
            delta_str   = delta_symbol(computed, paper_pct) if computed is not None else "paper"

            marker = " *" if is_default else "  "
            print(
                f"{marker}{ablation:<{col_w - 2}} {category:<14} {display_str:>10} "
                f"{paper_str:>8} {delta_str:>7}  {source:>10}"
            )
            rows[ablation] = {
                "category": category,
                "resolved_pct": display_pct,
                "source": source,
            }

    print()
    print("* = default SWE-agent configuration (verified from SWE-bench/experiments artifact).")
    print("  All other rows are taken directly from the paper; ablation artifacts are")
    print("  not publicly released. To reproduce, run with modified configs:")
    print("  see reproduce/improvement/ for an example of config-based ablation.")
    return rows


if __name__ == "__main__":
    reproduce_table_3()
