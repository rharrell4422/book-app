"""Title normalization / re-formatting for the `/series/{id}/normalize_titles`
endpoint.

NS-3: this is UI-facing re-formatting (producing a title meant to be read
by a person), not an identity key -- do not use this module's output for
matching/dedup. See discovery_text.py's module docstring for how this
relates to the two identity-matching normalizers it's deliberately kept
separate from (discovery_text.core_title_key/bare_title_key and
services/identity.py's _normalize_title_for_identity).
"""

import re
from datetime import datetime

import models
from services.identity import _is_upcoming_future_book

TITLE_NORMALIZATION_MODES = {"keep_original", "clean_up", "new_clean_title", "match_other_titles"}

# Matches generic marketing-blurb subtitles that mention "LitRPG" with filler
# descriptor words on either side (e.g. "An Epic Fantasy LitRPG Adventure",
# "A LitRPG Apocalypse", "LitRPG Novel"). Uses a lookahead for the trailing
# "(Series Name Book #)"/end-of-string boundary instead of consuming it, so
# it still fires when that suffix follows -- which is the common case for
# real titles, not the rare one.
_LITRPG_FILLER_SUBTITLE_RE = re.compile(
    r":\s*(?P<article>(?:a|an)\s+)?"
    r"(?:(?:epic|fantasy|adventures?|novels?|sagas?|apocalyptic|apocalypse|progression(?:\s+fantasy)?)\s+)*"
    r"litrpg"
    r"(?:\s+(?:adventures?|novels?|sagas?|apocalyptic|apocalypse|epic|fantasy|progression(?:\s+fantasy)?))*"
    r":?(?=\s*(?:\([^)]*\))?\s*$)",
    flags=re.IGNORECASE,
)


def _strip_litrpg_filler_subtitle(title: str) -> str:
    def _replace(match: re.Match) -> str:
        return ": A LitRPG" if match.group("article") else ": LitRPG"

    return _LITRPG_FILLER_SUBTITLE_RE.sub(_replace, title)


def normalize_title_normalization_mode(value: str | None) -> str | None:
    if value is None:
        return "keep_original"
    cleaned = str(value).strip().lower()
    if cleaned == "off":
        return "keep_original"
    if cleaned == "book_name":
        return "clean_up"
    if cleaned == "book_name_series":
        return "new_clean_title"
    if cleaned == "series_name_book":
        return "match_other_titles"
    if cleaned == "safe":
        return "clean_up"
    if cleaned == "series_consistent":
        return "match_other_titles"
    return cleaned if cleaned in TITLE_NORMALIZATION_MODES else None


def _format_book_number(value: float | int | None) -> str:
    if value is None:
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number.is_integer():
        return str(int(number))
    return str(number)


def _extract_book_number_from_title(title: str) -> float | None:
    match = re.search(r"\bbook\s+(\d+(?:\.\d+)?)\b", title or "", flags=re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1))
    except (TypeError, ValueError):
        return None


def _normalize_title_cleanup_only(raw_title: str, *, collapse_litrpg: bool = True) -> str:
    title = str(raw_title or "").strip()
    if not title:
        return ""

    title = re.sub(r"\s+ebook\s*$", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s+kindle\s+edition\s*$", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s*\(unabridged\)\s*$", "", title, flags=re.IGNORECASE)
    title = re.sub(r":\s*", ": ", title)
    title = re.sub(r"\(\s+", "(", title)
    title = re.sub(r"\s+\)", ")", title)
    title = re.sub(r"\s{2,}", " ", title)

    if collapse_litrpg:
        title = _strip_litrpg_filler_subtitle(title).strip()

    return re.sub(r"\s{2,}", " ", title).strip()


