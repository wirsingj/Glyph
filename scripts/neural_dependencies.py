"""Snapshot the static local Python import closure without importing its code.

This covers repository Python imports, including package initializers and imports
inside functions/branches. It does not inventory installed packages, model files,
arbitrary dynamic imports or runtime configuration; those require separate evidence.
"""

import ast
import hashlib
from pathlib import Path, PurePosixPath
import re


SCOPE = "static-python-import-closure-v1"
MAX_SOURCE_FILES = 128
MAX_SOURCE_BYTES = 1024 * 1024


def read_source(root, name):
    root = Path(root).resolve()
    if not isinstance(name, str) or not name:
        raise ValueError("invalid local source path")
    relative = PurePosixPath(name)
    if ("\\" in name or relative.is_absolute()
            or any(part in (".", "..") for part in relative.parts)
            or relative.as_posix() != name):
        raise ValueError("invalid local source path")
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("local source missing or outside its root: " + name)
    with path.open("rb") as stream:
        raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("local source exceeds snapshot bound: " + name)
    return raw


def local_sources(root, entrypoints):
    """Return deterministic local imports reachable from explicit Python files."""
    root = Path(root).resolve()
    pending, visited = list(entrypoints), set()

    def modules(name):
        if not name:
            return []
        parts = name.split(".")
        if any(not part.isidentifier() for part in parts):
            raise ValueError("invalid module name in local dependency closure")
        found = []
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            initializer = prefix + "/__init__.py"
            if (root / initializer).is_file():
                found.append(initializer)
        module = "/".join(parts) + ".py"
        if (root / module).is_file():
            found.append(module)
        return found

    while pending:
        name = pending.pop()
        if name in visited:
            continue
        if not name.endswith(".py"):
            raise ValueError("local Python entrypoint must end in .py")
        if len(visited) >= MAX_SOURCE_FILES:
            raise ValueError("local Python import closure exceeds file bound")
        raw = read_source(root, name)
        tree = ast.parse(raw, filename=name)
        visited.add(name)
        parts = PurePosixPath(name).with_suffix("").parts
        package = parts[:-1]
        # Importing a submodule executes each concrete package initializer.
        for index in range(1, len(package) + 1):
            pending.extend(modules(".".join(package[:index])))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    pending.extend(modules(alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    if node.level > len(package):
                        raise ValueError("relative import escapes local source package: " + name)
                    prefix = package[:len(package) - node.level + 1]
                    base = ".".join((*prefix, *((node.module or "").split(".")
                                                 if node.module else ())))
                else:
                    base = node.module or ""
                pending.extend(modules(base))
                for alias in node.names:
                    if alias.name != "*":
                        pending.extend(modules(".".join(filter(None, (base, alias.name)))))
    return tuple(sorted(visited))


def source_hashes(root, names):
    return {name: hashlib.sha256(read_source(root, name)).hexdigest() for name in names}


def snapshot_sources(root, snapshot, hashes):
    """Copy only the hashed bytes, exclusively; never overwrite old evidence."""
    snapshot = Path(snapshot)
    for name, expected in hashes.items():
        raw = read_source(root, name)
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("runtime/coordinator code changed before snapshot: " + name)
        destination = snapshot / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as target:
            target.write(raw)


def verify_sources(root, snapshot, hashes, expected_names):
    """Reject incomplete manifests and changed/missing live or copied sources."""
    if (not isinstance(hashes, dict) or set(hashes) != set(expected_names)
            or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in hashes.values())):
        raise ValueError("local dependency manifest differs from complete import closure")
    for name, expected in hashes.items():
        for location, label in ((root, "runtime/coordinator code"), (snapshot, "runtime snapshot")):
            try:
                actual = hashlib.sha256(read_source(location, name)).hexdigest()
            except (OSError, ValueError) as exc:
                raise ValueError(label + " missing or invalid: " + name) from exc
            if actual != expected:
                raise ValueError(label + " changed: " + name)
