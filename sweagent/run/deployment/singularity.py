"""Singularity deployment for SWE-agent on HPC clusters.

Singularity is used instead of Docker/Podman on HPC systems that lack
support for rootless container namespaces (pivot_root restriction).

Design:
  1. Docker images are pulled once to SIF files in sif_cache_dir.
  2. swe-rex is pre-installed for Python 3.11 in swerex_dir and bind-mounted
     into each container at /swerex.
  3. Each instance starts a swerex-remote server bound to a free host port;
     Singularity shares the host network so no port-mapping is needed.
  4. The agent connects via RemoteRuntime to localhost:PORT.

SingularityDeploymentConfig subclasses DockerDeploymentConfig so that
Pydantic's discriminated-union serializer (which knows about Docker configs)
can serialize it without crashing during run_batch replay-config writes.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from pydantic import ConfigDict
from swerex.deployment.abstract import AbstractDeployment
from swerex.deployment.config import DockerDeploymentConfig
from swerex.deployment.hooks.abstract import CombinedDeploymentHook, DeploymentHook
from swerex.exceptions import DeploymentNotStartedError
from swerex.runtime.abstract import IsAliveResponse
from swerex.runtime.remote import RemoteRuntime, RemoteRuntimeConfig
from swerex.utils.free_port import find_free_port

from sweagent.utils.log import get_logger

_ALIVE_TIMEOUT = 0.4
_POLL_INTERVAL = 0.5


async def _wait_until_alive(is_alive_fn, *, timeout: float = 240.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = await is_alive_fn(timeout=_ALIVE_TIMEOUT)
            if result:
                return
        except Exception:
            pass
        await asyncio.sleep(_POLL_INTERVAL)
    raise TimeoutError(f"Singularity runtime did not start within {timeout}s")


class SingularityDeploymentConfig(DockerDeploymentConfig):
    """Pydantic config for Singularity-based deployment on HPC clusters.

    Subclasses DockerDeploymentConfig so it is serializable by the existing
    Pydantic discriminated-union machinery (type='docker').  get_deployment()
    is overridden to return SingularityDeployment instead of DockerDeployment.
    """

    model_config = ConfigDict(extra="allow")

    sif_cache_dir: str = "/work/fpb170/sif-cache"
    swerex_dir: str = "/work/fpb170/swerex-py311"
    startup_timeout: float = 600.0

    def get_deployment(self) -> "SingularityDeployment":
        return SingularityDeployment(config=self)


class SingularityDeployment(AbstractDeployment):
    def __init__(self, *, config: SingularityDeploymentConfig, logger=None) -> None:
        self._config = config
        self._runtime: RemoteRuntime | None = None
        self._process: subprocess.Popen | None = None
        self._fake_root: Path | None = None
        self.logger = logger or get_logger("rex-singularity")
        self._hooks = CombinedDeploymentHook()

    def add_hook(self, hook: DeploymentHook) -> None:
        self._hooks.add_hook(hook)

    def _image_to_sif(self) -> Path:
        safe = re.sub(r"[:/]", "_", self._config.image)
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", safe)
        return Path(self._config.sif_cache_dir) / f"{safe}.sif"

    def _pull_if_needed(self) -> Path:
        Path(self._config.sif_cache_dir).mkdir(parents=True, exist_ok=True)
        sif = self._image_to_sif()
        if sif.exists():
            self.logger.info("Using cached SIF: %s", sif)
            return sif
        self.logger.info("Pulling %r → %s", self._config.image, sif)
        subprocess.check_call(
            ["singularity", "pull", "--force", str(sif), f"docker://{self._config.image}"]
        )
        return sif

    async def start(self) -> None:
        sif = self._pull_if_needed()

        if self._config.port is None:
            self._config.port = find_free_port()
        port = self._config.port
        token = str(uuid.uuid4())
        swerex_dir = self._config.swerex_dir

        # Write a minimal gitconfig that marks all directories as safe.
        # Singularity runs as the host user but /testbed is owned by root in
        # the Docker image, so git refuses to run without this override.
        # GIT_CONFIG_GLOBAL is exported so all bash sessions inherit it.
        server_cmd = (
            # Write a gitconfig that marks all dirs as safe (Singularity runs
            # as host user but /testbed is owned by root in the image).
            f"mkdir -p /tmp/gitcfg && "
            f"printf '[safe]\\n\\tdirectory = *\\n' > /tmp/gitcfg/config && "
            f"export GIT_CONFIG_GLOBAL=/tmp/gitcfg/config && "
            # Re-own any .git files not writable by others so git can update
            # refs and index (overlay copy-up preserves root ownership otherwise).
            f"find /testbed/.git -type f ! -perm -o+w -exec sh -c "
            f"'tmp=$(mktemp); cp \"$1\" \"$tmp\" && rm -f \"$1\" && mv \"$tmp\" \"$1\"' _ {{}} \\; 2>/dev/null; "
            f"PYTHONPATH=/swerex python3 -c \""
            f"import sys; "
            f"sys.argv=['swerex-remote', '--auth-token', '{token}', '--port', '{port}', '--host', '0.0.0.0']; "
            f"from swerex.server import main; main()\""
        )
        # tools.py uploads agent tools to /root/tools (hardcoded).
        # /root is drwx------ in the image so we bind-mount a per-instance
        # tmpdir there so fpb170 can write to it.
        self._fake_root = Path(tempfile.mkdtemp(prefix=f"swe-root-{port}-"))
        cmd = [
            "singularity", "exec",
            "--writable-tmpfs",
            f"--bind={swerex_dir}:/swerex",
            f"--bind={self._fake_root}:/root",
            str(sif),
            "/bin/sh", "-c", server_cmd,
        ]
        self.logger.info("Starting Singularity container on port %d", port)
        self._process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._runtime = RemoteRuntime.from_config(
            RemoteRuntimeConfig(port=port, auth_token=token, timeout=_ALIVE_TIMEOUT)
        )
        await _wait_until_alive(self.is_alive, timeout=self._config.startup_timeout)
        self.logger.info("Singularity runtime ready on port %d", port)

    async def stop(self) -> None:
        if self._runtime is not None:
            try:
                await self._runtime.close()
            except Exception:
                pass
            self._runtime = None
        if self._process is not None:
            self._process.kill()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            self._process = None
        if self._fake_root is not None:
            shutil.rmtree(self._fake_root, ignore_errors=True)
            self._fake_root = None

    async def is_alive(self, *, timeout: float | None = None) -> IsAliveResponse:
        if self._runtime is None:
            raise RuntimeError("Runtime not started")
        if self._process is not None and self._process.poll() is not None:
            out = self._process.stdout.read().decode() if self._process.stdout else ""
            err = self._process.stderr.read().decode() if self._process.stderr else ""
            raise RuntimeError(f"Singularity process exited.\nstdout:\n{out}\nstderr:\n{err}")
        return await self._runtime.is_alive(timeout=timeout)

    @property
    def runtime(self) -> RemoteRuntime:
        if self._runtime is None:
            raise DeploymentNotStartedError()
        return self._runtime
