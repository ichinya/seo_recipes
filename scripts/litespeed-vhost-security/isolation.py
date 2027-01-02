"""Synthetic vhost policy lab. No LiteSpeed process, shell, or OS user switching."""
import copy
import os
import re
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

TENANT_ENV_ALLOWLIST = frozenset({"APP_MODE", "APP_LABEL"})


class BoundaryDenied(ValueError):
    pass


def relative_parts(value):
    if (not isinstance(value, str) or not value or "\\" in value
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise BoundaryDenied("invalid path")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise BoundaryDenied("path must be canonical and relative")
    return parts


def validate_vhosts(vhosts):
    """Normalized policy, not LiteSpeed configuration syntax or a config parser."""
    if not isinstance(vhosts, list) or len(vhosts) < 2:
        raise BoundaryDenied("at least two synthetic vhosts are required")
    seen = {key: set() for key in ("id", "uid", "gid", "socket")}
    roots = []
    for host in vhosts:
        if not isinstance(host, dict):
            raise BoundaryDenied("invalid vhost")
        if not isinstance(host.get("id"), str) or not re.fullmatch(r"[a-z][a-z0-9-]*", host["id"]):
            raise BoundaryDenied("invalid vhost ID")
        if any(type(host.get(key)) is not int or host[key] < 1000 for key in ("uid", "gid")):
            raise BoundaryDenied("tenant identities must be unprivileged")
        if host.get("config_authority") != "host" or host.get("tenant_internal_env") is not False:
            raise BoundaryDenied("host must control privileged configuration")
        for key in ("root", "log_dir", "socket"):
            relative_parts(host.get(key))
        if not host["log_dir"].startswith(host["root"] + "/"):
            raise BoundaryDenied("log directory must belong to its vhost")
        if any(host["root"] == root or host["root"].startswith(root + "/")
               or root.startswith(host["root"] + "/") for root in roots):
            raise BoundaryDenied("vhost roots must not overlap")
        roots.append(host["root"])
        for key in seen:
            if host[key] in seen[key]:
                raise BoundaryDenied(f"shared {key}")
            seen[key].add(host[key])
    return copy.deepcopy({host["id"]: host for host in vhosts})


def merge_environment(host_environment, tenant_environment):
    """Only an app allowlist crosses the model's tenant boundary; never exports env."""
    if not isinstance(host_environment, dict) or not isinstance(tenant_environment, dict):
        raise BoundaryDenied("environment must be an object")
    merged = dict(host_environment)
    for name, value in tenant_environment.items():
        if not isinstance(name, str) or name not in TENANT_ENV_ALLOWLIST:
            raise BoundaryDenied("tenant environment name is not allowed")
        if not isinstance(value, str) or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise BoundaryDenied("invalid environment value")
        merged[name] = value
    return merged


def private_object(info, directory=False):
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected_type(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise BoundaryDenied("fixture object must be private and owned by the runner")
    if not directory and info.st_nlink != 1:
        raise BoundaryDenied("hard-linked fixture logs are not allowed")


class TenantLab:
    """Owns its private disposable root; callers cannot select a production path."""
    def __init__(self, vhosts):
        if not hasattr(os, "geteuid") or os.geteuid() == 0:
            raise BoundaryDenied("run the lab as an unprivileged POSIX user")
        if not all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")):
            raise BoundaryDenied("the lab requires POSIX no-follow directory descriptors")
        self.vhosts = validate_vhosts(vhosts)
        self.temporary = TemporaryDirectory(prefix="litespeed-contract-")
        self.root = Path(self.temporary.name)
        self.root_fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            private_object(os.fstat(self.root_fd), directory=True)
            for host in self.vhosts.values():
                directory = self.root
                for part in relative_parts(host["log_dir"]):
                    directory /= part
                    directory.mkdir(mode=0o700, exist_ok=True)
                file = directory / "stderr.log"
                file.write_bytes((host["id"] + " baseline\n").encode("ascii"))
                file.chmod(0o600)
            sentinel = self.root / "host-sentinel.txt"
            sentinel.write_bytes(b"host fixture unchanged\n")
            sentinel.chmod(0o600)
        except Exception:
            self.close()
            raise

    def close(self):
        if self.root_fd is not None:
            os.close(self.root_fd)
            self.root_fd = None
        self.temporary.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def append_marker(self, actor, target, relative_log="stderr.log", tenant_environment=None):
        if actor != target or actor not in self.vhosts:
            raise BoundaryDenied("vhost identity mismatch")
        merge_environment({"LS_STDERR_LOG": "host-selected-fixture"},
                          {} if tenant_environment is None else tenant_environment)
        host = self.vhosts[target]
        parts = relative_parts(host["log_dir"]) + relative_parts(relative_log)
        directory_fd = os.dup(self.root_fd)
        file_fd = None
        try:
            private_object(os.fstat(directory_fd), directory=True)
            # Keep each directory anchored by descriptor; do not resolve then reopen.
            for part in parts[:-1]:
                child_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                   dir_fd=directory_fd)
                os.close(directory_fd)
                directory_fd = child_fd
                private_object(os.fstat(directory_fd), directory=True)
            file_fd = os.open(parts[-1], os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK,
                              dir_fd=directory_fd)
            private_object(os.fstat(file_fd))
            os.write(file_fd, (actor + " fixture marker\n").encode("ascii"))
        except OSError as error:
            raise BoundaryDenied("fixture path could not be opened safely") from error
        finally:
            if file_fd is not None:
                os.close(file_fd)
            os.close(directory_fd)
