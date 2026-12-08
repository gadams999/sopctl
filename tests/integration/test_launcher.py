"""Integration tests for the POSIX-sh launcher (T020, FR-003 and FR-004).

The launcher has two pieces, described in
``specs/001-soperator-platform-mvp/contracts/launcher.md``:

* ``launcher/sopctl`` — the shim installed on the host (T029): runtime detection,
  workspace walk-up, mounts, environment forwarding, user mapping, exit-code passthrough.
* ``launcher/install.sh`` — the one-command installer (T030): requirement checks, native
  ``./build.sh image``, writing the shim to ``~/.local/bin``.

Nothing here touches a real container runtime: both are driven through fakes on a sandboxed
``PATH`` that print their argv, one argument per line, so the assertions are about the command
line the shim actually builds.

``launcher/sopctl`` and ``launcher/install.sh`` are implemented by later tasks, so each half of
this module is skipped while its script is missing and starts running as soon as it lands (the
``skipif`` guards are evaluated at collection time).
"""

from __future__ import annotations

import os
import pty
import shutil
import subprocess
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SHIM = REPO_ROOT / "launcher" / "sopctl"
INSTALLER = REPO_ROOT / "launcher" / "install.sh"

_PYPROJECT = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
VERSION = _PYPROJECT["project"]["version"]
IMAGE_REF = f"localhost/sopctl:{VERSION}"

needs_shim = pytest.mark.skipif(
    not SHIM.is_file(), reason="launcher/sopctl is not implemented yet (T029)"
)
needs_installer = pytest.mark.skipif(
    not INSTALLER.is_file(), reason="launcher/install.sh is not implemented yet (T030)"
)

# The fakes run with *only* this PATH, so a host that has a real podman/docker/git installed
# cannot change which runtime the shim picks, and "no git found" stays expressible.
CORE_TOOLS = (
    "awk",
    "bash",
    "basename",
    "cat",
    "chmod",
    "command",
    "cp",
    "cut",
    "date",
    "diff",
    "dirname",
    "env",
    "find",
    "grep",
    "head",
    "id",
    "ln",
    "ls",
    "mkdir",
    "mktemp",
    "mv",
    "printf",
    "pwd",
    "readlink",
    "realpath",
    "rm",
    "rmdir",
    "sed",
    "sh",
    "sort",
    "stat",
    "tail",
    "tee",
    "touch",
    "tr",
    "uname",
    "wc",
    "which",
)

_RUNTIME_FAKE = """
for arg in "$@"; do
    printf '%s\\n' "$arg"
done
exit "${SOPCTL_FAKE_RUNTIME_EXIT:-0}"
"""


def _fake(bin_dir: Path, name: str, body: str, log: Path | None = None) -> Path:
    """Write an executable fake for ``name`` into ``bin_dir``; ``log`` records ``$*``."""
    lines = ["#!/bin/sh", f"# Fake {name} used by tests/integration/test_launcher.py."]
    if log is not None:
        lines.append(f'printf "%s\\n" "{name} $*" >> "{log}"')
    lines.append(body)
    path = bin_dir / name
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o755)
    return path


