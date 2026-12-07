"""Archives: every format round-trips (SHA-256), encrypted formats are really AES and reject wrong passwords."""
import os
import shutil

import pytest

from lac.core import archive_api as A


@pytest.fixture
def src(tmp_path):
    d = tmp_path / "lac-test-src"
    (d / "sub").mkdir(parents=True)
    (d / "a.txt").write_text("hello LAC\n" * 100)
    (d / "sub" / "b.bin").write_bytes(os.urandom(5000))
    (d / "한글.txt").write_text("유니코드 파일 이름")
    return d


FORMATS = ["zip", "tar", "tar.gz", "tar.bz2", "tar.xz", "7z", "zip-aes", "7z-aes"]


@pytest.mark.parametrize("fmt", FORMATS)
def test_create_and_roundtrip(runner, src, tmp_path, fmt):
    if fmt == "zip" and not shutil.which("zip"):
        pytest.skip("zip not installed")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    args = {"sources": [str(src)], "format": fmt, "dest_dir": str(out_dir), "name": f"lac-test-arc", "level": 6}
    if fmt.endswith("aes"):
        args["password"] = "Correct-Horse-9"
    res = runner.run("archive.create", args, source="test")
    assert res.status == "success", (res.message, [c.to_dict() for c in res.checks])
    assert res.verified
    assert "Correct-Horse-9" not in str(res.to_dict())


def test_zip_aes_is_really_aes_and_wrong_password_fails(runner, src, tmp_path):
    res = runner.run("archive.create", {"sources": [str(src)], "format": "zip-aes", "dest_dir": str(tmp_path), "name": "lac-test-aes",
                                        "password": "Correct-Horse-9", "level": 6}, source="test")
    path = res.data["output"]
    ok, report = A.zip_aes_report(path)
    assert ok and "AES" in report
    with pytest.raises(Exception):
        A.extract_api(path, str(tmp_path / "x"), "wrong-password")


def test_7z_aes_header_encrypted_and_wrong_password_fails(runner, src, tmp_path):
    res = runner.run("archive.create", {"sources": [str(src)], "format": "7z-aes", "dest_dir": str(tmp_path), "name": "lac-test-7z",
                                        "password": "Correct-Horse-9", "level": 6}, source="test")
    path = res.data["output"]
    assert A.is_encrypted(path)
    with pytest.raises(Exception):
        A.extract_api(path, str(tmp_path / "x"), "wrong-password")


def test_zip_slip_rejected(tmp_path):
    import zipfile
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../lac-test-escape.txt", "x")
    ok, msg = A.safe_member_names(str(evil))
    assert not ok
