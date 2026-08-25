from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess


from simple_scratchpad import canary


ROOT = Path(__file__).resolve().parents[1]


def load_idempotence_verifier():
    spec = importlib.util.spec_from_file_location(
        "install_idempotence_under_test",
        ROOT / "scripts" / "verify_install_idempotence.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_command_receipt_sanitizes_each_persisted_channel(tmp_path: Path) -> None:
    base = tmp_path / "simple-scratchpad-canary-case"
    root = base / "demo-scratchpad"
    arguments = [
        "attach",
        str(root / "note.md"),
        str(base / "synthetic-attachment.txt"),
    ]
    stdout = f"workspace={root / 'stdout.txt'}\n"
    stderr = f"run={base / 'stderr.txt'}\n"
    result = subprocess.CompletedProcess(
        [],
        0,
        stdout=stdout,
        stderr=stderr,
    )

    record = canary._command_receipt(
        arguments,
        result,
        root=root,
        base=base,
    )

    serialized = json.dumps(record, sort_keys=True)
    assert str(root) not in serialized, "command receipt retained the workspace path"
    assert str(base) not in serialized, "command receipt retained the disposable base path"
    expected_stdout = stdout.replace(str(root), "<SCRATCHPAD>").replace(
        str(base), "<CANARY>"
    )
    expected_stderr = stderr.replace(str(root), "<SCRATCHPAD>").replace(
        str(base), "<CANARY>"
    )
    assert record["command"] == [
        "scratchpad",
        "--root",
        "<SCRATCHPAD>",
        "attach",
        str(Path("<SCRATCHPAD>") / "note.md"),
        str(Path("<CANARY>") / "synthetic-attachment.txt"),
    ]
    assert record["stdout"] == expected_stdout
    assert record["stderr"] == expected_stderr
    assert "<SCRATCHPAD>" in expected_stdout
    assert "<CANARY>" in expected_stderr
    assert record["stdout_sha256"] == sha256(expected_stdout.encode()).hexdigest()
    assert record["stderr_sha256"] == sha256(expected_stderr.encode()).hexdigest()


def test_receipt_sanitizer_replaces_lexical_and_resolved_path_spellings(
    tmp_path: Path,
    monkeypatch,
) -> None:
    lexical_base = tmp_path / "lexical-canary"
    lexical_root = lexical_base / "demo-scratchpad"
    resolved_base = tmp_path / "resolved-canary"
    resolved_root = resolved_base / "demo-scratchpad"
    aliases = {
        lexical_base: resolved_base,
        lexical_root: resolved_root,
    }
    original_resolve = Path.resolve

    def resolve_alias(path: Path, strict: bool = False) -> Path:
        return aliases.get(path, original_resolve(path, strict=strict))

    monkeypatch.setattr(Path, "resolve", resolve_alias)
    value = "|".join(
        str(path)
        for path in (
            lexical_root / "lexical-note.md",
            resolved_root / "resolved-note.md",
            lexical_base / "lexical-file.txt",
            resolved_base / "resolved-file.txt",
        )
    )
    expected = "|".join(
        str(path)
        for path in (
            Path("<SCRATCHPAD>") / "lexical-note.md",
            Path("<SCRATCHPAD>") / "resolved-note.md",
            Path("<CANARY>") / "lexical-file.txt",
            Path("<CANARY>") / "resolved-file.txt",
        )
    )

    assert (
        canary._sanitize_receipt_text(value, root=lexical_root, base=lexical_base)
        == expected
    )


def test_idempotence_receipt_is_in_the_final_checksum_manifest(
    tmp_path: Path, monkeypatch
):
    verifier = load_idempotence_verifier()
    artifacts = tmp_path / "canary-artifacts"
    artifacts.mkdir()
    payloads = {
        "canary-report.json": b"{}\n",
        "canary.log": b"canary\n",
        "canary-gui.png": b"png",
    }
    for name, content in payloads.items():
        (artifacts / name).write_bytes(content)
    (artifacts / "SHA256SUMS").write_text(
        "".join(
            f"{sha256(content).hexdigest()}  {name}\n"
            for name, content in payloads.items()
        ),
        encoding="utf-8",
        newline="\n",
    )
    monkeypatch.setattr(verifier, "LOG", artifacts / "second-install.log")
    monkeypatch.setattr(
        verifier.subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            [], 0, stdout="dependency installation skipped\n", stderr=""
        ),
    )

    assert verifier.main() == 0

    manifest = (artifacts / "SHA256SUMS").read_bytes()
    assert b"\r\n" not in manifest
    entries = {
        name: checksum
        for checksum, name in (
            line.split("  ", 1)
            for line in manifest.decode("utf-8").splitlines()
        )
    }
    expected_names = {
        path.name
        for path in artifacts.iterdir()
        if path.is_file() and path.name != "SHA256SUMS"
    }
    assert set(entries) == expected_names
    for name, checksum in entries.items():
        assert checksum == sha256((artifacts / name).read_bytes()).hexdigest()
