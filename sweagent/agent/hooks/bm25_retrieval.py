"""BM25 Retrieval Pre-Pass hook (improvement over the default SWE-agent).

Before the agent sees the instance template, this hook:
1. Lists all Python source files in the repo via the live swerex environment.
2. Ranks them by BM25 score against the issue title + body.
3. Reads the top-K files and formats them as a compact context block.
4. Injects the block into the problem statement's extra_fields under the key
   ``bm25_context``, making it available as ``{{ bm25_context }}`` in the
   instance template.

Hypothesis: providing relevant files up front reduces wasted tool-call steps,
improving resolution rate and lowering average cost.
"""

from __future__ import annotations

import re
import string
from typing import TYPE_CHECKING, Any

from sweagent.agent.hooks.abstract import AbstractAgentHook
from sweagent.utils.log import get_logger

if TYPE_CHECKING:
    from sweagent.agent.agents import DefaultAgent

logger = get_logger("bm25-hook", emoji="🔍")

# Maximum characters to include per file in the context block
_MAX_FILE_CHARS = 2_000
# Number of top files to include
_TOP_K = 3
# Maximum total characters for the bm25_context block
_MAX_CONTEXT_CHARS = 8_000


def _tokenize(text: str) -> list[str]:
    """Lowercase, strip punctuation, split on whitespace."""
    text = text.lower()
    text = text.translate(str.maketrans("", "", string.punctuation))
    return text.split()


def _bm25_scores(query_tokens: list[str], corpus: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """Compute BM25 scores for *query_tokens* against each document in *corpus*."""
    import math

    N = len(corpus)
    avgdl = sum(len(d) for d in corpus) / max(N, 1)

    # Inverse document frequency
    df: dict[str, int] = {}
    for doc in corpus:
        for term in set(doc):
            df[term] = df.get(term, 0) + 1

    scores = []
    for doc in corpus:
        dl = len(doc)
        score = 0.0
        term_freq: dict[str, int] = {}
        for term in doc:
            term_freq[term] = term_freq.get(term, 0) + 1
        for term in query_tokens:
            if term not in df:
                continue
            idf = math.log((N - df[term] + 0.5) / (df[term] + 0.5) + 1)
            tf = term_freq.get(term, 0)
            numerator = tf * (k1 + 1)
            denominator = tf + k1 * (1 - b + b * dl / avgdl)
            score += idf * numerator / denominator
        scores.append(score)
    return scores


class BM25RetrievalHook(AbstractAgentHook):
    """Inject BM25-retrieved file context into the problem statement before the first turn."""

    def __init__(self, top_k: int = _TOP_K, max_file_chars: int = _MAX_FILE_CHARS) -> None:
        self.top_k = top_k
        self.max_file_chars = max_file_chars
        self._agent: DefaultAgent | None = None

    def on_init(self, *, agent: "DefaultAgent") -> None:
        self._agent = agent

    def on_setup_done(self) -> None:
        assert self._agent is not None
        ps = self._agent._problem_statement
        env = self._agent._env

        if ps is None or env is None:
            logger.warning("BM25RetrievalHook: no problem statement or env, skipping.")
            return

        query_text = ps.get_problem_statement()
        if not query_text:
            return

        try:
            context_block = self._build_context(env, query_text)
        except Exception as exc:
            logger.warning("BM25RetrievalHook: failed to build context: %s", exc)
            context_block = ""

        # Inject into extra_fields so {{ bm25_context }} is available in the template
        if hasattr(ps, "extra_fields"):
            ps.extra_fields["bm25_context"] = context_block
        else:
            logger.warning("BM25RetrievalHook: problem statement has no extra_fields, skipping.")

    def _build_context(self, env: Any, query: str) -> str:
        """List repo Python files, rank by BM25, return formatted top-K block."""
        # 1. List .py files (limit to avoid huge repos)
        result = env.communicate(
            "find . -name '*.py' -not -path './.git/*' -not -path '*/test*' "
            "-not -path '*/tests*' | head -200"
        )
        file_paths = [line.strip() for line in result.strip().splitlines() if line.strip()]

        if not file_paths:
            logger.debug("BM25RetrievalHook: no Python files found.")
            return ""

        # 2. Read file contents (batched via one bash call per file)
        contents: list[str] = []
        valid_paths: list[str] = []
        for path in file_paths:
            try:
                # read first 300 lines to keep it manageable
                content = env.communicate(f"head -300 {path} 2>/dev/null || true")
                if content.strip():
                    contents.append(content)
                    valid_paths.append(path)
            except Exception:
                continue

        if not valid_paths:
            return ""

        # 3. BM25 ranking
        query_tokens = _tokenize(query)
        corpus = [_tokenize(c) for c in contents]
        scores = _bm25_scores(query_tokens, corpus)

        ranked = sorted(zip(scores, valid_paths, contents), key=lambda x: x[0], reverse=True)
        top = ranked[: self.top_k]

        # 4. Format context block
        lines = ["Possibly relevant files identified by BM25 retrieval (read before exploring):"]
        total_chars = 0
        for score, path, content in top:
            if total_chars >= _MAX_CONTEXT_CHARS:
                break
            snippet = content[: self.max_file_chars]
            if len(content) > self.max_file_chars:
                snippet += "\n... (truncated)"
            block = f"\n--- {path} (score={score:.2f}) ---\n{snippet}"
            lines.append(block)
            total_chars += len(block)

        return "\n".join(lines)
