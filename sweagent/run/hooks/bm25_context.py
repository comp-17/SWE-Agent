"""BM25 Function-Level Context Injection RunHook (PhD improvement over baseline SWE-agent).

Improvement over file-level BM25:
  - Chunks each Python file by function/class using the AST instead of using
    raw file content as a single document.
  - Scores each function/class independently so a single relevant method in a
    large file is surfaced rather than the whole file.
  - Injects the top-K function snippets with file path, name, and line range,
    giving the agent precise, low-noise starting context.

Hypothesis: function-level retrieval targets wrong-file/wrong-location failures
(~15% of SWE-bench failures) with higher precision than file-level retrieval,
reducing wasted exploration turns and improving resolution rate.
"""

from __future__ import annotations

import ast
import math
import string
from typing import Any

from sweagent.agent.problem_statement import ProblemStatement, ProblemStatementConfig
from sweagent.environment.swe_env import SWEEnv
from sweagent.run.hooks.abstract import RunHook
from sweagent.utils.log import get_logger

logger = get_logger("bm25-ctx", emoji="🔍")

_TOP_K = 5
_MAX_CHUNK_CHARS = 1_500
_MAX_CONTEXT_CHARS = 8_000


# ── Tokenizer ─────────────────────────────────────────────────────────────────

def _tokenize(text: str) -> list[str]:
    text = text.lower().translate(str.maketrans("", "", string.punctuation))
    return text.split()


# ── BM25 ──────────────────────────────────────────────────────────────────────

def _bm25_scores(
    query_tokens: list[str],
    corpus: list[list[str]],
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    N = len(corpus)
    if N == 0:
        return []
    avgdl = sum(len(d) for d in corpus) / N
    df: dict[str, int] = {}
    for doc in corpus:
        for term in set(doc):
            df[term] = df.get(term, 0) + 1

    scores: list[float] = []
    for doc in corpus:
        dl = len(doc)
        tf_map: dict[str, int] = {}
        for term in doc:
            tf_map[term] = tf_map.get(term, 0) + 1
        score = 0.0
        for term in query_tokens:
            if term not in df:
                continue
            idf = math.log((N - df[term] + 0.5) / (df[term] + 0.5) + 1)
            tf = tf_map.get(term, 0)
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))
        scores.append(score)
    return scores


# ── AST function/class chunker ────────────────────────────────────────────────

def _extract_chunks(source: str, filepath: str) -> list[dict[str, Any]]:
    """Split a Python source file into function/class chunks via AST.

    Falls back to a single whole-file chunk for non-Python or unparseable files.
    """
    lines = source.splitlines()
    chunks: list[dict[str, Any]] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        chunks.append({
            "path": filepath, "name": filepath, "kind": "module",
            "start": 1, "end": len(lines), "text": source, "docstring": "",
        })
        return chunks

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if not (hasattr(node, "lineno") and hasattr(node, "end_lineno")):
            continue
        start = node.lineno - 1
        end = node.end_lineno
        chunk_text = "\n".join(lines[start:end])
        kind = "class" if isinstance(node, ast.ClassDef) else "function"
        docstring = ast.get_docstring(node) or ""
        chunks.append({
            "path": filepath, "name": node.name, "kind": kind,
            "start": node.lineno, "end": node.end_lineno,
            "text": chunk_text, "docstring": docstring,
        })

    if not chunks:
        chunks.append({
            "path": filepath, "name": filepath, "kind": "module",
            "start": 1, "end": len(lines), "text": source, "docstring": "",
        })
    return chunks


# ── RunHook ───────────────────────────────────────────────────────────────────

class BM25ContextHook(RunHook):
    """Inject BM25 function-level retrieved context before each agent instance starts."""

    def __init__(self, top_k: int = _TOP_K, max_chunk_chars: int = _MAX_CHUNK_CHARS) -> None:
        self.top_k = top_k
        self.max_chunk_chars = max_chunk_chars

    def on_instance_start(
        self,
        *,
        index: int,
        env: SWEEnv,
        problem_statement: ProblemStatement | ProblemStatementConfig,
    ) -> None:
        query = (
            problem_statement.get_problem_statement()
            if hasattr(problem_statement, "get_problem_statement")
            else str(problem_statement)
        )
        if not query:
            return

        try:
            context = self._build_context(env, query)
        except Exception as exc:
            logger.warning("BM25ContextHook failed (non-fatal): %s", exc)
            context = ""

        if hasattr(problem_statement, "extra_fields"):
            problem_statement.extra_fields["bm25_context"] = context
        else:
            logger.warning("BM25ContextHook: problem_statement has no extra_fields, skipping.")

    def _build_context(self, env: SWEEnv, query: str) -> str:
        query_tokens = _tokenize(query)
        if not query_tokens:
            return ""

        # 1. List Python source files (exclude tests)
        raw = env.communicate(
            "find . -name '*.py' "
            "-not -path './.git/*' "
            "-not -path '*/tests/*' "
            "-not -path '*/test/*' "
            "-not -name 'test_*.py' "
            "-not -name '*_test.py' "
            "| head -200"
        )
        paths = [p.strip() for p in raw.strip().splitlines() if p.strip()]
        if not paths:
            return ""

        # 2. Read each file and extract function/class chunks via AST
        all_chunks: list[dict[str, Any]] = []
        for fpath in paths:
            source = env.communicate(f"cat {fpath} 2>/dev/null")
            if source.strip():
                all_chunks.extend(_extract_chunks(source, fpath))

        if not all_chunks:
            return ""

        # 3. Score every chunk with BM25 (text + docstring as the document)
        corpus = [_tokenize(c["text"] + " " + c["docstring"]) for c in all_chunks]
        scores = _bm25_scores(query_tokens, corpus)

        # 4. Pick top-K unique chunks (deduplicated by path::name)
        ranked = sorted(zip(scores, all_chunks), reverse=True, key=lambda x: x[0])
        seen: set[str] = set()
        top: list[tuple[float, dict[str, Any]]] = []
        for score, chunk in ranked:
            if score <= 0:
                break
            key = f"{chunk['path']}::{chunk['name']}"
            if key not in seen:
                seen.add(key)
                top.append((score, chunk))
            if len(top) >= self.top_k:
                break

        if not top:
            return ""

        # 5. Format the context block
        parts: list[str] = ["Possibly relevant functions/classes (BM25 function-level retrieval):"]
        total = 0
        for score, chunk in top:
            snippet = chunk["text"]
            if len(snippet) > self.max_chunk_chars:
                snippet = snippet[: self.max_chunk_chars] + "\n# ... (truncated)"
            header = (
                f"\n--- {chunk['path']} :: {chunk['name']} "
                f"({chunk['kind']}, lines {chunk['start']}–{chunk['end']}, score={score:.2f}) ---"
            )
            block = f"{header}\n{snippet}"
            if total + len(block) > _MAX_CONTEXT_CHARS:
                break
            parts.append(block)
            total += len(block)

        return "\n".join(parts)
