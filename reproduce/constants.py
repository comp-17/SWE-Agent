"""Ground-truth numbers from the SWE-agent paper (arxiv 2405.15793)."""

# Table 1: Main results — % resolved
# Format: (full_swebench_pct, lite_pct, avg_cost_full, avg_cost_lite)
TABLE_1_PAPER = {
    "SWE-agent (GPT-4 Turbo)":     (12.47, 18.00, 1.59, 1.67),
    "SWE-agent (Claude 3 Opus)":   (10.46, 13.00, 2.59, 2.18),
    "RAG (GPT-4 Turbo)":           ( 1.31,  2.67, 0.13, 0.13),
    "RAG (Claude 3 Opus)":         ( 3.79,  4.33, 0.25, 0.25),
    "Shell-only (GPT-4 Turbo)":    (  None, 11.00,  None, 1.46),
    "Shell-only (no demo)":        (  None,  7.33,  None, 0.79),
}

# Artifact URLs from SWE-bench/experiments on GitHub
# raw.githubusercontent.com/SWE-bench/experiments/main/...
_BASE = "https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation"

TABLE_1_ARTIFACT_URLS = {
    # (lite_url, full_url)  — full_url is None when not available
    "SWE-agent (GPT-4 Turbo)": (
        f"{_BASE}/lite/20240402_sweagent_gpt4/results/results.json",
        f"{_BASE}/verified/20240402_sweagent_gpt4/results/results.json",
    ),
    "SWE-agent (Claude 3 Opus)": (
        f"{_BASE}/lite/20240402_sweagent_claude3opus/results/results.json",
        f"{_BASE}/verified/20240402_sweagent_claude3opus/results/results.json",
    ),
    "RAG (GPT-4 Turbo)": (
        f"{_BASE}/lite/20240402_rag_gpt4/results/results.json",
        None,
    ),
    "RAG (Claude 3 Opus)": (
        f"{_BASE}/lite/20240402_rag_claude3opus/results/results.json",
        None,
    ),
    # Shell-only ablation artifacts are not publicly released in SWE-bench/experiments.
    # Numbers are taken directly from the paper.
    "Shell-only (GPT-4 Turbo)": (None, None),
    "Shell-only (no demo)":     (None, None),
}

# Table 2: HumanEvalFix — pass@1 (%)
TABLE_2_PAPER = {
    "CodeLLaMa-instruct-13B":         {"python": 29.2, "js": 19.5, "java": 32.3},
    "GPT-4":                          {"python": 47.0, "js": 48.2, "java": 50.0},
    "DeepseekCoder-CodeAlpaca-6.7B":  {"python": 49.4, "js": 51.8, "java": 45.1},
    "WaveCoder-DS-6.7B":              {"python": 57.9, "js": 52.4, "java": 57.3},
    "SWE-agent (GPT-4 Turbo)":        {"python": 87.7, "js": 89.7, "java": 87.9},
}

TABLE_2_ARTIFACT_URLS = {
    "SWE-agent (GPT-4 Turbo)": f"{_BASE}/humaneval/20240402_sweagent_gpt4/results/results.json",
}

# Table 3: ACI ablations on SWE-bench Lite — % resolved
# Columns: Editor, Search, File Viewer, Context
# 🍜 = best/default configuration used in the final SWE-agent
TABLE_3_PAPER = {
    # Editor ablations
    "edit + linting (default)": {"category": "Editor", "resolved_pct": 18.0, "is_default": True},
    "edit (no linting)":        {"category": "Editor", "resolved_pct": 15.0, "is_default": False},
    "no edit tool":             {"category": "Editor", "resolved_pct": 10.3, "is_default": False},
    # Search ablations
    "summarized search (default)": {"category": "Search", "resolved_pct": 18.0, "is_default": True},
    "iterative search":            {"category": "Search", "resolved_pct": 12.0, "is_default": False},
    "no search":                   {"category": "Search", "resolved_pct": 15.7, "is_default": False},
    # File viewer ablations
    "100-line window (default)": {"category": "File Viewer", "resolved_pct": 18.0, "is_default": True},
    "30-line window":            {"category": "File Viewer", "resolved_pct": 14.3, "is_default": False},
    "full file":                 {"category": "File Viewer", "resolved_pct": 12.7, "is_default": False},
    # Context ablations
    "last 5 obs. (default)": {"category": "Context", "resolved_pct": 18.0, "is_default": True},
    "full history":          {"category": "Context", "resolved_pct": 15.0, "is_default": False},
    "w/o demonstration":     {"category": "Context", "resolved_pct": 16.3, "is_default": False},
}
