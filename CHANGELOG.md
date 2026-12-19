# Changelog

## 0.2.1 (unreleased)

### Fixed

- With webvtt-py 0.9.0, WebVTT text didn't come back as it was written. `to_vtt` with `include_speakers=True` wrote `&`, `<` and `>` in text as they are, so `AT&T <3 <b>bold</b>` was read back as `AT&T bold`, and text with `-->` raised `ValueError`. `from_vtt` decoded character references twice, in text and voice names, so `&amp;amp;` was read as `&` instead of `&amp;`. webvtt-py 0.6.0 to 0.8.0 weren't affected. `to_vtt` and `from_vtt` now give the same results on every webvtt-py version from 0.6.0.
- `to_vtt` with `include_speakers=True` writes a speaker's name ending in `--`, such as `Ann --`, with its last `-` as `&#45;`, so it reads back as written. 0.2.0 raised `ValueError`.
- `to_vtt` raises `ValueError` for a time of 10,000,000,000 hours or more, which webvtt-py can't read back. 0.2.0 raised webvtt-py's `MalformedCaptionError` for these times, which isn't a `ValueError` on webvtt-py 0.6.0.

### Changed

- `to_vtt` keeps whitespace in text as written, except that line breaks read back as spaces and empty lines are left out. 0.2.0 trimmed text, left out lines of only whitespace, and turned characters such as U+2028 and form feed into line breaks.
- `to_vtt` raises `ValueError` for over 524,288 characters of text in all, counting a space between segments, because the record read back would be invalid. `validate=False` still exports it. 0.2.0 wrote a file that `from_vtt` refused.
- `to_vtt` raises `ValueError` for a NUL character in text or, with `include_speakers=True`, in a speaker's name. A WebVTT reader turns NUL into U+FFFD, so the text couldn't come back as written. 0.2.0 wrote it.
- `to_vtt` with `include_speakers=True` raises `ValueError` for a speaker's name that is empty, or only spaces, tabs and line breaks. 0.2.0 wrote `<v >`, which reads back with no speaker.
- `to_vtt` folds only spaces, tabs and line breaks in a speaker's name into single spaces, as WebVTT readers do, and keeps other whitespace, such as a no-break space, as written. 0.2.0 folded every kind of whitespace.
- `from_vtt` reads captions as the WebVTT specification says, on every webvtt-py version, with one exception: a `<` with no `>` after it is kept as text, so `a < b` reads as `a < b`, where the specification drops the rest of the caption. These cases read differently from 0.2.0 with webvtt-py 0.6.0 to 0.8.0:
  - Only an empty line ends a caption or a `NOTE`. 0.2.0 refused many files with a line of only spaces or tabs in one.
  - Whitespace at the ends of a caption's text is kept. 0.2.0 trimmed it.
  - A tag broken across lines is a tag: `<b` then `>split</b>` on the next line reads as `split`, not `<b >split`. A voice span written that way gives the speaker.
  - A character reference split by a tag isn't decoded: `&<b></b>amp;` reads as `&amp;`, not `&`.
  - A character reference to a control character or a noncharacter, such as `&#1;`, `&#x81;` or `&#xFFFE;`, gives that character instead of nothing.
  - A NUL character reads as U+FFFD, as it already did with webvtt-py 0.9.0.
  - A voice span's classes can hold any character, and can be empty: `<v.loud-x Ann>` and `<v. Ann>` give the speaker `Ann`, not none.
  - Each run of spaces, tabs and line breaks in a voice name becomes one space, and the name is trimmed, after its character references are decoded: `<v Ann  Lee>` gives `Ann Lee`, and `<v Ann&#32;>` gives `Ann`. Other whitespace, such as a no-break space at the end of a name, is kept.
  - Only a space, tab or line break ends a voice span's tag name, so `<v Ann>` written with a no-break space after `v` gives no speaker, not `Ann`.
  - A voice name that is empty once its character references are decoded, such as `<v &#32;>`, gives no speaker, not a speaker named ` `.

## 0.2.0 (2026-11-07)

**Pin:** `oatschema-adapters>=0.2,<0.3`. It needs `oatschema[validate]>=0.9.0.0,<0.10`, `webvtt-py>=0.6.0` and Python 3.11 or later.

### Breaking

