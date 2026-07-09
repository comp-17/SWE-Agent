import json, re, math, ast, pathlib
from collections import Counter

# ── load data ──────────────────────────────────────────────────────────────
instances = {}
with open("data/swebench_lite.jsonl") as f:
    for line in f:
        r = json.loads(line)
        instances[r["instance_id"]] = r

enriched = {}
with open("data/enriched_analysis.jsonl") as f:
    for line in f:
        r = json.loads(line)
        enriched[r["id"]] = r

print(f"Loaded {len(instances)} instances\n")

# ── BM25 helpers ───────────────────────────────────────────────────────────
def tokenize(text):
    return re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", text.lower())

def bm25_scores(query_tokens, docs, k1=1.5, b=0.75):
    N   = len(docs)
    avgdl = sum(len(d) for d in docs) / max(N, 1)
    df  = Counter(t for doc in docs for t in set(doc))
    idf = {t: math.log((N - df[t] + 0.5) / (df[t] + 0.5) + 1) for t in df}
    scores = []
    for doc in docs:
        dl   = len(doc)
        freq = Counter(doc)
        score = sum(
            idf.get(t, 0) * (freq[t] * (k1+1)) /
            (freq[t] + k1 * (1 - b + b * dl / avgdl))
            for t in query_tokens if t in idf
        )
        scores.append(score)
    return scores

# ── extract functions from patch ───────────────────────────────────────────
def gold_functions_from_patch(patch_text):
    """Extract function/method names modified in the gold patch."""
    funcs = []
    for line in patch_text.splitlines():
        m = re.search(r"@@[^@]+@@\s*(.*)", line)
        if m:
            ctx = m.group(1).strip()
            fn  = re.match(r"(?:def|class)\s+(\w+)", ctx)
            if fn:
                funcs.append(fn.group(1))
    return list(set(funcs))

# ── simulate BM25 chunking from patch content ──────────────────────────────
def extract_chunks_from_patch(patch_text):
    """
    Simulate what BM25ContextHook would do:
    treat each changed function block as a retrievable chunk.
    Returns list of (func_name, chunk_tokens).
    """
    chunks = []
    current_func = None
    current_lines = []

    for line in patch_text.splitlines():
        m = re.search(r"@@[^@]+@@\s*(.*)", line)
        if m:
            if current_func and current_lines:
                chunks.append((current_func, tokenize(" ".join(current_lines))))
            ctx = m.group(1).strip()
            fn  = re.match(r"(?:def|class)\s+(\w+)", ctx)
            current_func  = fn.group(1) if fn else f"chunk_{len(chunks)}"
            current_lines = [ctx]
        elif current_func:
            current_lines.append(line.lstrip("+-"))

    if current_func and current_lines:
        chunks.append((current_func, tokenize(" ".join(current_lines))))

    return chunks

# ── oracle evaluation ──────────────────────────────────────────────────────
results = {
    "top1": 0, "top3": 0, "top5": 0,
    "no_chunks": 0, "no_gold_func": 0,
    "total": 0
}

per_repo = {}
score_gaps = []  # gold rank score vs top-1 score

details = []

