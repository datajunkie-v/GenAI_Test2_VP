"""Checks that the chunker keeps tables and API entries intact."""

import json

from rag.chunker import chunk_rst
from rag.config import ROOT, load_config
from rag.matching import quote_in_chunk
from ingest import build_chunks

CFG = load_config()
CHUNKS, _ = build_chunks(CFG)


def test_table_row_stays_in_one_chunk():
    rows = [c for c in CHUNKS if c.doc == "datetime.rst" and "Directive: `%j`" in c.text]
    assert len(rows) == 1
    assert "Day of the year as a zero-padded decimal number." in rows[0].text
    assert "Table columns: Directive | Meaning | Example | Notes" in rows[0].text


def test_function_entry_keeps_signature_and_version_note():
    entry = next(c for c in CHUNKS if c.entry == "pathlib.Path.write_text")
    assert entry.kind == "entry"
    assert "pathlib.Path.write_text(data, encoding=None, errors=None, newline=None)" in entry.text
    assert "Changed in version 3.10" in entry.text
    assert "changed 3.10" in entry.versions


def test_os_path_entries_get_module_prefix_and_anchor():
    entry = next(c for c in CHUNKS if c.entry == "os.path.commonpath")
    assert entry.anchor == "os.path.commonpath"
    assert entry.text.splitlines()[1].startswith("os.path.commonpath(")


def test_chunk_ids_are_unique():
    ids = [c.chunk_id for c in CHUNKS]
    assert len(ids) == len(set(ids))


def test_no_rst_noise_left():
    for c in CHUNKS:
        assert ".. index::" not in c.text and "single: " not in c.text


def test_every_gold_quote_maps_to_a_chunk():
    with open(ROOT / "questions.jsonl", encoding="utf-8") as f:
        questions = [json.loads(line) for line in f]
    for q in questions:
        for gold in q["gold_passages"]:
            hits = [c for c in CHUNKS if c.doc == gold["doc"] and quote_in_chunk(gold["quote"], c.text)]
            assert hits, f"{q['id']}: gold quote not found in any chunk: {gold['quote']!r}"


def test_split_entry_repeats_signature():
    raw = ".. module:: demo\n\n.. function:: f(x)\n\n" + "\n\n".join(
        "   paragraph %d " % i + "word " * 60 for i in range(6))
    chunks = chunk_rst("demo.rst", raw, max_chars=400)
    assert len(chunks) > 1
    assert all("demo.f(x)" in c.text for c in chunks)
