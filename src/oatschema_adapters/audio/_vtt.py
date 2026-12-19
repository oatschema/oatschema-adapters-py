# SPDX-FileCopyrightText: 2026 The OATS Authors
# SPDX-License-Identifier: Apache-2.0

import html
import re
from typing import Any, Literal

import webvtt

from oatschema_adapters._numbers import MAX_ITEMS
from oatschema_adapters._options import checked, shorten
from oatschema_adapters._parsed import ParsedRecord
from oatschema_adapters._validation import check_record, finish_parse
from oatschema_adapters.audio._time import clock, parse_clock

_COMMENT = re.compile(r"(?:NOTE|STYLE|REGION)(?:[ \t]|$)")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_STAMP = r"(?:[0-9]+:)?[0-9]{1,2}:[0-9]{1,2}\.[0-9]{1,3}"
_TIMING = re.compile(rf"\s*{_STAMP}\s*-->\s*{_STAMP}(?:\s.*)?")
_ASCII_SPACES = re.compile(r"[ \t\n\f\r]+")
_START_TAG = re.compile(r"([^ \t\n\f\r]*)[ \t\n\f\r]*(.*)", re.DOTALL)
_NUMERIC_REFERENCE = re.compile(r"&#([xX][0-9a-fA-F]+|[0-9]+);?")
_MAX_HOUR_DIGITS = 10
_MAX_TEXT = 524_288


def _timing_lines(content: str) -> int:
    timings = found = 0
    first = previous = ""
    in_comment = False
    for number, line in enumerate([*_LINE_BREAK.split(content.removeprefix("\ufeff")), ""]):
        if not line:
            if first and not found and not first.startswith("WEBVTT") and not _COMMENT.match(first):
                raise ValueError(f"Failed to parse WebVTT content: the block before line {number + 1} has no timing")
            timings += found
            found = 0
            first = previous = ""
            continue
        if not previous.strip():
            in_comment = _COMMENT.match(line) is not None
        is_title = not previous.strip() and line.startswith("WEBVTT")
        if not first and line.strip():
            first = line
        if _TIMING.fullmatch(line):
            found += 1
        elif "-->" in line and not in_comment and not is_title:
            raise ValueError(f"Failed to parse WebVTT content: a bad timing on line {number + 1}")
        previous = line
    return timings


def _text_lines(text: str) -> list[str]:
    if "\x00" in text:
        raise ValueError("A segment's text has a NUL character, which WebVTT can't hold.")
    return [line for line in _LINE_BREAK.split(text) if line]


def _voice(name: str) -> str:
    if "\x00" in name:
        raise ValueError("A speaker's name has a NUL character, which WebVTT can't hold.")
    folded = _ASCII_SPACES.sub(" ", name).strip(" ")
    if not folded:
        raise ValueError(
            "A speaker's name is empty or only spaces, tabs and line breaks, which a WebVTT voice span can't hold."
        )
    escaped = html.escape(folded, quote=False)
    return escaped[:-1] + "&#45;" if escaped.endswith("--") else escaped


def _timing(seconds: float) -> str:
    stamp = clock(seconds)
    if len(stamp.partition(":")[0]) > _MAX_HOUR_DIGITS:
        raise ValueError(f"A time of {seconds} seconds is past 9999999999:59:59.999, the latest WebVTT time read back.")
    return stamp


def _text_parts(cue_text: str) -> list[str]:
    parts = []
    pos = 0
    while True:
        start = cue_text.find("<", pos)
        end = cue_text.find(">", start + 1) if start >= 0 else -1
        if end < 0:
            break
        parts.append(cue_text[pos:start])
        pos = end + 1
    parts.append(cue_text[pos:])
    return [part.replace("\n", " ") for part in parts if part]


def _plain_text(cue_text: str) -> str:
    return "".join(_decoded(part) for part in _text_parts(cue_text))


def _character(match: re.Match[str]) -> str:
    digits = match[1]
    base, most = 10, 7
    if digits[0] in "xX":
        digits, base, most = digits[1:], 16, 6
    digits = digits.lstrip("0")
    if len(digits) > most:
        return "\ufffd"
    value = int(digits or "0", base)
    return html.unescape(f"&#{value};") or chr(value)


def _decoded(text: str) -> str:
    parts = []
    pos = 0
    for match in _NUMERIC_REFERENCE.finditer(text):
        parts.append(html.unescape(text[pos : match.start()]))
        parts.append(_character(match))
        pos = match.end()
    parts.append(html.unescape(text[pos:]))
    return "".join(parts)


def _voice_name(cue_text: str) -> str | None:
    end = cue_text.find(">") if cue_text.startswith("<") else -1
    if end < 0:
        return None
    match = _START_TAG.match(cue_text[1:end])
    if match is None or match[1].split(".")[0] != "v":
        return None
    name = _ASCII_SPACES.sub(" ", _decoded(match[2])).strip(" ")
    return name or None


