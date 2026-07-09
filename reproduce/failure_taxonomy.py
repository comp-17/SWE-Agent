import json, re
from collections import defaultdict, Counter

# ── load patch analysis ────────────────────────────────────────────────────
instances = {}
with open("data/patch_analysis.jsonl") as f:
    for line in f:
        r = json.loads(line)
        instances[r["id"]] = r

with open("data/swebench_lite.jsonl") as f:
    raw = {json.loads(l)["instance_id"]: json.loads(l) for l in f}

print(f"Loaded {len(instances)} instances\n")

# ── BM25 overlap analysis ──────────────────────────────────────────────────
# Table 3 showed 79.7% have HIGH BM25 score — but WHY does the agent still fail?
# We now dissect the issue↔patch vocabulary to find the misleading signal.

import math
def tokenize(text):
    return re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", text.lower())

def overlap_analysis(issue_text, patch_text):
    issue_toks = set(tokenize(issue_text))
    patch_toks = set(tokenize(patch_text))
    shared     = issue_toks & patch_toks
    # filter stopwords
    stops = {"the","a","an","is","in","to","of","and","or","for","with",
             "this","that","it","be","as","at","by","we","are","not",
             "from","on","if","can","will","was","has","have","but","so"}
    shared_clean = {t for t in shared if t not in stops and len(t) > 2}
    return {
        "issue_unique": len(issue_toks - stops),
        "patch_unique": len(patch_toks - stops),
        "shared_clean": len(shared_clean),
        "top_shared":   sorted(shared_clean, key=len, reverse=True)[:5],
    }

# ── PAPER FINDING 1: shared tokens are generic, not function-specific ──────
print("=" * 60)
print("FINDING 1 — What tokens are shared between issue and patch?")
print("=" * 60)

token_type_counts = Counter()
all_shared = []

for iid, inst in instances.items():
    issue = raw[iid]["problem_statement"]
    patch = raw[iid]["patch"]
    ov    = overlap_analysis(issue, patch)
    all_shared.extend(ov["top_shared"])

    # classify shared tokens
    for tok in ov["top_shared"]:
        if any(c.isupper() for c in tok[1:]):
            token_type_counts["camelCase/class_name"] += 1
        elif "_" in tok:
            token_type_counts["snake_case (likely func/var)"] += 1
        elif tok.isdigit():
            token_type_counts["numeric"] += 1
        else:
            token_type_counts["plain word"] += 1

print("Classification of shared vocabulary tokens (issue ↔ patch):")
total = sum(token_type_counts.values())
for k, v in token_type_counts.most_common():
    print(f"  {k:40s}: {v:4d}  ({100*v/total:.1f}%)")

# Most common shared tokens — are they function names or generic terms?
top_overall = Counter(all_shared).most_common(20)
print(f"\nTop 20 most-shared tokens across all 300 instances:")
for tok, cnt in top_overall:
    print(f"  {tok:30s}  appears in {cnt} instances")

# ── PAPER FINDING 2: function name in issue vs in patch ───────────────────
print()
print("=" * 60)
print("FINDING 2 — Is the patched function name mentioned in the issue?")
print("=" * 60)

func_in_issue   = 0
func_not_in_issue = 0
partial_match   = 0

for iid, inst in instances.items():
    issue_lower = raw[iid]["problem_statement"].lower()
    for fn in inst["funcs"]:
        fn_lower = fn.lower()
        if fn_lower in issue_lower:
            func_in_issue += 1
        elif any(part in issue_lower for part in fn_lower.split("_") if len(part) > 3):
            partial_match += 1
        else:
            func_not_in_issue += 1

total_funcs = func_in_issue + func_not_in_issue + partial_match
print(f"Patched function name directly in issue text : {func_in_issue:3d} / {total_funcs} ({100*func_in_issue/total_funcs:.1f}%)")
print(f"Partial token match (subword)                : {partial_match:3d} / {total_funcs} ({100*partial_match/total_funcs:.1f}%)")
print(f"Function name NOT in issue text              : {func_not_in_issue:3d} / {total_funcs} ({100*func_not_in_issue/total_funcs:.1f}%)")

