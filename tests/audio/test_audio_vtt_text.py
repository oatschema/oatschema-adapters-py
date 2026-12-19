# SPDX-FileCopyrightText: 2026 The OATS Authors
# SPDX-License-Identifier: Apache-2.0

import gzip
import random
import re
import time
import warnings
from pathlib import Path
from typing import Any

import oatschema
import pytest
import webvtt

from oatschema_adapters import get_adapter
from oatschema_adapters.audio._vtt import _MAX_TEXT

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
    "ends in --",
    "ends in -",
    "--",
    "- -> -- >",
    "<-- <!-- -->",
    "a --\n> b",
    "&#45;&#45;&gt; written",
    "\x01 \x7f \x81 \ufffe controls",
    "&#1; &#0; &#xD800; literal references",
    "non\xa0breaking\u2003em",
    " ",
    " \t ",
    "\xa0edges\u2003",
    "a\n \nb",
    " \n\na\n\t",
    "a\u2028b\x0bc\x0cd\x1ce\x85f",
    "a\n\nNOTE b",
    "",
]

NAMES = [
    "Bob",
    "A & <B>\n-->",
    "&amp;",
    "<v X>",
    "Ann  Lee",
    "x>y",
    "&#38;",
    "Ann --",
    "--",
    "-",
    "Ann -",
    "---",
    "a-->b",
    "<--",
    "x <",
    ">",
    " \t padded \r\n",
    "Ann\xa0Lee",
    "\xa0",
    "a\x1cb",
    "\x01",
    "&#45;",
    "v.loud",
]

_ASCII_SPACES = re.compile(r"[ \t\n\f\r]+")


def _folded(text: str) -> str:
    return " ".join(line for line in re.split(r"\r\n|\r|\n", text) if line)


def _voice(name: str) -> str:
    return _ASCII_SPACES.sub(" ", name).strip(" ")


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
        expected = _voice(name)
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
    ("<v Ann", "<v Ann", None),
    ("a\n \nb", "a   b", None),
    ("a\n\t\n\xa0\nNOTE b", "a \t \xa0 NOTE b", None),
    ("<i>Bob:</i> <v Ann>late voice", "Bob: late voice", None),
    ("&<b></b>amp;", "&amp;", None),
    ("<b\n>split</b>", "split", None),
    ("<v\nAnn>across lines", "across lines", "Ann"),
    ("  <b> padded </b>  ", "   padded   ", None),
    ("&#32;kept&#32;", " kept ", None),
    ("<v.loud-x Ann>x", "x", "Ann"),
    ("<v Ann  Lee>x", "x", "Ann Lee"),
    ("<v. Ann>x", "x", "Ann"),
    ("<v.a..b Ann>x", "x", "Ann"),
    ("<v.é.ü-1 Ann>x", "x", "Ann"),
    ("<v\tAnn\t \tLee\t>x", "x", "Ann Lee"),
    ("<v Ann &amp;&#32;&#9; Lee>x", "x", "Ann & Lee"),
    ("<v Ann\xa0Lee>x", "x", "Ann\xa0Lee"),
    ("<v\xa0Ann>x", "x", None),
    ("<v.a\xa0Ann>x", "x", None),
    ("<vx Ann>x", "x", None),
    ("<v Bob\xa0>x", "x", "Bob\xa0"),
    ("<v Bob&#32;>x", "x", "Bob"),
    ("<v>x", "x", None),
    ("<v >x", "x", None),
    ("<v &#32;>x", "x", None),
    ("<v &#1;>x", "x", "\x01"),
    ("<v Ann -&#45;>x", "x", "Ann --"),
    ("x<v Ann>y", "xy", None),
    ("&#1;&#x7F;&#x81;&#xFFFE;", "\x01\x7f\x81\ufffe", None),
    ("&#x80;&#0;&#xD800;&#x110000;", "€\ufffd\ufffd\ufffd", None),
    ("nul\x00here", "nul\ufffdhere", None),
    ("<v A\x00B>x", "x", "A\ufffdB"),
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


