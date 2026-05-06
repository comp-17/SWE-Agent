"""Reproduce Table 2: HumanEvalFix results (SWE-agent paper, arxiv 2405.15793).

Table 2 shows pass@1 (%) on HumanEvalFix across Python, JavaScript, and Java
for several models, with SWE-agent (GPT-4 Turbo) as the top performer.

Pre-computed artifacts for HumanEvalFix are not publicly released in the
SWE-bench/experiments repository. This module reports the paper's ground-truth
numbers and checks the experiments repo for any available artifacts.
"""

from reproduce.constants import TABLE_2_ARTIFACT_URLS, TABLE_2_PAPER
from reproduce.utils import count_resolved, fetch_results, print_header


def reproduce_table_2() -> dict:
    """Reproduce Table 2 from available artifacts; fall back to paper numbers.

    Returns a dict mapping model name -> {"python", "js", "java"} pass@1 pcts.
    """
    print_header("Table 2 — HumanEvalFix Results (pass@1 %)")

    col_w = 34
    print(f"\n{'Model':<{col_w}} {'Python':>8} {'JS':>8} {'Java':>8}  {'Source':>12}")
    print("-" * 72)

    rows = {}
    for model, paper_vals in TABLE_2_PAPER.items():
        url = TABLE_2_ARTIFACT_URLS.get(model)
        computed = None
        source = "paper"

        if url:
            data = fetch_results(url)
            if data is not None:
                # HumanEvalFix results may be stored per-language
                py  = data.get("python", {})
                js  = data.get("javascript", data.get("js", {}))
                java = data.get("java", {})
                if py and js and java:
                    computed = {
                        "python": py.get("pass_at_1", py.get("pass@1")),
                        "js":     js.get("pass_at_1", js.get("pass@1")),
                        "java":   java.get("pass_at_1", java.get("pass@1")),
                    }
                    source = "artifact"

        display = computed if computed else paper_vals
        py_str   = f"{display['python']:.1f}" if display.get("python") is not None else "—"
        js_str   = f"{display['js']:.1f}"     if display.get("js")     is not None else "—"
        java_str = f"{display['java']:.1f}"   if display.get("java")   is not None else "—"

        print(f"{model:<{col_w}} {py_str:>8} {js_str:>8} {java_str:>8}  {source:>12}")
        rows[model] = {"python": display.get("python"), "js": display.get("js"), "java": display.get("java")}

    print()
    print("Note: HumanEvalFix artifacts are not released in SWE-bench/experiments.")
    print("      Numbers marked 'paper' are taken directly from arxiv 2405.15793.")
    print("      To fully reproduce, run: sweagent run --config config/humaneval.yaml")
    return rows


if __name__ == "__main__":
    reproduce_table_2()