@checked
def to_vtt(
    record: dict[str, Any],
    *,
    validate: bool = True,
    schema_version: str | None = None,
    include_speakers: bool = False,
) -> str:
    """Convert an ``audio-transcription`` record to WebVTT captions, one per segment.

    Times are rounded to the nearest millisecond. ``&``, ``<`` and ``>`` in text and speaker names are written as
    character references, and empty lines in text are removed, so no text can end a caption or start another. As in
    every WebVTT reader, each run of spaces, tabs and line breaks in a speaker's name becomes one space, and the name
    is trimmed.

    Args:
        record: The record to convert.
        validate: Validate the record before converting it.
        schema_version: The schema version to validate against, such as ``"0.9.0"``. Defaults to the newest.
        include_speakers: Mark each caption with its speaker's name, as a ``<v Name>`` voice span.

    Raises:
        ValueError: The record has no segments, has text with a NUL character, has a time of 10,000,000,000 hours or
            more, or, unless ``validate`` is false, has over 524,288 characters of text in all. With
            ``include_speakers``, also if a speaker's name has a NUL character, or is empty or only spaces, tabs and
            line breaks.
        oatschema.ValidationError: The record doesn't conform to the schema.
    """
    check_record(record, "audio-transcription", validate=validate, version=schema_version)

    segments = record.get("segments", [])
    if not segments:
        raise ValueError("The provided record does not contain any 'segments'.")

    captions = []
    length = len(segments) - 1
    for segment in segments:
        lines = _text_lines(segment["text"])
        length += len(" ".join(lines))
        if validate and length > _MAX_TEXT:
            raise ValueError(
                f"The segments' text is over {_MAX_TEXT} characters in all, more than a record read back can hold. "
                "Pass validate=False to export it anyway."
            )
        text = html.escape("\n".join(lines), quote=False)
        if include_speakers:
            speaker = segment.get("speaker")
            if speaker and "name" in speaker:
                text = f"<v {_voice(speaker['name'])}>{text}"
        timing = f"{_timing(segment['start_time'])} --> {_timing(segment['end_time'])}"
        captions.append(f"{timing}\n{text}\n" if text else f"{timing}\n")

    return "WEBVTT\n\n" + "\n".join(captions)


@checked
def from_vtt(
    vtt_content: str,
    *,
    producer: str = "vtt-adapter",
    validate: bool = True,
    schema_version: str | None = None,
    on_bad_number: Literal["drop", "raise"] = "drop",
) -> ParsedRecord:
    """Parse WebVTT captions into an ``audio-transcription`` record, with one segment per caption.

    A voice span (``<v Name>``) at the start of a caption becomes the segment's speaker. WebVTT has nowhere to hold
    a speaker's id, so the id is the name. Cue text is read as the WebVTT specification says: tags are removed,
    character references such as ``&amp;`` are decoded, and a NUL character becomes U+FFFD. The one exception is a
    ``<`` with no ``>`` after it, which is kept as text. Line breaks in text become spaces.

    Args:
        vtt_content: The WebVTT text.
        producer: The record's ``producer``.
        validate: Check the record's numbers and validate it before returning it.
        schema_version: The schema version to validate against. Defaults to the newest.
        on_bad_number: What ``oatschema.check_numbers`` does with a bad number in an optional property: ``"drop"``
            removes it and reports it in the result's ``dropped``, and ``"raise"`` rejects the record.

    Raises:
        ValueError: The content isn't valid WebVTT, has more than 100,000 captions, has a timing it can't read, or
            has a block with no timing, other than the header and ``NOTE``, ``STYLE`` and ``REGION`` blocks.
        oatschema.ValidationError: The parsed record doesn't conform to the schema.
    """
    timings = _timing_lines(vtt_content)
    if timings > MAX_ITEMS:
        raise ValueError(f"Failed to parse WebVTT content: more than {MAX_ITEMS} captions")

    problem = None
    try:
        vtt = webvtt.from_string(vtt_content)
    except Exception as error:
        problem = shorten(str(error), 200)
    if problem:
        raise ValueError(f"Failed to parse WebVTT content: {problem}")

    if len(vtt.captions) != timings:
        raise ValueError("Failed to parse WebVTT content: its captions don't match its timing lines")

    segments = []
    texts = []
    for caption in vtt.captions:
        cue_text = caption.raw_text.replace("\x00", "\ufffd")
        text = _plain_text(cue_text)
        segment: dict[str, Any] = {
            "text": text,
            "start_time": parse_clock(caption.start),
            "end_time": parse_clock(caption.end),
        }
        name = _voice_name(cue_text)
        if name:
            segment["speaker"] = {"id": name, "name": name}
        segments.append(segment)
        texts.append(text)

    record = {"producer": producer, "text": " ".join(texts), "segments": segments}
    return finish_parse(
        record, "audio-transcription", validate=validate, version=schema_version, on_bad_number=on_bad_number
    )
