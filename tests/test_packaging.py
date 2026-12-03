from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_project_metadata_and_optional_dependency_boundary():
    try:
        import tomllib
    except ImportError:  # Python 3.10 test extra
        import tomli as tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["name"] == "nodepad"
    assert project["version"] == "2.0.0"
    assert project["requires-python"] == ">=3.10,<3.15"
    assert project["dependencies"] == []
    assert "PySide6" not in " ".join(project["dependencies"])
    assert any(item.startswith("PySide6") for item in project["optional-dependencies"]["gui"])
    assert not any(
        item.startswith("pytest-qt") for item in project["optional-dependencies"]["test"]
    )
    assert any(
        item.startswith("pytest-qt")
        for item in project["optional-dependencies"]["gui-test"]
    )
    assert not any(
        item.startswith(("starlette", "uvicorn"))
        for item in project["optional-dependencies"]["test"]
    )
    assert {
        item.split(">", 1)[0].split("<", 1)[0]
        for item in project["optional-dependencies"]["web"]
    } == {"starlette", "uvicorn"}
    assert project["scripts"] == {
        "nodepad": "nodepad.cli:main",
        "nodepad-gui": "nodepad.gui:main",
        "nodepad-web": "nodepad.web:main",
    }


@pytest.mark.packaging
def test_built_wheel_contains_only_application_and_entrypoint_metadata(tmp_path):
    pytest.importorskip("build")
    result = subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(tmp_path)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    wheel = next(tmp_path.glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        assert "nodepad/core.py" in names
        assert all(f"nodepad/web_assets/{asset}" in names for asset in ("index.html", "app.js", "style.css"))
        assert not any(name.startswith(("classes/", ".nodepad/")) for name in names)
        entry_points = archive.read(next(name for name in names if name.endswith("entry_points.txt"))).decode()
        assert "nodepad = nodepad.cli:main" in entry_points
        assert "nodepad-gui = nodepad.gui:main" in entry_points
        assert "nodepad-web = nodepad.web:main" in entry_points
        assert {line.split(" = ", 1)[0] for line in entry_points.splitlines() if " = " in line} == {
            "nodepad", "nodepad-gui", "nodepad-web",
        }
    source = next(tmp_path.glob("*.tar.gz"))
    with tarfile.open(source, "r:gz") as archive:
        names = archive.getnames()
        assert any(name.endswith("/run.py") for name in names)
        assert any(name.endswith("/scripts/capture.py") for name in names)
        assert sum(name.endswith(".png") and "/docs/images/" in name for name in names) == 9
        assert any(name.endswith("/docs/images/nodepad-demo.gif") for name in names)
        assert not any("/.nodepad/" in name or "/classes/" in name for name in names)