def _sandbox(tmp_path: Path, *, runtimes: tuple[str, ...] = ("podman", "docker")) -> Path:
    """A ``PATH`` directory of coreutils symlinks plus fakes for the runtime and git."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in CORE_TOOLS:
        real = shutil.which(tool)
        if real is not None:
            os.symlink(real, bin_dir / tool)
    for runtime in runtimes:
        _fake(bin_dir, runtime, _RUNTIME_FAKE)
    _fake(bin_dir, "git", "exit 0")
    # A fake sudo that fails loudly: the launcher must never need root (FR-003).
    _fake(bin_dir, "sudo", "exit 99", log=tmp_path / "sudo-calls.log")
    return bin_dir


class RunResult(SimpleNamespace):
    """Parsed outcome of a launcher run."""


def _run(
    cmd: list[str],
    cwd: Path,
    *,
    env: dict[str, str],
    stdin_tty: bool = False,
) -> RunResult:
    master = slave = None
    extra: dict[str, object] = {}
    if stdin_tty:
        master, slave = pty.openpty()
        extra["stdin"] = slave
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            **extra,  # type: ignore[arg-type]
        )
    finally:
        for fd in (slave, master):
            if fd is not None:
                os.close(fd)
    argv = proc.stdout.splitlines()
    return RunResult(
        argv=argv,
        out=proc.stdout,
        err=proc.stderr,
        code=proc.returncode,
        mounts=_mounts(argv),
    )


def _mounts(argv: list[str]) -> dict[str, tuple[str, str]]:
    """``-v src:dst[:mode]`` arguments as ``target -> (source, mode)``."""
    mounts: dict[str, tuple[str, str]] = {}
    for index, arg in enumerate(argv):
        if arg not in {"-v", "--volume"} or index + 1 >= len(argv):
            continue
        spec = argv[index + 1]
        parts = spec.split(":")
        if len(parts) == 3 and parts[2] in {"rw", "ro"}:
            mounts[parts[1]] = (parts[0], parts[2])
        else:
            mounts[parts[1]] = (parts[0], "rw")
    return mounts


class Sandbox:
    """A temp home, a faked ``PATH`` and helpers to drive the launcher scripts."""

    def __init__(self, tmp_path: Path, *, runtimes: tuple[str, ...] = ("podman", "docker")) -> None:
        self.tmp = tmp_path
        self.home = tmp_path / "home"
        (self.home / ".ssh").mkdir(parents=True)
        self.bin = _sandbox(tmp_path, runtimes=runtimes)
        self.build_log = tmp_path / "build-calls.log"
        self.sudo_log = tmp_path / "sudo-calls.log"

    def env(self, **extra: str) -> dict[str, str]:
        base = {"PATH": str(self.bin), "HOME": str(self.home)}
        return base | extra

    def run(
        self,
        args: list[str],
        cwd: Path,
        *,
        runtime: str | None = None,
        stdin_tty: bool = False,
        exit_code: int = 0,
        **extra_env: str,
    ) -> RunResult:
        env = self.env(**extra_env)
        if runtime:
            env["SOPCTL_RUNTIME"] = runtime
        env["SOPCTL_FAKE_RUNTIME_EXIT"] = str(exit_code)
        return _run([str(SHIM), *args], cwd, env=env, stdin_tty=stdin_tty)

    # -- installer ---------------------------------------------------------

    def tree(self, name: str = "clone", *, git: bool = True, build: bool = True) -> Path:
        """A directory that looks like a clone: ``.git``, ``pyproject.toml``, ``build.sh``.

        The installer reads the image version from the clone's ``pyproject.toml`` and calls
        ``./build.sh`` in it, so both are part of what a clone looks like.
        """
        root = self.tmp / name
        (root / "launcher").mkdir(parents=True)
        shutil.copy2(REPO_ROOT / "pyproject.toml", root / "pyproject.toml")
        if git:
            (root / ".git").mkdir()
        if build:
            build_sh = root / "build.sh"
            build_sh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.build_log}"\nexit 0\n')
            build_sh.chmod(0o755)
        shutil.copy2(INSTALLER, root / "launcher" / "install.sh")
        (root / "launcher" / "install.sh").chmod(0o755)
        return root

    def install(self, cwd: Path, **extra_env: str) -> RunResult:
        env = self.env(**extra_env)
        return _run(
            ["/bin/sh", str(cwd / "launcher" / "install.sh")],
            cwd,
            env=env,
        )

    def sudo_called(self) -> bool:
        return self.sudo_log.exists() and bool(self.sudo_log.read_text().strip())


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


@needs_shim
class TestShim:
    """``launcher/sopctl`` — FR-004."""

    def _workspace(self, sandbox: Sandbox, *parts: str) -> Path:
        root = sandbox.home / "ws"
        (root / "deep").mkdir(parents=True)
        (root / "sopctl.yaml").write_text("version: 1\nname: demo\n")
        target = root.joinpath(*parts) if parts else root
        target.mkdir(parents=True, exist_ok=True)
        return target

    def test_workspace_is_found_by_walking_up_and_mounted_read_write(
        self, sandbox: Sandbox
    ) -> None:
        cwd = self._workspace(sandbox, "deep")
        workspace = sandbox.home / "ws"
        result = sandbox.run(["version"], cwd=cwd)

        assert result.code == 0, result.err
        assert result.mounts.get(str(workspace)) == (str(workspace), "rw")
        # The cwd is inside the workspace, so it needs no mount of its own.
        assert str(cwd) not in result.mounts

    def test_sopctl_project_selects_the_workspace(self, sandbox: Sandbox) -> None:
        elsewhere = sandbox.home / "given"
        elsewhere.mkdir()
        (elsewhere / "sopctl.yaml").write_text("version: 1\n")
        cwd = self._workspace(sandbox)
        result = sandbox.run(["version"], cwd=cwd, SOPCTL_PROJECT=str(elsewhere))

        assert result.mounts.get(str(elsewhere)) == (str(elsewhere), "rw")

    def test_cwd_outside_the_workspace_is_mounted_read_only(self, sandbox: Sandbox) -> None:
        workspace = self._workspace(sandbox)
        repo = sandbox.home / "training-repo"
        repo.mkdir()
        result = sandbox.run(["version"], cwd=repo, SOPCTL_PROJECT=str(workspace))

        assert result.mounts.get(str(workspace)) == (str(workspace), "rw")
        assert result.mounts.get(str(repo)) == (str(repo), "ro")

    @pytest.mark.parametrize("key_name", ["id_ed25519", "id_rsa"])
    def test_ssh_private_key_is_mounted_read_only(self, sandbox: Sandbox, key_name: str) -> None:
        key = sandbox.home / ".ssh" / key_name
        key.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n")
        key.chmod(0o600)
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd)

        assert result.mounts.get("/run/sopctl/ssh/id") == (str(key), "ro")

    def test_ssh_key_path_can_be_overridden(self, sandbox: Sandbox) -> None:
        key = sandbox.home / "keys" / "id_work"
        key.parent.mkdir()
        key.write_text("key\n")
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd, SOPCTL_SSH_KEY=str(key))

        assert result.mounts["/run/sopctl/ssh/id"] == (str(key), "ro")

    def test_ssh_public_keys_are_mounted_read_only(self, sandbox: Sandbox) -> None:
        for name in ("id_ed25519.pub", "id_rsa.pub"):
            (sandbox.home / ".ssh" / name).write_text("ssh-ed25519 AAAA user@host\n")
        (sandbox.home / ".ssh" / "id_ed25519").write_text("private\n")
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd)

        pub_mounts = {
            t: m for t, m in result.mounts.items() if "/ssh" in t and t != "/run/sopctl/ssh/id"
        }
        assert pub_mounts, "the public key directory must be mounted"
        for _target, (_source, mode) in pub_mounts.items():
            assert mode == "ro"
        assert any("id_ed25519.pub" in source for source, _mode in pub_mounts.values())

    def test_secrets_dir_is_mounted_read_only(self, sandbox: Sandbox) -> None:
        secrets = sandbox.home / "secrets"
        secrets.mkdir()
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd, SOPCTL_SECRETS_DIR=str(secrets))

        assert result.mounts.get("/secrets") == (str(secrets), "ro")

    def test_default_secrets_dir_is_mounted_when_it_exists(self, sandbox: Sandbox) -> None:
        default = sandbox.home / ".config" / "sopctl" / "secrets"
        default.mkdir(parents=True)
        cwd = self._workspace(sandbox)

        assert sandbox.run(["version"], cwd=cwd).mounts.get("/secrets") == (str(default), "ro")

    def test_absent_secrets_dir_is_not_mounted(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd)

        assert "/secrets" not in result.mounts

    def test_credentials_live_in_a_named_volume(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd)

        source, mode = result.mounts["/home/sopctl"]
        assert source == "sopctl-home"
        assert mode == "rw"
        # A volume, not a bind mount of the host home.
        assert str(sandbox.home) not in [s for s, _m in result.mounts.values()]

    def test_environment_is_forwarded_by_name_only(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)
        # Distinctive values: a leaked one must not be findable as a substring anywhere.
        forwarded = {
            "HF_TOKEN": "leak-hf-7c1",
            "WANDB_API_KEY": "leak-wandb-7c1",
            "MLFLOW_TRACKING_TOKEN": "leak-mlflow-7c1",
            "MLFLOW_TRACKING_USERNAME": "leak-mlflow-user-7c1",
            "MLFLOW_TRACKING_PASSWORD": "leak-mlflow-pw-7c1",
            "AWS_ACCESS_KEY_ID": "leak-aws-id-7c1",
            "AWS_SECRET_ACCESS_KEY": "leak-aws-secret-7c1",
            "NEBIUS_TOKEN": "leak-nebius-7c1",
        }
        env = dict(forwarded)
        env["SOPCTL_FORWARD_ENV"] = "EXTRA_ONE,EXTRA_TWO"
        env["EXTRA_ONE"] = "x"
        env["NOT_FORWARDABLE"] = "y"

        result = sandbox.run(["version"], cwd=cwd, **env)

        names = [
            result.argv[i + 1]
            for i, arg in enumerate(result.argv)
            if arg == "--env" and i + 1 < len(result.argv)
        ]
        # Every fixed name and every SOPCTL_FORWARD_ENV name is forwarded; nothing else is.
        assert set(forwarded) | {"EXTRA_ONE", "EXTRA_TWO"} <= set(names)
        assert "NOT_FORWARDABLE" not in names
        # No value is leaked, whatever the mechanism.
        for value in forwarded.values():
            assert value not in result.out
            assert value not in result.err
        for index, arg in enumerate(result.argv):
            if arg == "--env":
                assert "=" not in result.argv[index + 1]

    def test_init_is_passed_so_sigint_reaches_sopctl(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        assert "--init" in sandbox.run(["version"], cwd=cwd).argv

    def test_tty_flag_is_used_only_when_stdin_is_a_tty(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        pipe_run = sandbox.run(["version"], cwd=cwd)
        tty_run = sandbox.run(["version"], cwd=cwd, stdin_tty=True)

        assert "-t" not in pipe_run.argv
        assert "--tty" not in pipe_run.argv
        assert "-t" in tty_run.argv or "--tty" in tty_run.argv
        # Both runs stay non-interactive on stdin.
        assert "-i" in pipe_run.argv and "-i" in tty_run.argv

    def test_podman_keeps_the_user_namespace(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd, runtime="podman")

        assert "--userns=keep-id" in result.argv
        assert "--user" not in result.argv

    def test_docker_maps_the_user_explicitly(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)
        uid = os.getuid()
        gid = os.getgid()

        result = sandbox.run(["version"], cwd=cwd, runtime="docker")

        assert f"--user={uid}:{gid}" in result.argv or f"{uid}:{gid}" in result.argv
        assert "--userns=keep-id" not in result.argv

    def test_runtime_defaults_to_podman_when_both_exist(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=cwd)

        assert "--userns=keep-id" in result.argv

    def test_no_runtime_socket_and_no_privileged_mode(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        for runtime in ("podman", "docker"):
            result = sandbox.run(["version"], cwd=cwd, runtime=runtime)
            assert "--privileged" not in result.argv
            for source, _mode in result.mounts.values():
                assert not source.endswith(".sock"), source
                assert "docker.sock" not in source and "podman.sock" not in source
            assert "--network=host" not in result.argv
            assert not sandbox.sudo_called()

    def test_image_reference_is_recorded_and_overridable(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        default = sandbox.run(["version"], cwd=cwd)
        assert IMAGE_REF in default.argv

        override = sandbox.run(["version"], cwd=cwd, SOPCTL_IMAGE="localhost/sopctl:other")
        assert "localhost/sopctl:other" in override.argv
        assert IMAGE_REF not in override.argv

    def test_exit_code_passes_through(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        for expected in (0, 1, 3, 130, 42):
            result = sandbox.run(["version"], cwd=cwd, exit_code=expected)
            assert result.code == expected, result.err

    def test_arguments_reach_the_container(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox)

        result = sandbox.run(["run", "--dry-run", "my-job"], cwd=cwd)

        # The user's own command line reaches the container, in order.
        wanted = ["run", "--dry-run", "my-job"]
        assert any(result.argv[i : i + len(wanted)] == wanted for i in range(len(result.argv))), (
            result.argv
        )

    def test_container_works_in_the_current_directory(self, sandbox: Sandbox) -> None:
        cwd = self._workspace(sandbox, "deep")

        result = sandbox.run(["version"], cwd=cwd)

        # "Working dir: $PWD, same path" (contracts/launcher.md § Shim behaviour).
        for flag in ("-w", "--workdir"):
            if flag in result.argv:
                assert result.argv[result.argv.index(flag) + 1] == str(cwd)
                break
        else:
            pytest.fail(f"the shim must set the working directory: {result.argv}")

    def test_only_the_documented_host_paths_are_bind_mounted(self, sandbox: Sandbox) -> None:
        workspace = self._workspace(sandbox)

        result = sandbox.run(["version"], cwd=workspace)

        sources = {source for source, _mode in result.mounts.values() if source.startswith("/")}
        allowed = (str(workspace), str(sandbox.home / ".ssh"), str(sandbox.home))
        unexpected = [
            source
            for source in sources
            if not any(source == prefix or source.startswith(prefix + "/") for prefix in allowed)
        ]
        assert unexpected == [], f"unexpected bind mounts: {unexpected}"


@needs_installer
class TestInstaller:
    """``launcher/install.sh`` — FR-003."""

    def test_builds_the_image_natively_and_installs_the_shim(self, sandbox: Sandbox) -> None:
        clone = sandbox.tree()

        result = sandbox.install(clone)

        assert result.code == 0, result.err
        assert sandbox.build_log.read_text().split() == ["image"], "must run ./build.sh image"
        installed = sandbox.home / ".local" / "bin" / "sopctl"
        assert installed.is_file(), "the shim must be written to ~/.local/bin"
        content = installed.read_text()
        assert IMAGE_REF in content, f"the shim must record {IMAGE_REF}"
        assert "podman" in content or "docker" in content

    def test_needs_root_is_not_assumed(self, sandbox: Sandbox) -> None:
        clone = sandbox.tree()

        result = sandbox.install(clone)

        assert result.code == 0, result.err
        assert not sandbox.sudo_called()

    def test_warns_when_local_bin_is_not_on_path(self, sandbox: Sandbox) -> None:
        clone = sandbox.tree()

        result = sandbox.install(clone)

        assert sandbox.home.joinpath(".local/bin/sopctl").is_file()
        combined = result.out + result.err
        assert result.code == 0, result.err
        assert ".local/bin" in combined
        assert "PATH" in combined

    def test_refuses_to_run_outside_a_clone(self, sandbox: Sandbox) -> None:
        plain = sandbox.tree(name="not-a-clone", git=False, build=False)

        result = sandbox.install(plain)

        assert result.code != 0
        assert "clone" in (result.out + result.err).lower()

    def test_fails_with_a_hint_when_no_runtime_is_installed(self, sandbox: Sandbox) -> None:
        empty = sandbox.tmp / "no-runtime-bin"
        empty.mkdir()
        for tool in CORE_TOOLS:
            real = shutil.which(tool)
            if real is not None:
                os.symlink(real, empty / tool)
        clone = sandbox.tree(name="clone2")
        env = sandbox.env()
        env["PATH"] = str(empty)

        result = _run(["/bin/sh", str(clone / "launcher" / "install.sh")], clone, env=env)

        assert result.code != 0
        combined = (result.out + result.err).lower()
        assert "podman" in combined and "docker" in combined

    def test_fails_with_a_hint_when_git_is_missing(self, sandbox: Sandbox) -> None:
        no_git = sandbox.tmp / "no-git-bin"
        no_git.mkdir()
        for tool in CORE_TOOLS:
            real = shutil.which(tool)
            if real is not None and tool != "git":
                os.symlink(real, no_git / tool)
        _fake(no_git, "podman", _RUNTIME_FAKE)
        clone = sandbox.tree(name="clone3")
        env = sandbox.env()
        env["PATH"] = str(no_git)

        result = _run(["/bin/sh", str(clone / "launcher" / "install.sh")], clone, env=env)

        assert result.code != 0
        assert "git" in (result.out + result.err).lower()