def _normalize_title_clean_up(raw_title: str, series_name: str | None = None) -> str:
    title = _normalize_title_cleanup_only(raw_title)
    if not title:
        return ""

    title = re.sub(r":\s*:", ": ", title)

    repeated_pattern = re.compile(r"^(.*?):\s*\((book\s+[^)]+)\)\s*:\s*\(([^)]*\bbook\s*\d+[^)]*)\)\s*$", flags=re.IGNORECASE)
    repeated_match = repeated_pattern.match(title)
    if repeated_match:
        stem = str(repeated_match.group(1) or "").strip()
        book_word = str(repeated_match.group(2) or "").strip()
        suffix = str(repeated_match.group(3) or "").strip()
        return re.sub(r"\s{2,}", " ", f"{stem}: {book_word} ({suffix})").strip()

    clean_series_name = str(series_name or "").strip()
    if clean_series_name:
        escaped = re.escape(clean_series_name)
        title = re.sub(rf"^({escaped})\s*:\s*{escaped}\s*", r"\1: ", title, flags=re.IGNORECASE).strip()

    return title


def _normalize_title_book_name_only(raw_title: str) -> str:
    cleaned = _normalize_title_cleanup_only(raw_title)
    if not cleaned:
        return ""

    stripped = re.sub(r"\s*:\s*\([^)]*\)\s*$", "", cleaned, flags=re.IGNORECASE)
    stripped = re.sub(r"\s*:\s*.*$", "", stripped, flags=re.IGNORECASE)
    stripped = re.sub(r"\s+[-–]\s+.*$", "", stripped, flags=re.IGNORECASE)
    stripped = stripped.strip()
    return stripped or cleaned


def _normalize_title_new_clean(raw_title: str, series_name: str | None = None, book_number: float | int | None = None) -> str:
    cleaned = _normalize_title_clean_up(raw_title, series_name)
    if not cleaned:
        return ""

    inferred_book_number = _extract_book_number_from_title(cleaned)
    resolved_number = book_number if book_number is not None else inferred_book_number

    inferred_series = ""
    inferred_series_match = re.search(r"\(\s*([^()]*?)\s+book\s*\d+(?:\.\d+)?\s*\)\s*$", cleaned, flags=re.IGNORECASE)
    if inferred_series_match:
        inferred_series = str(inferred_series_match.group(1) or "").strip()

    clean_series_name = str(series_name or inferred_series or "").strip()
    if not clean_series_name or resolved_number is None:
        return _normalize_title_book_name_only(cleaned)

    pretty_number = _format_book_number(resolved_number)
    core_title = _normalize_title_book_name_only(cleaned)
    return re.sub(r"\s{2,}", " ", f"{core_title} ({clean_series_name} Book {pretty_number})").strip()


# ``Title: (Series Book N)`` — colon immediately before the series parenthesis.
_COLON_PAREN_SUFFIX_RE = re.compile(
    r":\s*\([^)]*\bbook\s*\d+(?:\.\d+)?[^)]*\)\s*$",
    flags=re.IGNORECASE,
)
# Any trailing ``(… Book N)``, with or without that colon.
_ANY_PAREN_SUFFIX_RE = re.compile(
    r"\([^)]*\bbook\s*\d+(?:\.\d+)?[^)]*\)\s*$",
    flags=re.IGNORECASE,
)
# The suffix plus the separator in front of it, so the book-title stem keeps
# its own subtitle ("Rexus: Side Quest: (Series Book 3)" -> "Rexus: Side Quest").
_TRAILING_SERIES_BOOK_SUFFIX_RE = re.compile(
    r"(?::\s*|\s+)\([^)]*\bbook\s*\d+(?:\.\d+)?[^)]*\)\s*$",
    flags=re.IGNORECASE,
)
_SERIES_LABEL_RE = re.compile(
    r"\(\s*([^()]*)\s+book\s+\d+(?:\.\d+)?\s*\)\s*$",
    flags=re.IGNORECASE,
)
# Omnibus rows ("Books 13-18") are one entry covering a range. They are not
# a single "Book N" and should not be rewritten to look like one.
_BOOK_RANGE_RE = re.compile(r"\bbooks\s+\d+\s*[-–]\s*\d+\b", flags=re.IGNORECASE)