for iid, inst in instances.items():
    patch      = inst["patch"]
    issue      = inst["problem_statement"]
    gold_funcs = gold_functions_from_patch(patch)
    chunks     = extract_chunks_from_patch(patch)

    results["total"] += 1

    if not chunks:
        results["no_chunks"] += 1
        details.append({"id": iid, "result": "no_chunks", "rank": -1})
        continue

    if not gold_funcs:
        results["no_gold_func"] += 1
        details.append({"id": iid, "result": "no_gold_func", "rank": -1})
        continue

    # score all chunks against the issue
    query_toks  = tokenize(issue)
    chunk_names = [c[0] for c in chunks]
    chunk_docs  = [c[1] for c in chunks]
    scores      = bm25_scores(query_toks, chunk_docs)

    # rank chunks by score (highest first)
    ranked = sorted(zip(scores, chunk_names), reverse=True)
    ranked_names = [name for _, name in ranked]

    # find best rank of any gold function
    best_rank = None
    for gf in gold_funcs:
        if gf in ranked_names:
            rank = ranked_names.index(gf) + 1  # 1-indexed
            if best_rank is None or rank < best_rank:
                best_rank = rank

    if best_rank is None:
        best_rank = len(ranked_names) + 1  # not found

    if best_rank == 1: results["top1"] += 1
    if best_rank <= 3: results["top3"] += 1
    if best_rank <= 5: results["top5"] += 1

    # score gap: how much better is rank-1 vs gold?
    if ranked:
        top_score  = ranked[0][0]
        gold_score = next((s for s, n in zip(scores, chunk_names)
                          if n in gold_funcs), 0)
        score_gaps.append(top_score - gold_score)

    repo = inst["repo"]
    if repo not in per_repo:
        per_repo[repo] = {"total":0,"top1":0,"top3":0,"top5":0}
    per_repo[repo]["total"] += 1
    if best_rank == 1: per_repo[repo]["top1"] += 1
    if best_rank <= 3: per_repo[repo]["top3"] += 1
    if best_rank <= 5: per_repo[repo]["top5"] += 1

    details.append({
        "id": iid, "repo": inst["repo"],
        "gold_funcs": gold_funcs,
        "top3_retrieved": ranked_names[:3],
        "best_rank": best_rank,
        "result": "hit" if best_rank <= 5 else "miss"
    })

# ── PAPER TABLE: BM25 precision@k ─────────────────────────────────────────
valid = results["total"] - results["no_chunks"] - results["no_gold_func"]
print("=" * 60)
print("TABLE 5 — BM25 Oracle Precision@k (300 instances)")
print("=" * 60)
print(f"Total instances         : {results['total']}")
print(f"Evaluable instances     : {valid}")
print(f"No chunk extractable    : {results['no_chunks']}")
print(f"No gold func in header  : {results['no_gold_func']}")
print()
print(f"Precision@1  : {results['top1']:3d} / {valid} = {100*results['top1']/valid:.1f}%")
print(f"Precision@3  : {results['top3']:3d} / {valid} = {100*results['top3']/valid:.1f}%")
print(f"Precision@5  : {results['top5']:3d} / {valid} = {100*results['top5']/valid:.1f}%")

print()
print("=" * 60)
print("TABLE 6 — Score gap: top-ranked vs gold function")
print("=" * 60)
if score_gaps:
    avg_gap = sum(score_gaps) / len(score_gaps)
    pos_gap = sum(1 for g in score_gaps if g > 0)
    zero    = sum(1 for g in score_gaps if g == 0)
    neg_gap = sum(1 for g in score_gaps if g < 0)
    print(f"Avg score gap (top1 - gold)    : {avg_gap:.2f}")
    print(f"Cases where wrong func scores higher : {pos_gap} ({100*pos_gap/len(score_gaps):.1f}%)")
    print(f"Cases where gold IS top-ranked : {neg_gap+zero} ({100*(neg_gap+zero)/len(score_gaps):.1f}%)")

print()
print("=" * 60)
print("TABLE 7 — Per-repo BM25 Precision@5")
print("=" * 60)
print(f"{'Repo':35s} {'N':>4}  {'P@1':>6}  {'P@3':>6}  {'P@5':>6}")
print("-" * 65)
for repo, s in sorted(per_repo.items(), key=lambda x: -x[1]["total"]):
    if s["total"] < 3: continue
    p1 = 100*s["top1"]/s["total"]
    p3 = 100*s["top3"]/s["total"]
    p5 = 100*s["top5"]/s["total"]
    print(f"{repo:35s} {s['total']:>4}  {p1:>5.1f}%  {p3:>5.1f}%  {p5:>5.1f}%")

# ── save for paper ─────────────────────────────────────────────────────────
with open("data/bm25_oracle_results.jsonl", "w") as f:
    for d in details:
        f.write(json.dumps(d) + "\n")

print("\nSaved to data/bm25_oracle_results.jsonl")
print("All analysis complete. Ready to write paper.")
