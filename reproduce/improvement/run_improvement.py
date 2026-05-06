#!/usr/bin/env python3
"""Run the BM25-Enhanced SWE-agent on SWE-bench Lite and save results.

Usage (from repo root):
    python reproduce/improvement/run_improvement.py \\
        --model gpt-4-turbo \\
        --output_dir trajectories/bm25_enhanced \\
        [--instances 10]           # run a subset for quick testing

Prerequisites:
    pip install -e ".[dev]"
    export OPENAI_API_KEY=...      # or ANTHROPIC_API_KEY for Claude
    Docker must be running (SWE-bench instances execute in containers).
"""

import argparse
import sys
import yaml
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

from sweagent.agent.agents import DefaultAgentConfig
from sweagent.run.hooks.bm25_context import BM25ContextHook
from sweagent.run.run_batch import RunBatch, RunBatchConfig, run_from_config
from sweagent.run.batch_instances import SWEBenchInstances


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="gpt-4-turbo", help="LiteLLM model string (default: gpt-4-turbo)")
    p.add_argument("--output_dir", type=Path, default=Path("trajectories/bm25_enhanced"),
                   help="Directory to write trajectories and results")
    p.add_argument("--instances", type=int, default=None,
                   help="Limit to first N instances (for quick testing)")
    p.add_argument("--top_k", type=int, default=5,
                   help="Number of BM25-retrieved function chunks to inject (default: 5)")
    p.add_argument("--num_workers", type=int, default=1,
                   help="Parallel workers (default: 1)")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    config_path = Path(__file__).parents[2] / "config" / "bm25_enhanced.yaml"
    with open(config_path) as f:
        data = yaml.safe_load(f)

    agent_data = data["agent"]
    agent_data["model"] = {"name": args.model}
    agent_cfg = DefaultAgentConfig.model_validate(agent_data)

    instances_cfg = SWEBenchInstances(subset="lite", split="test")

    config = RunBatchConfig(
        instances=instances_cfg,
        agent=agent_cfg,
        output_dir=args.output_dir,
        num_workers=args.num_workers,
    )

    runner = RunBatch.from_config(config)

    # Attach BM25 hook before running
    bm25_hook = BM25ContextHook(top_k=args.top_k)
    runner.add_hook(bm25_hook)

    if args.instances:
        runner.instances = runner.instances[: args.instances]

    runner.main()

    print(f"\nRun complete. Results in: {args.output_dir}")
    print(f"To compare against baseline: python reproduce/improvement/analyze_results.py "
          f"--improved_dir {args.output_dir}")


if __name__ == "__main__":
    main()
