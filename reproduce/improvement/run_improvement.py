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
from swerex.deployment.docker import DockerDeploymentConfig


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="claude-3-5-sonnet-20241022",
                   help="LiteLLM model string (default: claude-3-5-sonnet-20241022)")
    p.add_argument("--output_dir", type=Path, default=Path("trajectories/bm25_enhanced"),
                   help="Directory to write trajectories and results")
    p.add_argument("--instances", type=int, default=None,
                   help="Limit to first N instances (for quick testing)")
    p.add_argument("--top_k", type=int, default=5,
                   help="Number of BM25-retrieved function chunks to inject (default: 5)")
    p.add_argument("--num_workers", type=int, default=1,
                   help="Parallel workers (default: 1)")
    p.add_argument("--sif_cache_dir", type=Path, default=Path("/scratch/fpb170/sif-cache"),
                   help="Directory to cache Singularity SIF images")
    p.add_argument("--swerex_dir", type=Path, default=Path("/scratch/fpb170/swerex-py311"),
                   help="Directory with swe-rex installed for Python 3.11")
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

    # Use a dummy DockerDeploymentConfig for SWEBenchInstances validation;
    # the actual deployment is replaced per-instance below with Singularity.
    dummy_deployment = DockerDeploymentConfig(image="python:3.11")
    instances_cfg = SWEBenchInstances(subset="lite", split="test", deployment=dummy_deployment)

    config = RunBatchConfig(
        instances=instances_cfg,
        agent=agent_cfg,
        output_dir=args.output_dir,
        num_workers=args.num_workers,
    )

    runner = RunBatch.from_config(config)

    # Truncate instance list before replacing deployments
    if args.instances:
        runner.instances = runner.instances[: args.instances]

    # Replace each instance's Docker deployment with Singularity.
    # The image was already set per-instance by SWEBenchInstances.
    for instance in runner.instances:
        docker_image = instance.env.deployment.image  # type: ignore[attr-defined]
        singularity_cfg = SingularityDeploymentConfig(
            image=docker_image,
            sif_cache_dir=args.sif_cache_dir,
            swerex_dir=args.swerex_dir,
        )
        object.__setattr__(instance.env, "deployment", singularity_cfg)

    # Attach BM25 hook
    bm25_hook = BM25ContextHook(top_k=args.top_k)
    runner.add_hook(bm25_hook)

    runner.main()

    print(f"\nRun complete. Results in: {args.output_dir}")
    print(f"To compare against baseline: python reproduce/improvement/analyze_results.py "
          f"--improved_dir {args.output_dir}")


if __name__ == "__main__":
    main()