@pytest.mark.parametrize(
    "cue",
    [
        " <b>" * 250_000 + "x",
        "x" + "<b> " * 250_000,
        "<b>\n" * 250_000 + "x",
        "&#32;" * 250_000 + "x",
        "<v " + "&#32;" * 250_000 + ">x",
        "<v" + "." * 500_000 + " A>x",
        " \n" * 250_000 + "x",
    ],
    ids=range(7),
)
def test_hostile_cues_take_linear_time(cue: str) -> None:
    content = f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n{cue}\n"
    started = time.process_time()
    parsed = get_adapter("audio-transcription", "vtt").parse(content, validate=False)
    assert time.process_time() - started < 45
    assert parsed["segments"][0]["text"].strip() == "x"


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
@pytest.mark.parametrize(
    ("text", "name"), [("nul\x00here", None), ("\x00", None), ("hello", "Ann\x00"), ("hello", ""), ("hello", " \t\r\n")]
)
def test_export_refuses_what_webvtt_cant_hold(tmp_path: Path, how: str, text: str, name: str | None) -> None:
    adapter = get_adapter("audio-transcription", "vtt")
    path = tmp_path / ("refused.vtt.gz" if how == "gz" else "refused.vtt")
    with pytest.raises(ValueError, match="NUL|empty"):
        if how == "parse":
            adapter.export(_record(text, name), include_speakers=True)
        else:
            adapter.export_file(_record(text, name), path, include_speakers=True)
    assert not path.exists()
    if name is not None and "\x00" not in text:
        parsed = _read(tmp_path, how, _record(text, name))
        assert "speaker" not in parsed["segments"][0]


LATEST = 9_999_999_999 * 3600 + 3599.0


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
@pytest.mark.parametrize("seconds", [0.0, 0.0005, 59.9995, 3599.9995, 359999.999, 360000.0, 3.6e12, LATEST])
def test_times_come_back(tmp_path: Path, how: str, seconds: float) -> None:
    for include_speakers in (False, True):
        record = {
            "segments": [{"text": "x", "start_time": seconds, "end_time": seconds, "speaker": {"id": "a", "name": "A"}}]
        }
        segment = _read(tmp_path, how, record, include_speakers=include_speakers)["segments"][0]
        assert segment["start_time"] == segment["end_time"] == round(seconds, 3)


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
@pytest.mark.parametrize("seconds", [LATEST + 0.9999, LATEST + 1, 3.6e13 + 1, 9007199254740991.0])
@pytest.mark.parametrize("field", ["start_time", "end_time"])
def test_times_past_the_latest_are_refused(tmp_path: Path, how: str, seconds: float, field: str) -> None:
    record: dict[str, Any] = {"segments": [{"text": "x", "start_time": 1.0, "end_time": 2.0}]}
    record["segments"][0][field] = seconds
    adapter = get_adapter("audio-transcription", "vtt")
    path = tmp_path / ("late.vtt.gz" if how == "gz" else "late.vtt")
    with pytest.raises(ValueError, match="9999999999:59:59.999"):
        if how == "parse":
            adapter.export(record, validate=False)
        else:
            adapter.export_file(record, path, validate=False)
    assert not path.exists()


PIECES = ["a", "é", "-", "--", "->", "-->", "<", ">", "&", "&amp;", "&#45;", "&#1;", ";", "#", "v", "<v ", " ", "\t",
          "\n", "\r", "\xa0", "\x1c", "\u2028", "\x01", "\x7f", "\x81", "\ufffe", "\x00"]  # fmt: skip


@pytest.mark.parametrize("seed", range(4))
def test_any_text_and_name_come_back_or_are_refused(seed: int) -> None:
    adapter = get_adapter("audio-transcription", "vtt")
    rng = random.Random(seed)
    for _ in range(500):
        text = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 10)))
        name = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 6)))
        for include_speakers in (False, True):
            record = _record(text, name)
            refused = "\x00" in text or include_speakers and ("\x00" in name or not _voice(name))
            if refused:
                with pytest.raises(ValueError):
                    adapter.export(record, include_speakers=include_speakers)
                continue
            parsed = adapter.parse(adapter.export(record, include_speakers=include_speakers))
            assert [segment["text"] for segment in parsed["segments"]] == [_folded(text), "after"]
            speaker = {"id": _voice(name), "name": _voice(name)} if include_speakers else None
            assert parsed["segments"][0].get("speaker") == speaker


