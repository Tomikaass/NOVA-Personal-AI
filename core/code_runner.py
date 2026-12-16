"""Run short Python exercises in a constrained Docker container.

The runner deliberately does not mount host files, expose environment variables,
or enable networking inside the container. The Python image must already exist
locally; this module never pulls images automatically.
"""
from __future__ import annotations

import os
import json
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


DEFAULT_IMAGE = "python:3.12-slim"
DEFAULT_TIMEOUT_SECONDS = 10
DEFAULT_MEMORY = "256m"
DEFAULT_CPU_LIMIT = "1"
DEFAULT_PIDS_LIMIT = 64
DEFAULT_MAX_OUTPUT_BYTES = 64 * 1024

# The source is delivered over stdin as a length-prefixed byte sequence.
# The remaining stdin bytes become the user's input() stream.
_STDIN_BOOTSTRAP = (
    "import io, sys\n"
    "_stream = sys.stdin.buffer\n"
    "_header = _stream.readline()\n"
    "_size = int(_header.strip())\n"
    "_source = _stream.read(_size)\n"
    "_user_input = _stream.read()\n"
    "sys.stdin = io.TextIOWrapper(io.BytesIO(_user_input), encoding='utf-8')\n"
    "_namespace = {'__name__': '__main__', '__file__': '<nova-user-code>'}\n"
    "exec(compile(_source, '<nova-user-code>', 'exec'), _namespace, _namespace)\n"
)


class DockerRunnerError(RuntimeError):
    """Raised when Docker or the required local image is unavailable."""


@dataclass(frozen=True)
class ExecutionResult:
    """Result of one isolated Python execution."""

    returncode: Optional[int]
    output: str
    duration_seconds: float
    timed_out: bool = False
    output_limited: bool = False

    @property
    def succeeded(self) -> bool:
        return (
            self.returncode == 0
            and not self.timed_out
            and not self.output_limited
        )


