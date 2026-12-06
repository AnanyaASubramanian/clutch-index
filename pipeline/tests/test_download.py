import io
import zipfile

from clutch.download import extract_matches


def _zip(names: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in names:
            zf.writestr(name, "{}")
    return buf.getvalue()


def test_extracts_only_top_level_numeric_json(tmp_path):
    archive = _zip(["1370353.json", "README.txt", "../evil.json", "nested/123.json", "notes.json"])
    assert extract_matches(archive, tmp_path) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["1370353.json"]
    assert not (tmp_path.parent / "evil.json").exists()
