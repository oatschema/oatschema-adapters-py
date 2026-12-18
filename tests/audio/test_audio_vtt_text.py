# SPDX-FileCopyrightText: 2026 The OATS Authors
# SPDX-License-Identifier: Apache-2.0

import gzip
import time
import warnings
from pathlib import Path
from typing import Any

import pytest
import webvtt

from oatschema_adapters import get_adapter

TEXTS = [
    "plain",
    "AT&T <3 <b>bold</b> & more",
    "&amp; stays literal",
    "&lt;b&gt; &#38; &#x26; &nbsp; &amp &copy",
    "<v Bob>not a voice",
    "<c.x>not a class</c> <00:00:01.500>",
    "a --> b",
    "-->",
    "first\n\n00:00:09.000 --> 00:00:10.000\ninjected",
    "one\n  \n\ntwo",
    "x\r\ny\rz",
    "  tab\tand  spaces  ",
    "< > & <> &;",
    "&<b></b>amp;",
    "<b\n>split",
    "café 漢字 \U0001f642",
]

NAMES = ["Bob", "A & <B>\n-->", "&amp;", "<v X>", "Ann  Lee", "x>y", "&#38;"]


def _folded(text: str) -> str:
    return " ".join(line for line in text.strip().splitlines() if line.strip())


def _read(tmp_path: Path, how: str, record: dict[str, Any], **options: Any) -> dict[str, Any]:
    adapter = get_adapter("audio-transcription", "vtt")
    if how == "parse":
        return adapter.parse(adapter.export(record, **options))
    path = tmp_path / ("captions.vtt.gz" if how == "gz" else "captions.vtt")
    adapter.export_file(record, path, **options)
    return adapter.parse_file(path)


def _record(text: str, name: str | None) -> dict[str, Any]:
    segment: dict[str, Any] = {"text": text, "start_time": 1.0, "end_time": 2.0}
    if name is not None:
        segment["speaker"] = {"id": "s", "name": name}
    return {"segments": [segment, {"text": "after", "start_time": 3.0, "end_time": 4.0}]}


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
@pytest.mark.parametrize("text", TEXTS)
def test_text_comes_back_as_written(tmp_path: Path, how: str, text: str) -> None:
    for include_speakers in (False, True):
        parsed = _read(tmp_path, how, _record(text, "Bob"), include_speakers=include_speakers)
        assert [segment["text"] for segment in parsed["segments"]] == [_folded(text), "after"]
        assert parsed["text"] == f"{_folded(text)} after"
        speaker = {"id": "Bob", "name": "Bob"} if include_speakers else None
        assert parsed["segments"][0].get("speaker") == speaker
        assert "speaker" not in parsed["segments"][1]


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
@pytest.mark.parametrize("name", NAMES)
def test_speaker_names_come_back_as_written(tmp_path: Path, how: str, name: str) -> None:
    for text in ("plain", "AT&T <3 <b>bold</b> & more", "&amp;"):
        parsed = _read(tmp_path, how, _record(text, name), include_speakers=True)
        expected = " ".join(name.split())
        assert parsed["segments"][0]["speaker"] == {"id": expected, "name": expected}
        assert parsed["segments"][0]["text"] == text
        unnamed = _read(tmp_path, how, _record(text, name))
        assert "speaker" not in unnamed["segments"][0]


@pytest.mark.parametrize("text", TEXTS)
def test_export_writes_one_caption_per_segment(text: str) -> None:
    adapter = get_adapter("audio-transcription", "vtt")
    for include_speakers in (False, True):
        output = adapter.export(_record(text, "A & <B>\n-->"), include_speakers=include_speakers)
        assert output.count("-->") == 2
        assert "\n\n\n" not in output
        assert len(webvtt.from_string(output).captions) == 2


