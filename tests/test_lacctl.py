"""Release verification / extraction safety of scripts/lacctl.py (update path)."""
import hashlib, importlib.util, io, tarfile
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location("lacctl", Path(__file__).parent.parent / "scripts/lacctl.py")
lacctl = importlib.util.module_from_spec(spec); spec.loader.exec_module(lacctl)


def make_tar(folder: Path, ver: str, names):
    tar = folder / f"lac-{ver}.tar.gz"
    with tarfile.open(tar, "w:gz") as t:
        for n in names:
            data = b"x"; i = tarfile.TarInfo(n); i.size = len(data); t.addfile(i, io.BytesIO(data))
    return tar


def test_verify_accepts_match_and_refuses_tampering(tmp_path):
    tar = make_tar(tmp_path, "9.9.9", ["lac-9.9.9/VERSION"])
    (tmp_path / "SHA256SUMS").write_text(f"{hashlib.sha256(tar.read_bytes()).hexdigest()}  {tar.name}\n")
    assert lacctl.verify("9.9.9", tmp_path) == tar
    tar.write_bytes(tar.read_bytes() + b"tampered")
    with pytest.raises(SystemExit):
        lacctl.verify("9.9.9", tmp_path)


def test_extract_refuses_paths_outside_the_release_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(lacctl, "ROOT", tmp_path / "cur")
    tar = make_tar(tmp_path, "9.9.9", ["lac-9.9.9/ok", "lac-9.9.9/../../evil"])
    with pytest.raises(SystemExit):
        lacctl.extract(tar, "9.9.9")
    assert not (tmp_path / "evil").exists()
    good = make_tar(tmp_path, "9.9.8", ["lac-9.9.8/VERSION"])
    assert (lacctl.extract(good, "9.9.8") / "VERSION").is_file()
    with pytest.raises(SystemExit):                  # never overwrites an existing install
        lacctl.extract(good, "9.9.8")


def test_local_release_folder_picks_version(tmp_path):
    make_tar(tmp_path, "1.2.3", ["lac-1.2.3/VERSION"])
    assert lacctl.get_release(None, tmp_path) == ("1.2.3", tmp_path)
