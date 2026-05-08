#!/usr/bin/env python3
"""Run the BM25-Enhanced SWE-agent on SWE-bench Lite and save results.

Usage (from repo root):
    python reproduce/improvement/run_improvement.py \\
        --model claude-3-5-sonnet-20241022 \\
        --output_dir trajectories/bm25_enhanced \\
        [--instances 5]            # run a subset for quick testing

Prerequisites:
    pip install -e ".[dev]"
    export ANTHROPIC_API_KEY=...   # or OPENAI_API_KEY
    Singularity must be available (used instead of Docker/Podman on HPC).
    One-time setup: swe-rex must be pre-installed for Python 3.11:
        mkdir -p /scratch/$USER/swerex-py311
        singularity exec --writable-tmpfs \\
            --bind /scratch/$USER/swerex-py311:/swerex-target \\
            docker://python:3.11-slim \\
            pip3 install swe-rex --target /swerex-target -q
"""

import argparse
import sys
import yaml
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

from sweagent.agent.agents import DefaultAgentConfig
from sweagent.run.deployment.singularity import SingularityDeploymentConfig
from sweagent.run.hooks.bm25_context import BM25ContextHook
from sweagent.run.run_batch import RunBatch, RunBatchConfig
from sweagent.run.batch_instances import SWEBenchInstances


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="anthropic/claude-sonnet-4-6",
                   help="LiteLLM model string (default: claude-3-5-sonnet-20241022)")
    p.add_argument("--output_dir", type=Path, default=Path("trajectories/bm25_enhanced"),
                   help="Directory to write trajectories and results")
    p.add_argument("--instances", type=int, default=None,
                   help="Limit to first N instances (for quick testing)")
    p.add_argument("--top_k", type=int, default=5,
                   help="Number of BM25-retrieved function chunks to inject (default: 5)")
    p.add_argument("--num_workers", type=int, default=1,
                   help="Parallel workers (default: 1)")
    p.add_argument("--sif_cache_dir", type=Path, default=Path("/work/fpb170/sif-cache"),
                   help="Directory to cache Singularity SIF images (shared across nodes)")
    p.add_argument("--swerex_dir", type=Path, default=Path("/work/fpb170/swerex-py311"),
                   help="Directory with swe-rex installed for Python 3.11 (shared across nodes)")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    config_path = Path(__file__).parents[2] / "config" / "bm25_enhanced.yaml"
    with open(config_path) as f:
        data = yaml.safe_load(f)

    agent_data = data["agent"]
    if "model" not in agent_data:
        agent_data["model"] = {}
    agent_data["model"]["name"] = args.model
    agent_cfg = DefaultAgentConfig.model_validate(agent_data)

    # SingularityDeploymentConfig is a Pydantic subclass of DockerDeploymentConfig,
    # so SWEBenchInstances accepts it and the replay-config serializer handles it.
    # SWEBenchInstances will overwrite .image per-instance with the correct SIF image.
    singularity_deployment = SingularityDeploymentConfig(
        image="python:3.11",
        sif_cache_dir=str(args.sif_cache_dir),
        swerex_dir=str(args.swerex_dir),
    )
    instances_cfg = SWEBenchInstances(subset="lite", split="test", deployment=singularity_deployment)

    config = RunBatchConfig(
        instances=instances_cfg,
        agent=agent_cfg,
        output_dir=args.output_dir,
        num_workers=args.num_workers,
    )

    runner = RunBatch.from_config(config)

    if args.instances:
        runner.instances = runner.instances[: args.instances]

    # Attach BM25 hook
    bm25_hook = BM25ContextHook(top_k=args.top_k)
    runner.add_hook(bm25_hook)

    runner.main()

    print(f"\nRun complete. Results in: {args.output_dir}")
    print(f"To compare against baseline: python reproduce/improvement/analyze_results.py "
          f"--improved_dir {args.output_dir}")


if __name__ == "__main__":
    main()