def test_export_writes_the_same_bytes_as_before() -> None:
    record = _record("AT&T <3 <b>bold</b>\n\n& more", "A & <B>")
    record["segments"].append({"text": "", "start_time": 360000.0, "end_time": 360001.25})
    adapter = get_adapter("audio-transcription", "vtt")
    assert adapter.export(record, validate=False, include_speakers=True) == (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:02.000\n<v A &amp; &lt;B&gt;>AT&amp;T &lt;3 &lt;b&gt;bold&lt;/b&gt;\n&amp; more\n\n"
        "00:00:03.000 --> 00:00:04.000\nafter\n\n"
        "100:00:00.000 --> 100:00:01.250\n"
    )


def test_neither_direction_warns() -> None:
    adapter = get_adapter("audio-transcription", "vtt")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        output = adapter.export(_record("AT&T <3 <b>bold</b>", "A & <B>"), include_speakers=True)
        adapter.parse(output)


OTHER_TOOLS = [
    ("<b>bold</b> <i>italic</i> <u>under</u>", "bold italic under", None),
    ("<c.yellow.bg>styled</c> text", "styled text", None),
    ("one <00:00:01.500>two <00:00:01.750>three", "one two three", None),
    ("AT&amp;T &lt;3 &gt; &#x26; &#38; caf&eacute;", "AT&T <3 > & & café", None),
    ("&amp;amp; stays escaped once", "&amp; stays escaped once", None),
    ("non&nbsp;breaking", "non\xa0breaking", None),
    ("R&D &amp no semicolon", "R&D & no semicolon", None),
    ("<v.loud Ann Lee>Shouting", "Shouting", "Ann Lee"),
    ("<v A &amp; B>Hi", "Hi", "A & B"),
    ("<v Bob>first line\nsecond line", "first line second line", "Bob"),
    ("<ruby>漢<rt>kan</rt></ruby> <lang fr>oui</lang>", "漢kan oui", None),
    ("a < b and c > d", "a  d", None),
    ("a < b", "a < b", None),
    ("<i>Bob:</i> <v Ann>late voice", "Bob: late voice", None),
    ("&<b></b>amp;", "&amp;", None),
    ("<b\n>split</b>", "split", None),
    ("<v\nAnn>across lines", "across lines", "Ann"),
    ("  <b> padded </b>  ", "padded", None),
    ("&#32;kept&#32;", " kept ", None),
    ("<v &#1;>x", "x", ""),
]


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
@pytest.mark.parametrize(("cue", "text", "speaker"), OTHER_TOOLS)
def test_files_from_other_tools(tmp_path: Path, how: str, cue: str, text: str, speaker: str | None) -> None:
    content = f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n{cue}\n\n00:00:03.000 --> 00:00:04.000\nafter\n"
    adapter = get_adapter("audio-transcription", "vtt")
    if how == "parse":
        parsed = adapter.parse(content)
    elif how == "file":
        path = tmp_path / "other.vtt"
        path.write_bytes(content.encode("utf-8"))
        parsed = adapter.parse_file(path)
    else:
        path = tmp_path / "other.vtt.gz"
        path.write_bytes(gzip.compress(content.encode("utf-8")))
        parsed = adapter.parse_file(path)
    segment = parsed["segments"][0]
    assert segment["text"] == text
    assert segment.get("speaker") == (None if speaker is None else {"id": speaker, "name": speaker})
    assert parsed["segments"][1] == {"text": "after", "start_time": 3.0, "end_time": 4.0}


@pytest.mark.parametrize("cue", [" <b>" * 1_000_000 + "x", "x" + "<b> " * 1_000_000, "<b>\n" * 1_000_000 + "x"])
def test_hostile_cues_take_linear_time(cue: str) -> None:
    content = f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n{cue}\n"
    started = time.monotonic()
    parsed = get_adapter("audio-transcription", "vtt").parse(content, validate=False)
    assert time.monotonic() - started < 30
    assert parsed["segments"][0]["text"] == "x"