- With no `schema_version`, records are validated at OATS 0.9.0. For `audio-transcription` and `document-extraction`, the only change from 0.8.0 is that every number is bounded within ±9007199254740991, so a 0.8.0 record exports the same bytes unless it has a number beyond that. Pass `schema_version` to validate at an older version.
- From `oatschema` 0.9.0.0, at every schema version, a string or key with an unpaired surrogate, and a malformed `date-time`, are invalid. So a stored record with one no longer exports, and text with bad UTF-16 no longer imports. `validate=False` still skips validation.
- Parsers run `oatschema.check_numbers`. A bad number in an optional property, such as an hOCR `x_wconf` of 150, is now dropped and reported instead of failing validation. Pass `on_bad_number="raise"` to reject the record.
- Parsers refuse, with `ValueError`, numbers a double can't hold without rounding (`nan`, `inf`, `1e400`, `1e-400`, `1.00000000000000001`), with or without `validate`.
- Document TSV and hOCR raise `ValueError` for a box, score or polygon that isn't a number or valid JSON, and document TSV for a page number that isn't a whole number. hOCR also raises for a repeated or incomplete `bbox` or `x_wconf`, and for two sizes for one page. They used to ignore these.
- `from_vtt` raises `ValueError` for a line with `-->` that isn't a timing it can read, and for a block with no timing, other than the header and `NOTE`, `STYLE` and `REGION` blocks. These used to vanish. `from_md` raises for a line whose time isn't one, such as `**[Music - intro]** la la`, which used to become text.
- `from_srt` reads SRT itself instead of through `srt.parse`, whose time grew steeply on hostile input. It reads what `srt.parse` did, and raises `ValueError` for a time that is out of range or has more than three digits of a second. Its messages give a line number. A line like `nan --> inf` after a caption stays caption text, as before.
- Document TSV output changes for records with polygon or multi-polygon blocks: a new last `polygon` column, and those blocks' box columns hold their bounding box. Other records export the same bytes.
- Audio TSV with `include_speakers=True` gains a last `speaker_id` column if a speaker's id differs from its name, and `from_tsv` reads it. Other records export the same bytes.
- `from_md` reads the frontmatter's `language`, `duration`, `score_explanation`, `track_id` and `attributes`, and its `producer` unless you pass one. `producer` now defaults to `None`, and to `"md-adapter"` if there is no frontmatter producer. Frontmatter that 0.1.0 ignored can now fail the parse: a value the schema refuses, such as `language: en` or `track_id: 3`, raises `ValidationError`, and a `duration` that isn't a number, such as `1:23:45`, or `attributes` that aren't JSON values, raises `ValueError`.
- Document Markdown renders a record with no blocks, such as an image-only PDF's, as "No content extracted from this document." instead of raising `ValueError`. Plain text, TSV and hOCR still raise.
- `parse_file` stops at `max_size` (256 MiB by default) and raises `ValueError`.
- With or without `validate`, tables are limited to 100,000 rows and 256 cells in a row, with no repeated column among those read; SRT, WebVTT and Markdown to 100,000 segments; hOCR to 100,000 blocks, pages and open elements; and JSON to 4,000,000 commas and opening brackets, 64 levels and 1,024 characters in a key. Errors no longer quote the content at length.
- `list_schemas()` now returns all 12 OATS schemas, because each has a `json` adapter. Registering your own `json` format for one of them now needs `replace=True`.

### Added

- A `json` adapter for every OATS schema. Export is the record as JSON text. Parsing checks its numbers and validates it, and refuses `NaN`, `Infinity`, a key repeated in an object, and excessive nesting.
- `export_file` and `parse_file` take a path as well as a file object. A path ending in `.gz` is compressed or decompressed, for every format, including `.json.gz`.
- `ParsedRecord`, what parsers now return: a dict with `dropped` and `converted`.
- `on_bad_number` on every parser, and `include_speakers` on `from_srt`.
- `Adapter.export_options` and `Adapter.parse_options`, lists of `AdapterOption`, for help text.
- The README lists what each format holds, and warns about Excel's 15 digits.

### Fixed

- `to_tsv` then `from_tsv` is lossless for `polygon` and `multi_polygon` blocks.
- A small hostile hOCR, TSV, SRT, JSON or `.gz` file can no longer take unbounded time or memory. An invalid audio or document record with more than 250,000 values is checked a group of segments or blocks at a time, so its bad numbers are still dropped and reported. One with no segments or blocks, with more than 125,000 values outside them, or with a segment or block too large to check with them, and an invalid record of another schema that large, is rejected without dropping anything, and without saying where it is invalid.
- hOCR widths, heights and scores are computed exactly, then stored as the nearest double: `bbox 0.1 0.2 0.3 0.4` gives a width of 0.2. SRT, WebVTT and Markdown times are computed exactly, and a time a double can't hold is refused.

## 0.1.0 (2026-10-31)

First release.

- Exporters for `audio-transcription` (SRT, WebVTT, Markdown, plain text and TSV) and `document-extraction` (HTML, hOCR, Markdown, plain text and TSV) records, with parsers for every format except document HTML and Markdown.
- Records are validated with `oatschema`, against the newest bundled schema version or the one passed as `schema_version`.
- `register_adapter` adds adapters for other schemas and formats to the same registry.
- Carries over the OATS adapters of `dorsalhub-adapters` 0.4.3, with bare schema names (no `open/` prefix), keyword-only options, and fixes to TSV, WebVTT, Markdown and hOCR output and parsing.