class DockerCodeRunner:
    """Execute Python source in a resource-limited, network-disabled container."""

    def __init__(
        self,
        docker_executable: str | None = None,
        image: str = DEFAULT_IMAGE,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        memory: str = DEFAULT_MEMORY,
        cpus: str = DEFAULT_CPU_LIMIT,
        pids_limit: int = DEFAULT_PIDS_LIMIT,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        if not image or image.startswith("-"):
            raise ValueError("Docker image pavadinimas netinkamas.")
        if timeout_seconds < 1 or timeout_seconds > 120:
            raise ValueError("Vykdymo laikas turi būti nuo 1 iki 120 sekundžių.")
        if pids_limit < 1 or pids_limit > 256:
            raise ValueError("pids_limit turi būti nuo 1 iki 256.")
        if max_output_bytes < 1024 or max_output_bytes > 1024 * 1024:
            raise ValueError("max_output_bytes turi būti nuo 1 KB iki 1 MB.")

        self.docker = self._resolve_docker(docker_executable)
        self.image = image
        self.timeout_seconds = timeout_seconds
        self.memory = memory
        self.cpus = cpus
        self.pids_limit = pids_limit
        self.max_output_bytes = max_output_bytes

    @staticmethod
    def _resolve_docker(configured: str | None = None) -> str:
        if configured:
            found = shutil.which(configured)
            candidate = found or configured
            if Path(candidate).is_file():
                return str(Path(candidate).resolve())
            raise DockerRunnerError(f"Docker vykdomasis failas nerastas: {configured}")

        found = shutil.which("docker")
        if found:
            return found

        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            candidate = (
                Path(local_app_data)
                / "Programs"
                / "DockerDesktop"
                / "resources"
                / "bin"
                / "docker.exe"
            )
            if candidate.is_file():
                return str(candidate)

        raise DockerRunnerError(
            "Docker CLI nerastas. Įdiek Docker Desktop arba įtrauk docker.exe į PATH."
        )

    @staticmethod
    def _validate_code(source_code: str, stdin_data: str) -> bytes:
        if not isinstance(source_code, str) or not source_code.strip():
            raise ValueError("Python kodas negali būti tuščias.")
        if not isinstance(stdin_data, str):
            raise ValueError("stdin_data turi būti tekstas.")
        code_bytes = source_code.encode("utf-8")
        input_bytes = stdin_data.encode("utf-8")
        if len(code_bytes) > 128 * 1024:
            raise ValueError("Python kodo dydis viršija 128 KB limitą.")
        if len(input_bytes) > 32 * 1024:
            raise ValueError("Programos įvesties dydis viršija 32 KB limitą.")
        return str(len(code_bytes)).encode("ascii") + b"\n" + code_bytes + input_bytes

    def _build_command(self, cidfile: str) -> list[str]:
        """Build a Docker command with no host mounts or inherited env vars."""
        return [
            self.docker,
            "run",
            "--rm",
            "--interactive",
            "--cidfile",
            cidfile,
            "--pull=never",
            "--network",
            "none",
            "--memory",
            self.memory,
            "--memory-swap",
            self.memory,
            "--cpus",
            self.cpus,
            "--pids-limit",
            str(self.pids_limit),
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--user",
            "65534:65534",
            "--workdir",
            "/tmp",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,nodev,size=16m,uid=65534,gid=65534,mode=700",
            "--ulimit",
            "nofile=64:64",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--entrypoint",
            "python",
            self.image,
            "-I",
            "-S",
            "-B",
            "-c",
            _STDIN_BOOTSTRAP,
        ]

    def check_ready(self) -> None:
        """Verify the Docker daemon and image are available without pulling."""
        try:
            version = subprocess.run(
                [self.docker, "version", "--format", "{{.Server.Version}}"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DockerRunnerError(f"Nepavyko patikrinti Docker Engine: {exc}") from exc

        if version.returncode != 0 or not version.stdout.strip():
            detail = (version.stderr or version.stdout).strip()
            raise DockerRunnerError(
                "Docker Engine nepasiekiamas. Paleisk Docker Desktop. " + detail
            )

        try:
            image = subprocess.run(
                [self.docker, "image", "inspect", self.image],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DockerRunnerError(f"Nepavyko patikrinti Docker atvaizdo: {exc}") from exc

        if image.returncode != 0:
            raise DockerRunnerError(
                f"Docker atvaizdas '{self.image}' nerastas lokaliai. "
                f"Atskirai atsisiųsk jį komanda: docker pull {self.image}"
            )

    def _read_container_id(self, cidfile: str, wait_seconds: float = 0.0) -> str:
        deadline = time.monotonic() + wait_seconds
        while True:
            try:
                container_id = Path(cidfile).read_text(encoding="ascii").strip()
                if container_id:
                    return container_id
            except (OSError, UnicodeError):
                pass
            if time.monotonic() >= deadline:
                return ""
            time.sleep(0.1)

    def _stop_container(self, cidfile: str) -> None:
        container_id = self._read_container_id(cidfile, wait_seconds=1.0)
        if not container_id:
            return
        for action in ("kill", "rm"):
            try:
                subprocess.run(
                    [self.docker, action, "--force", container_id]
                    if action == "rm"
                    else [self.docker, action, container_id],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass

    def run_python_tests(self, solution_code: str, test_code: str) -> ExecutionResult:
        """Run candidate code and a separate trusted test harness in Docker.

        Candidate code receives a small builtins dictionary and a private
        globals namespace. Tests run afterwards in a different namespace.
        This is defense-in-depth for educational exercises, not a replacement
        for the Docker OS-level isolation boundary.
        """
        if not isinstance(solution_code, str) or not solution_code.strip():
            raise ValueError("Python sprendimas negali būti tuščias.")
        if not isinstance(test_code, str) or not test_code.strip():
            raise ValueError("Patikimų testų kodas negali būti tuščias.")
        if len(solution_code.encode("utf-8")) > 32 * 1024:
            raise ValueError("Python sprendimas viršija 32 KB limitą.")
        if len(test_code.encode("utf-8")) > 32 * 1024:
            raise ValueError("Python testų kodas viršija 32 KB limitą.")

        # Escape both code strings as literals; source is never interpolated as syntax.
        solution_literal = json.dumps(solution_code, ensure_ascii=True)
        tests_literal = json.dumps(test_code, ensure_ascii=True)
        harness_lines = [
            f"_solution_source = {solution_literal}",
            f"_tests_source = {tests_literal}",
            "_safe_builtins = {",
            "    'len': len, 'range': range, 'sum': sum, 'min': min, 'max': max,",
            "    'abs': abs, 'sorted': sorted, 'enumerate': enumerate, 'zip': zip,",
            "    'all': all, 'any': any, 'bool': bool, 'int': int, 'float': float,",
            "    'str': str, 'list': list, 'tuple': tuple, 'set': set, 'callable': callable, 'print': print,",
            "}",
            "_solution_globals = {'__builtins__': _safe_builtins, '__name__': 'nova_solution'}",
            "exec(compile(_solution_source, '<nova-solution>', 'exec'), _solution_globals, _solution_globals)",
            "_test_globals = {'__builtins__': _safe_builtins, '__name__': 'nova_trusted_tests', 'solution': _solution_globals}",
            "exec(compile(_tests_source, '<nova-trusted-tests>', 'exec'), _test_globals, _test_globals)",
        ]
        return self.run_python("\n".join(harness_lines))

    def run_python(self, source_code: str, stdin_data: str = "") -> ExecutionResult:
        """Run code without host mounts, network, or write access to the image.

        This is a constrained execution helper, not a guarantee against Docker,
        kernel, or container-runtime vulnerabilities. Do not use it for hostile
        exploit samples or highly sensitive workloads.
        """
        payload = self._validate_code(source_code, stdin_data)
        self.check_ready()

        # Docker requires the cidfile path not to exist before `docker run`.
        handle = tempfile.NamedTemporaryFile(prefix="nova-container-", suffix=".cid", delete=False)
        cidfile = handle.name
        handle.close()
        os.unlink(cidfile)

        command = self._build_command(cidfile)
        started = time.monotonic()
        output_buffer = bytearray()
        output_limit_hit = threading.Event()
        reader_error: list[BaseException] = []

        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=0,
            )
        except OSError as exc:
            try:
                os.unlink(cidfile)
            except OSError:
                pass
            raise DockerRunnerError(f"Nepavyko paleisti Docker konteinerio: {exc}") from exc

        def write_input() -> None:
            try:
                assert process.stdin is not None
                process.stdin.write(payload)
                process.stdin.close()
            except (BrokenPipeError, OSError):
                pass

        def read_output() -> None:
            try:
                assert process.stdout is not None
                while True:
                    chunk = process.stdout.read(8192)
                    if not chunk:
                        break
                    remaining = self.max_output_bytes - len(output_buffer)
                    if remaining > 0:
                        output_buffer.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        output_limit_hit.set()
                        break
            except BaseException as exc:  # surfaced after the process is cleaned up
                reader_error.append(exc)

        writer = threading.Thread(target=write_input, name="nova-docker-stdin", daemon=True)
        reader = threading.Thread(target=read_output, name="nova-docker-stdout", daemon=True)
        writer.start()
        reader.start()

        timed_out = False
        try:
            deadline = started + self.timeout_seconds
            while process.poll() is None:
                if output_limit_hit.is_set():
                    self._stop_container(cidfile)
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    self._stop_container(cidfile)
                    break
                time.sleep(0.05)

            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        finally:
            writer.join(timeout=2)
            reader.join(timeout=2)
            if process.poll() is None:
                process.kill()
                process.wait(timeout=2)
            if process.stdin:
                try:
                    process.stdin.close()
                except OSError:
                    pass
            if process.stdout:
                try:
                    process.stdout.close()
                except OSError:
                    pass
            try:
                os.unlink(cidfile)
            except OSError:
                pass

        output = bytes(output_buffer).decode("utf-8", errors="replace")
        if output_limit_hit.is_set():
            output += "\n[NOVA: išvestis sustabdyta, nes viršijo nustatytą dydžio limitą.]"
        if timed_out:
            output += "\n[NOVA: programa sustabdyta, nes viršijo vykdymo laiko limitą.]"

        return ExecutionResult(
            returncode=process.returncode,
            output=output,
            duration_seconds=round(time.monotonic() - started, 3),
            timed_out=timed_out,
            output_limited=output_limit_hit.is_set(),
        )