print()
print("  → Instances where BM25 could theoretically retrieve the right")
print(f"    function via exact name match: {func_in_issue} / {total_funcs} ({100*func_in_issue/total_funcs:.1f}%)")
print(f"  → Instances where BM25 CANNOT rely on function name: {func_not_in_issue+partial_match} / {total_funcs}")

# ── PAPER FINDING 3: patch complexity by repo ─────────────────────────────
print()
print("=" * 60)
print("FINDING 3 — Patch complexity broken down by repository")
print("=" * 60)

repo_stats = defaultdict(lambda: {"count":0,"lines":[],"funcs":[],"bm25":[]})
for iid, inst in instances.items():
    repo = inst["repo"]
    repo_stats[repo]["count"]  += 1
    repo_stats[repo]["lines"].append(inst["patch_lines"])
    repo_stats[repo]["funcs"].append(inst["n_funcs"])
    repo_stats[repo]["bm25"].append(inst["bm25"])

print(f"{'Repo':35s} {'N':>4} {'AvgLines':>9} {'AvgFuncs':>9} {'AvgBM25':>8}")
print("-" * 70)
for repo, s in sorted(repo_stats.items(), key=lambda x: -x[1]["count"]):
    if s["count"] < 3: continue
    avg_l = sum(s["lines"]) / s["count"]
    avg_f = sum(s["funcs"]) / s["count"]
    avg_b = sum(s["bm25"])  / s["count"]
    print(f"{repo:35s} {s['count']:>4}  {avg_l:>8.1f}  {avg_f:>8.1f}  {avg_b:>8.1f}")

# ── PAPER FINDING 4: BM25 score vs patch visibility ───────────────────────
print()
print("=" * 60)
print("FINDING 4 — Does high BM25 score mean function name is in issue?")
print("=" * 60)

high_bm25_func_in_issue   = 0
high_bm25_func_not        = 0
low_bm25_func_in_issue    = 0
low_bm25_func_not         = 0

for iid, inst in instances.items():
    issue_lower = raw[iid]["problem_statement"].lower()
    has_func    = any(fn.lower() in issue_lower for fn in inst["funcs"])
    if inst["bm25"] >= 15:
        if has_func: high_bm25_func_in_issue += 1
        else:        high_bm25_func_not      += 1
    else:
        if has_func: low_bm25_func_in_issue  += 1
        else:        low_bm25_func_not       += 1

print(f"High BM25 (≥15) + function name in issue : {high_bm25_func_in_issue:3d}")
print(f"High BM25 (≥15) + function name NOT in issue: {high_bm25_func_not:3d}")
print(f"Low  BM25 (<15) + function name in issue : {low_bm25_func_in_issue:3d}")
print(f"Low  BM25 (<15) + function name NOT in issue: {low_bm25_func_not:3d}")
print()
print("  → High BM25 score does NOT reliably indicate the patched function")
print(f"    is retrievable: {high_bm25_func_not} high-BM25 instances have no function")
print(f"    name signal in the issue — the vocabulary overlap is misleading.")

# ── save enriched data ─────────────────────────────────────────────────────
enriched = []
for iid, inst in instances.items():
    issue = raw[iid]["problem_statement"]
    patch = raw[iid]["patch"]
    ov    = overlap_analysis(issue, patch)
    issue_lower = issue.lower()
    inst["func_in_issue"] = any(fn.lower() in issue_lower for fn in inst["funcs"])
    inst["shared_tokens"] = ov["shared_clean"]
    enriched.append(inst)

with open("data/enriched_analysis.jsonl", "w") as f:
    for r in enriched:
        f.write(json.dumps(r) + "\n")

print("\nSaved enriched data to data/enriched_analysis.jsonl")
print("Ready for BM25 precision@k oracle script.")