CUE_PIECES = ["a", " ", "\t", "&amp;", "&lt;", "&", "<", ">", "<b>", "</b>", "<c.y.z>", "<00:00:01.500>", "<v Bob>",
              "<v.loud-x Ann  Lee>", "<v. A>", "<v\tD\tE >", "<v &amp; Co>", "<v &#32;>", "<v &#1;>", "<v.a\xa0Z>",
              "<vx Q>", "<v>", "<v\nN>", "&#x26;", "&#1;", "&#x81;", "&#x80;", "&#0;", "&#xFFFE;", "&#xD800;",
              "&#x110000;", "&#00000065;", "&nbsp;", "&amp", "\x00", "-", "\n", "é", "<3", "&#", "&#x;"]  # fmt: skip


@pytest.mark.skipif(
    not hasattr(webvtt, "escape"), reason="webvtt-py reads cue text as the specification says from 0.9.0"
)
@pytest.mark.parametrize("seed", range(4))
def test_other_tools_files_read_as_webvtt_py_reads_them(seed: int) -> None:
    adapter = get_adapter("audio-transcription", "vtt")
    rng = random.Random(seed)
    for _ in range(500):
        cue = "".join(rng.choice(CUE_PIECES) for _ in range(rng.randint(1, 8)))
        cue = "\n".join(line for line in cue.split("\n") if line.strip()) or "x"
        content = f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n{cue}\n"
        caption = webvtt.from_string(content).captions[0]
        segment = adapter.parse(content, validate=False)["segments"][0]
        assert segment["text"] == caption.text.replace("\n", " ")
        assert segment.get("speaker") == (caption.voice and {"id": caption.voice, "name": caption.voice})


TIMING = "00:00:01.000 --> 00:00:02.000"


@pytest.mark.parametrize(
    ("content", "texts"),
    [
        (f"WEBVTT\n \n{TIMING}\na\n", ["a"]),
        (f"WEBVTT - Intro --> outro\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n\nWEBVTT x --> y\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n \nWEBVTT x --> y\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n\n{TIMING}\na\n \n{TIMING}\nb\n", ["a  ", "b"]),
        (f"WEBVTT\n\n \nNOTE c\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n\nNOTE c\n \nmore\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n\nNOTE c\nx --> y\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n \nNOTE c\nx --> y\n\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n\nNOTE c\n\t\n{TIMING}\na\n", ["a"]),
        (f"WEBVTT\n\n{TIMING}\na\n\n \t\n", ["a"]),
    ],
)
def test_lines_of_only_whitespace_dont_end_a_block(content: str, texts: list[str]) -> None:
    for text in (content, content.replace("\n", "\r\n")):
        parsed = get_adapter("audio-transcription", "vtt").parse(text)
        assert [segment["text"] for segment in parsed["segments"]] == texts


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (f"WEBVTT\n\n{TIMING}\na\n \nx --> y\n", "a bad timing on line 6"),
        (f"WEBVTT\nx --> y\n\n{TIMING}\na\n", "a bad timing on line 2"),
        (f"WEBVTT\n\n{TIMING}\na\n\nlost\n \n", "the block before line 8 has no timing"),
    ],
)
def test_malformed_blocks_are_still_refused(content: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        get_adapter("audio-transcription", "vtt").parse(content)


def _long(length: int) -> dict[str, Any]:
    full, rest = divmod(length + 1, 4097)
    texts = ["x" * 4096] * full + (["x" * (rest - 1)] if rest else [])
    return {"segments": [{"text": text, "start_time": 1.0, "end_time": 2.0} for text in texts]}


@pytest.mark.parametrize("how", ["parse", "file", "gz"])
def test_text_too_long_to_read_back_is_refused(tmp_path: Path, how: str) -> None:
    assert len(_read(tmp_path, how, _long(_MAX_TEXT))["text"]) == _MAX_TEXT
    adapter = get_adapter("audio-transcription", "vtt")
    with pytest.raises(ValueError, match="over 524288 characters"):
        adapter.export(_long(_MAX_TEXT + 1))
    parsed = adapter.parse(adapter.export(_long(_MAX_TEXT + 1), validate=False), validate=False)
    assert len(parsed["text"]) == _MAX_TEXT + 1


@pytest.mark.parametrize("version", oatschema.available_versions())
def test_the_text_limit_is_the_schemas(version: str) -> None:
    schema = oatschema.get_schema("audio-transcription", version)
    assert schema["properties"]["text"]["maxLength"] == _MAX_TEXT
