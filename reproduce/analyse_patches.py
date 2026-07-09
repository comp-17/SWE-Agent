import json, re, math, pathlib
from collections import defaultdict, Counter

# ── load data ──────────────────────────────────────────────────────────────
instances = []
with open("data/swebench_lite.jsonl") as f:
    for line in f:
        instances.append(json.loads(line))
print(f"Loaded {len(instances)} instances\n")

# ── BM25 helpers ───────────────────────────────────────────────────────────
def tokenize(text):
    return re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", text.lower())

def bm25_score(query_tokens, doc_tokens, avgdl, idf, k1=1.5, b=0.75):
    dl = len(doc_tokens)
    freq = Counter(doc_tokens)
    score = 0.0
    for t in query_tokens:
        if t not in idf: continue
        tf = freq.get(t, 0)
        score += idf[t] * (tf*(k1+1)) / (tf + k1*(1 - b + b*dl/avgdl))
    return score

# ── parse gold patch ───────────────────────────────────────────────────────
def parse_patch(patch_text):
    """Extract modified files and function names from a unified diff."""
    files, functions, changed_lines = [], [], []
    current_file = None
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            files.append(current_file)
        # @@ -a,b +c,d @@ def func_name  ← context after @@
        m = re.search(r"@@[^@]+@@\s*(.*)", line)
        if m:
            ctx = m.group(1).strip()
            fn = re.match(r"(?:def|class)\s+(\w+)", ctx)
            if fn:
                functions.append(fn.group(1))
        if line.startswith("+") and not line.startswith("+++"):
            changed_lines.append(line[1:])
    return files, list(set(functions)), changed_lines

# ── main analysis loop ─────────────────────────────────────────────────────
results = []
all_docs = []   # for IDF computation

for inst in instances:
    files, funcs, changed = parse_patch(inst["patch"])
    issue_tokens  = tokenize(inst["problem_statement"])
    patch_tokens  = tokenize(" ".join(changed))
    all_docs.append(patch_tokens)
    results.append({
        "id":       inst["instance_id"],
        "repo":     inst["repo"],
        "files":    files,
        "n_files":  len(files),
        "funcs":    funcs,
        "n_funcs":  len(funcs),
        "issue_tokens":  issue_tokens,
        "patch_tokens":  patch_tokens,
        "patch_lines":   len(changed),
    })

# ── compute IDF over all patches ───────────────────────────────────────────
N = len(all_docs)
df = Counter()
for doc in all_docs:
    for t in set(doc):
        df[t] += 1
idf = {t: math.log((N - df[t] + 0.5) / (df[t] + 0.5) + 1) for t in df}
avgdl = sum(len(d) for d in all_docs) / N

# ── compute BM25 (issue vs patch) for each instance ───────────────────────
for r, doc in zip(results, all_docs):
    r["bm25"] = bm25_score(r["issue_tokens"], doc, avgdl, idf)

# ── PAPER STATS ────────────────────────────────────────────────────────────
print("=" * 55)
print("TABLE 1 — Patch complexity across 300 instances")
print("=" * 55)
file_counts  = [r["n_files"]  for r in results]
func_counts  = [r["n_funcs"]  for r in results]
line_counts  = [r["patch_lines"] for r in results]

def stats(vals, label):
    print(f"{label:30s}  avg={sum(vals)/len(vals):.1f}  "
          f"min={min(vals)}  max={max(vals)}")

stats(file_counts,  "Files changed per instance")
stats(func_counts,  "Functions named in diff")
stats(line_counts,  "Added lines in patch")

print()
print("=" * 55)
print("TABLE 2 — Function visibility in diff header")
print("=" * 55)
no_func  = sum(1 for r in results if r["n_funcs"] == 0)
one_func = sum(1 for r in results if r["n_funcs"] == 1)
multi    = sum(1 for r in results if r["n_funcs"]  > 1)
print(f"No function name in diff header : {no_func:3d} / 300  ({100*no_func/300:.1f}%)")
print(f"Exactly 1 function              : {one_func:3d} / 300  ({100*one_func/300:.1f}%)")
print(f"Multiple functions              : {multi:3d} / 300  ({100*multi/300:.1f}%)")

print()
print("=" * 55)
print("TABLE 3 — BM25 (issue ↔ patch) score distribution")
print("=" * 55)
scores = sorted([r["bm25"] for r in results])
buckets = [(0,1,"0–1 (very low overlap)"),
           (1,5,"1–5 (low)"),
           (5,15,"5–15 (medium)"),
           (15,999,"15+  (high)")]
for lo, hi, label in buckets:
    n = sum(1 for s in scores if lo <= s < hi)
    print(f"{label:35s}: {n:3d} ({100*n/300:.1f}%)")

print()
print("=" * 55)
print("TABLE 4 — Top repos by instance count")
print("=" * 55)
repo_counts = Counter(r["repo"] for r in results)
for repo, cnt in repo_counts.most_common(8):
    print(f"  {repo:40s} {cnt:3d} instances")

# ── save for next script ───────────────────────────────────────────────────
pathlib.Path("data").mkdir(exist_ok=True)
with open("data/patch_analysis.jsonl", "w") as f:
    for r in results:
        f.write(json.dumps({k: v for k, v in r.items()
                            if k not in ("issue_tokens","patch_tokens")}) + "\n")
print("\nSaved to data/patch_analysis.jsonl")
print("Ready for failure taxonomy script.")