def _collapse_ws(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _series_label_from_title(title: str) -> str:
    match = _SERIES_LABEL_RE.search(title or "")
    if not match:
        return ""
    return _collapse_ws(match.group(1))


def _undoubled_series_label(label: str) -> str:
    return re.sub(r"\s+book$", "", label, flags=re.IGNORECASE).strip()


_SUFFIX_NUMBER_RE = re.compile(
    r"\(\s*[^()]*\bbook\s+(\d+(?:\.\d+)?)\s*\)\s*$",
    flags=re.IGNORECASE,
)


def _dominant_number_style(books: list["models.Book"], pattern: str) -> str:
    """``integer`` writes Book 9; ``decimal`` writes Book 9.0.

    Mara Brent's titles say "Book 1", so a downloaded "Book 9.0" follows
    them. A series that already writes "Book 2.0" on every volume keeps
    the decimal.
    """
    if pattern not in {"colon_paren", "space_paren"}:
        return "integer"

    decimal = 0
    integer = 0
    for book in books or []:
        title = str(getattr(book, "title", "") or "").strip()
        if pattern == "colon_paren":
            if not _COLON_PAREN_SUFFIX_RE.search(title):
                continue
        elif _COLON_PAREN_SUFFIX_RE.search(title) or not _ANY_PAREN_SUFFIX_RE.search(title):
            continue
        match = _SUFFIX_NUMBER_RE.search(title)
        if not match:
            continue
        if "." in match.group(1):
            decimal += 1
        else:
            integer += 1

    return "decimal" if decimal > integer else "integer"


def _format_matched_book_number(value: float | int | None, style: str) -> str:
    pretty = _format_book_number(value)
    if style == "decimal" and pretty and "." not in pretty:
        return f"{pretty}.0"
    return pretty


def _infer_series_title_pattern(books: list["models.Book"]) -> str:
    """Dominant shape used by match_other_titles.

    colon_paren: ``Title: (Series Book N)``
    space_paren: ``Title (Series Book N)``
    title_only: no ``(… Book N)`` suffix

    The colon form wins only when it is strictly more common than the space
    form, so a series that already omits the colon is left alone. A tie
    between "has a suffix" and "title only" still prefers the suffix.
    """
    colon_paren = 0
    space_paren = 0
    title_only = 0

    for book in books or []:
        title = str(getattr(book, "title", "") or "").strip()
        if not title:
            continue
        if _COLON_PAREN_SUFFIX_RE.search(title):
            colon_paren += 1
        elif _ANY_PAREN_SUFFIX_RE.search(title):
            space_paren += 1
        else:
            title_only += 1

    suffix_total = colon_paren + space_paren
    if title_only > suffix_total:
        return "title_only"
    if colon_paren > space_paren:
        return "colon_paren"
    # Suffix present, or no titles at all (legacy with_suffix default).
    if suffix_total > 0 or title_only == 0:
        return "space_paren"
    return "title_only"


def _dominant_series_label(books: list["models.Book"], pattern: str) -> str:
    """Series wording inside the dominant suffix, taken from the titles
    themselves. The stored series name is sometimes dirtier than the
    wording the rest of the series already uses ("… Book )" vs "… Files").
    """
    if pattern not in {"colon_paren", "space_paren"}:
        return ""

    counts: dict[str, int] = {}
    for book in books or []:
        title = str(getattr(book, "title", "") or "").strip()
        if pattern == "colon_paren":
            if not _COLON_PAREN_SUFFIX_RE.search(title):
                continue
        elif _COLON_PAREN_SUFFIX_RE.search(title) or not _ANY_PAREN_SUFFIX_RE.search(title):
            continue
        label = _series_label_from_title(title)
        if not label:
            continue
        counts[label] = counts.get(label, 0) + 1

    if not counts:
        return ""
    winner = max(counts.items(), key=lambda item: item[1])[0]
    # "(The World Book Book 20)" is correct when every title uses it: the
    # series name itself ends in Book. "(The Realms Book Book 9)" is a
    # duplicate only when other titles already say "(The Realms Book 9)".
    shorter = _undoubled_series_label(winner)
    shorter_count = counts.get(shorter, 0)
    total = sum(counts.values())
    if shorter and shorter != winner and shorter_count >= 2 and shorter_count * 4 >= total:
        return shorter
    return winner


def _strip_redundant_series_parentheses(title: str, series_label: str) -> str:
    target = _collapse_ws(series_label).casefold()
    if not target:
        return title

    def _replace(match: re.Match) -> str:
        inner = _collapse_ws(match.group(1)).casefold()
        if inner == target:
            return ""
        return match.group(0)

    return re.sub(r"\(([^)]*)\)", _replace, title)


def _strip_unclosed_series_tail(title: str, series_label: str) -> str:
    """Drop a dangling "(Series Book 4:" left behind when the source title
    was missing the closing parenthesis on a repeated suffix.
    """
    target = _collapse_ws(series_label).casefold()
    if not target or title.count("(") == title.count(")"):
        return title
    idx = title.rfind("(")
    inner = _collapse_ws(title[idx + 1 :]).casefold()
    if inner.startswith(target):
        return title[:idx]
    return title


def _core_title_for_series_match(raw_title: str, series_label: str) -> str:
    # Spacing only. LitRPG-subtitle collapsing belongs to clean_up; running
    # it here rewrites a series whose titles already share one pattern.
    title = _normalize_title_cleanup_only(raw_title, collapse_litrpg=False)
    if not title:
        return ""
    title = re.sub(r"\s+:", ":", title)
    title = _TRAILING_SERIES_BOOK_SUFFIX_RE.sub("", title)
    title = _strip_redundant_series_parentheses(title, series_label)
    title = _strip_unclosed_series_tail(title, series_label)
    title = _collapse_ws(title).strip(" :,-")
    title = re.sub(r":\s*:", ": ", title).strip()
    return title


def _render_matched_series_title(
    core: str,
    series_label: str,
    book_number: float | int | None,
    pattern: str,
    number_style: str = "integer",
) -> str:
    pretty_number = _format_matched_book_number(book_number, number_style)
    if not core or not series_label or not pretty_number or pattern == "title_only":
        return core
    suffix = f"({series_label} Book {pretty_number})"
    if pattern == "space_paren":
        return _collapse_ws(f"{core} {suffix}")
    return _collapse_ws(f"{core}: {suffix}")


def _normalize_title_for_mode(
    raw_title: str,
    mode: str,
    series_name: str | None,
    book_number: float | int | None,
    books: list["models.Book"],
) -> str:
    raw = str(raw_title or "").strip()
    if not raw or mode == "keep_original":
        return raw

    if mode == "clean_up":
        return _normalize_title_clean_up(raw, series_name)

    if mode == "new_clean_title":
        return _normalize_title_new_clean(raw, series_name, book_number)

    # match_other_titles, and any unrecognized mode that falls through to it.
    # Keep the separator the rest of the series actually uses. Rebuilding
    # through new_clean always drops the colon, which rewrites a series
    # whose dominant form is "Title: (Series Book N)".
    pattern = _infer_series_title_pattern(books)
    cleaned = _normalize_title_clean_up(raw, series_name)
    if _BOOK_RANGE_RE.search(raw):
        return raw
    if pattern == "title_only":
        return _normalize_title_book_name_only(cleaned)

    label = (
        _dominant_series_label(books, pattern)
        or str(series_name or "").strip()
        or _series_label_from_title(raw)
    )
    resolved_number = book_number if book_number is not None else _extract_book_number_from_title(raw)
    core = _core_title_for_series_match(raw, label)
    if not core or not label or resolved_number is None:
        return _normalize_title_book_name_only(cleaned)
    number_style = _dominant_number_style(books, pattern)
    return _render_matched_series_title(core, label, resolved_number, pattern, number_style)


def _apply_custom_title_pattern(
    pattern: str | None,
    original_title: str,
    series_name: str | None,
    book_number: float | int | None,
    book_subtitle: str | None,
) -> str:
    clean_pattern = str(pattern or "").strip()
    book_title = _normalize_title_book_name_only(original_title)
    if not clean_pattern:
        return book_title

    inferred_subtitle = ""
    cleaned_original = _normalize_title_cleanup_only(original_title)
    without_suffix = re.sub(r"\s*\([^)]*\bbook\s*\d+(?:\.\d+)?[^)]*\)\s*$", "", cleaned_original, flags=re.IGNORECASE).strip()
    if ":" in without_suffix:
        inferred_subtitle = str(without_suffix.split(":", 1)[1] or "").strip()
    elif " - " in without_suffix:
        inferred_subtitle = str(without_suffix.split(" - ", 1)[1] or "").strip()

    resolved_subtitle = str(book_subtitle or inferred_subtitle or "").strip()

    replacements = {
        "{series_name}": str(series_name or "").strip(),
        "{book_number}": _format_book_number(book_number),
        "{book_title}": book_title,
        "{book_subtitle}": resolved_subtitle,
        "{original_title}": str(original_title or "").strip(),
    }

    rendered = clean_pattern
    for token, value in replacements.items():
        rendered = rendered.replace(token, value)

    # Cleans up artifacts left behind when a token (most often
    # {book_subtitle} or {series_name}) substitutes to an empty string --
    # e.g. "Title - ", "Title ()", or "Title ( Book 2)" -- without requiring
    # the author to write conditional template syntax.
    rendered = re.sub(r"\(\s+", "(", rendered)
    rendered = re.sub(r"\(\s*\)", "", rendered)
    rendered = re.sub(r"\s+([,;:.!?])", r"\1", rendered)
    rendered = re.sub(r"\s{2,}", " ", rendered)
    rendered = rendered.strip(" -,:;")

    return rendered or book_title


def normalize_series_book_titles(db, series, books: list["models.Book"], payload) -> dict:
    """Apply a title-normalization mode/pattern across every book in a
    series and persist the results. `db.commit()` and intelligence
    recalculation are the caller's responsibility (kept out of this module
    so it stays testable without a live series/intelligence pipeline).
    """
    raw_mode = str(payload.normalization_mode or "").strip().lower()
    is_custom_mode = raw_mode == "custom"
    mode = raw_mode if is_custom_mode else normalize_title_normalization_mode(raw_mode)
    if not mode:
        return {"error": "invalid_normalization_mode"}

    today = datetime.utcnow().date()
    updated_rows: list[dict] = []
    skipped_upcoming_ids: list[int] = []
    skipped_unnumbered_ids: list[int] = []
    empty_title_count = 0
    considered_count = 0

    for book in books:
        current_title = str(getattr(book, "title", "") or "").strip()
        if not current_title:
            empty_title_count += 1
            continue

        if payload.exclude_upcoming and _is_upcoming_future_book(book, today=today):
            skipped_upcoming_ids.append(int(book.id))
            continue

        resolved_number = getattr(book, "book_number", None)
        if resolved_number is None:
            resolved_number = getattr(book, "series_order", None)

        # Books with no parseable series number (novellas/short stories) are
        # identified during future "Check Now" runs by title text alone, since
        # there's no number to fall back on -- rewriting their title here
        # would risk a future rediscovery treating them as new and duplicating
        # them, so leave them untouched.
        if resolved_number is None:
            skipped_unnumbered_ids.append(int(book.id))
            continue

        considered_count += 1

        if is_custom_mode:
            normalized_title = _apply_custom_title_pattern(
                payload.custom_pattern,
                current_title,
                series.name,
                resolved_number,
                getattr(book, "subtitle", None),
            )
        else:
            normalized_title = _normalize_title_for_mode(
                current_title,
                mode,
                series.name,
                resolved_number,
                books,
            )

        normalized_title = str(normalized_title or "").strip()
        if not normalized_title or normalized_title == current_title:
            continue

        book.title = normalized_title
        updated_rows.append({
            "id": int(book.id),
            "from": current_title,
            "to": normalized_title,
        })

    if not is_custom_mode:
        series.title_normalization_mode_override = mode

    unchanged_count = max(0, considered_count - len(updated_rows))

    return {
        "normalization_mode": "custom" if is_custom_mode else mode,
        "updated_count": len(updated_rows),
        "considered_count": considered_count,
        "unchanged_count": unchanged_count,
        "skipped_upcoming_count": len(skipped_upcoming_ids),
        "skipped_upcoming_ids": skipped_upcoming_ids,
        "skipped_unnumbered_count": len(skipped_unnumbered_ids),
        "skipped_unnumbered_ids": skipped_unnumbered_ids,
        "updated_books": updated_rows,
        "normalization_diagnostics": {
            "total_books": len(books),
            "empty_title_count": empty_title_count,
            "skipped_upcoming_count": len(skipped_upcoming_ids),
            "skipped_unnumbered_count": len(skipped_unnumbered_ids),
            "considered_count": considered_count,
            "updated_count": len(updated_rows),
            "unchanged_count": unchanged_count,
        },
    }
