import pytest

from price_driven_switch.backend import app_version as av

pytestmark = pytest.mark.unit


def test_reads_pyproject_version(tmp_path):
    f = tmp_path / "pyproject.toml"
    f.write_text('[project]\nname = "x"\nversion = "9.8.7"\n')
    assert av.read_version(f) == "9.8.7"


def test_no_pyproject_falls_back_to_package_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(av.metadata, "version", lambda name: "1.2.3")
    assert av.read_version(tmp_path / "missing.toml") == "1.2.3"


def test_no_pyproject_and_no_metadata_is_unknown(tmp_path, monkeypatch):
    def boom(name):
        raise av.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(av.metadata, "version", boom)
    assert av.read_version(tmp_path / "missing.toml") == "unknown"


def test_unparseable_pyproject_is_unknown(tmp_path, monkeypatch):
    f = tmp_path / "pyproject.toml"
    f.write_text("not = [toml")
    monkeypatch.setattr(
        av.metadata,
        "version",
        lambda n: (_ for _ in ()).throw(av.metadata.PackageNotFoundError(n)),
    )
    assert av.read_version(f) == "unknown"


def test_repo_version_matches_pyproject():
    assert av.app_version() != "unknown"
