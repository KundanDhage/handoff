from pathlib import Path

from handoff.distill import save_from_transcript
from handoff.store import list_bundles, load_bundle

FIXTURE = Path(__file__).parent / "fixtures" / "mini_session.jsonl"


def test_save_load_roundtrip(tmp_path: Path):
    bundle = save_from_transcript(FIXTURE, store_dir=tmp_path)
    assert (tmp_path / f"{bundle.id}.md").is_file()
    assert (tmp_path / f"{bundle.id}.json").is_file()

    listed = list_bundles(tmp_path)
    assert len(listed) == 1
    assert listed[0]["id"] == bundle.id

    loaded = load_bundle(bundle.id[:12], store_dir=tmp_path)
    assert loaded.id == bundle.id
    assert "Fix waitForStatus timeout" in loaded.markdown
    assert loaded.facts.files_edited[0].endswith("endpoint.go")

    by_num = load_bundle("1", store_dir=tmp_path)
    assert by_num.id == bundle.id
