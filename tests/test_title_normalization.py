import unittest
from types import SimpleNamespace

from services.title_normalization import (
    _apply_custom_title_pattern,
    _normalize_title_clean_up,
    _normalize_title_for_mode,
    _normalize_title_new_clean,
)


def _book(title: str, book_number: float | None = None) -> SimpleNamespace:
    return SimpleNamespace(title=title, book_number=book_number)


class CleanUpLitrpgSubtitleTest(unittest.TestCase):
    """Regression coverage for the "Clean Up" mode bug where the generic
    LitRPG marketing-subtitle collapse only fired when that phrase was the
    literal end of the title -- which almost never happens on real titles,
    since they're usually followed by a "(Series Name Book #)" suffix.
    """

    def test_strips_sandwiched_descriptor_phrase_before_series_suffix(self):
        # Real title from the Completionist Chronicles series: "LitRPG" is
        # sandwiched between descriptor words on both sides ("Epic Fantasy"
        # before, "Adventure" after), and is followed by a series suffix.
        title = "Unmapped: An Epic Fantasy LitRPG Adventure (The Completionist Chronicles Book 13)"
        result = _normalize_title_clean_up(title, "The Completionist Chronicles")
        self.assertEqual(result, "Unmapped: A LitRPG (The Completionist Chronicles Book 13)")

    def test_strips_bare_a_litrpg_descriptor_with_no_suffix(self):
        result = _normalize_title_clean_up("Some Book: A LitRPG Apocalypse")
        self.assertEqual(result, "Some Book: A LitRPG")

    def test_strips_descriptor_only_after_litrpg_with_no_article(self):
        result = _normalize_title_clean_up("Some Book: LitRPG Novel")
        self.assertEqual(result, "Some Book: LitRPG")

    def test_does_not_touch_a_genuinely_distinct_subtitle(self):
        title = "Some Book: A Completely Different Subtitle (Series Book 5)"
        result = _normalize_title_clean_up(title, "Series")
        self.assertEqual(result, title)

    def test_new_clean_title_rebuilds_full_suffix_from_sandwiched_phrase(self):
        title = "Unmapped: An Epic Fantasy LitRPG Adventure (The Completionist Chronicles Book 13)"
        result = _normalize_title_new_clean(title, "The Completionist Chronicles", 13)
        self.assertEqual(result, "Unmapped (The Completionist Chronicles Book 13)")


class MatchOtherTitlesPatternTest(unittest.TestCase):
    """match_other_titles should copy the separator and series wording the
    rest of the series already uses. Rebuilding every title as
    "Title (Series Book N)" drops the colon from a series whose dominant
    form is "Title: (Series Book N)", and it leaves an outlier that repeats
    the series name in its own parentheses only half-fixed.
    """

    SERIES = "Mara Brent Legal Thriller Series"

    def _mara_books(self):
        titles = [
            (0, "Call of Justice (Mara Brent Legal Thriller Series): (Mara Brent Legal Thriller Series Book 0)"),
            (1, "Time of Justice: (Mara Brent Legal Thriller Series Book 1)"),
            (2, "Price of Justice: (Mara Brent Legal Thriller Series Book 2)"),
            (3, "Hand of Justice: (Mara Brent Legal Thriller Series Book 3)"),
            (4, "Mark of Justice: (Mara Brent Legal Thriller Series Book 4)"),
            (5, "Path of Justice: (Mara Brent Legal Thriller Series Book 5)"),
            (6, "Vow of Justice: (Mara Brent Legal Thriller Series Book 6)"),
            (7, "Web of Justice: (Mara Brent Legal Thriller Series Book 7)"),
            (8, "Shadow of Justice: (Mara Brent Legal Thriller Series Book 8)"),
            (9, "Edge of Justice: (Mara Brent Legal Thriller Series Book 9.0)"),
            (10, "Mara Brent Legal Thriller Series International: (Mara Brent Legal Thriller Series Book 10)"),
            (14, "Mara Brent Legal Thriller Series International: Book Fourteen: (Mara Brent Legal Thriller Series Book 14)"),
        ]
        return [_book(title, number) for number, title in titles]

    def _match(self, book, books):
        return _normalize_title_for_mode(
            book.title,
            "match_other_titles",
            self.SERIES,
            book.book_number,
            books,
        )

    def test_keeps_colon_on_titles_that_already_match(self):
        books = self._mara_books()
        already = next(book for book in books if book.book_number == 1)
        self.assertEqual(self._match(already, books), already.title)

    def test_keeps_subtitle_in_front_of_the_series_suffix(self):
        books = self._mara_books()
        book = next(item for item in books if item.book_number == 14)
        self.assertEqual(self._match(book, books), book.title)

    def test_rewrites_book_zero_to_the_dominant_colon_pattern(self):
        books = self._mara_books()
        book = next(item for item in books if item.book_number == 0)
        self.assertEqual(
            self._match(book, books),
            "Call of Justice: (Mara Brent Legal Thriller Series Book 0)",
        )

    def test_drops_decimal_book_number_but_keeps_the_colon(self):
        books = self._mara_books()
        book = next(item for item in books if item.book_number == 9)
        self.assertEqual(
            self._match(book, books),
            "Edge of Justice: (Mara Brent Legal Thriller Series Book 9)",
        )

    def test_space_paren_series_does_not_gain_a_colon(self):
        books = [
            _book("The Primal Hunter (The Primal Hunter Book 1)", 1),
            _book("The Primal Hunter 2 (The Primal Hunter Book 2)", 2),
            _book("The Primal Hunter: (The Primal Hunter Book 3)", 3),
        ]
        self.assertEqual(
            _normalize_title_for_mode(books[0].title, "match_other_titles", "The Primal Hunter", 1, books),
            "The Primal Hunter (The Primal Hunter Book 1)",
        )
        self.assertEqual(
            _normalize_title_for_mode(books[2].title, "match_other_titles", "The Primal Hunter", 3, books),
            "The Primal Hunter (The Primal Hunter Book 3)",
        )

    def test_dirty_series_name_does_not_replace_the_suffix_the_books_already_use(self):
        label = "The Lt. Kate Gazzara Murder Files"
        books = [
            _book(f"Jasmine: Case One: ({label} Book 1)", 1),
            _book(f"Victoria: Case Five: ({label} Book 5)", 5),
            _book(f"Pandora: Case 25 ({label}): ({label} Book 25)", 25),
        ]
        dirty_series_name = f"{label} Book )"
        self.assertEqual(
            _normalize_title_for_mode(books[1].title, "match_other_titles", dirty_series_name, 5, books),
            books[1].title,
        )
        self.assertEqual(
            _normalize_title_for_mode(books[2].title, "match_other_titles", dirty_series_name, 25, books),
            f"Pandora: Case 25: ({label} Book 25)",
        )

    def test_title_only_series_still_strips_to_the_book_name(self):
        books = [_book("Crown", None), _book("Vault", None), _book("Chains: A LitRPG: (Unbound Book 11)", 11)]
        # Unnumbered books are skipped by the endpoint; this checks the mode
        # itself when the series has no dominant "(Book N)" suffix.
        result = _normalize_title_for_mode(
            "Chains: A LitRPG: (Unbound Book 11)",
            "match_other_titles",
            "Unbound",
            11,
            books,
        )
        self.assertEqual(result, "Chains")

    def test_keeps_book_in_the_series_name_when_every_title_repeats_it(self):
        books = [
            _book("Shutting Them Down (The World Book Book 20)", 20),
            _book("Time To Build (The World Book Book 19)", 19),
            _book("Taking Care of Business (The World Book Book 18)", 18),
        ]
        self.assertEqual(
            _normalize_title_for_mode(books[0].title, "match_other_titles", "The World Book", 20, books),
            books[0].title,
        )

    def test_does_not_spread_a_doubled_book_word(self):
        books = [
            _book("Barrow King: The Realms Book 1: (The Realms Book 1)", 1),
            _book("The Lost City: The Realms Book 2: (The Realms Book 2)", 2),
            _book("Dead Must Die: The Realms: (The Realms Book Book 9)", 9),
        ]
        self.assertEqual(
            _normalize_title_for_mode(books[0].title, "match_other_titles", "The Realms Book", 1, books),
            books[0].title,
        )
        self.assertEqual(
            _normalize_title_for_mode(books[2].title, "match_other_titles", "The Realms Book", 9, books),
            "Dead Must Die: The Realms: (The Realms Book 9)",
        )

    def test_keeps_decimal_numbers_when_that_is_the_series_style(self):
        books = [
            _book("Desert Protocol: (Jonathan Hunt Book 2.0)", 2),
            _book("The Levee Ghosts: (Jonathan Hunt Book 3.0)", 3),
            _book("The Jericho Siege", 1),
        ]
        self.assertEqual(
            _normalize_title_for_mode(books[0].title, "match_other_titles", "Jonathan Hunt", 2, books),
            books[0].title,
        )
        self.assertEqual(
            _normalize_title_for_mode(books[2].title, "match_other_titles", "Jonathan Hunt", 1, books),
            "The Jericho Siege: (Jonathan Hunt Book 1.0)",
        )

    def test_does_not_rewrite_a_shared_litrpg_subtitle(self):
        title = "Savage Awakening 1: A LitRPG Apocalypse Adventure: (Savage Awakening Book 1)"
        books = [
            _book(title, 1),
            _book("Savage Awakening 2: A LitRPG Apocalypse Adventure: (Savage Awakening Book 2)", 2),
        ]
        self.assertEqual(
            _normalize_title_for_mode(title, "match_other_titles", "Savage Awakening", 1, books),
            title,
        )

    def test_leaves_omnibus_ranges_untouched(self):
        omnibus = "The Survivors: Books 13-18: (The Survivors)"
        books = [
            _book("The Conclave: (The Survivors Book 27)", 27),
            _book("The Escape: (The Survivors Book 26)", 26),
            _book(omnibus, 13),
        ]
        self.assertEqual(
            _normalize_title_for_mode(omnibus, "match_other_titles", "The Survivors", 13, books),
            omnibus,
        )

    def test_closes_a_repeated_suffix_that_was_missing_its_parenthesis(self):
        books = [
            _book("Blaze Returns: (Axel Blaze Thriller Book 1)", 1),
            _book("Lethal Force: (Axel Blaze Thriller Book 2)", 2),
            _book("Mean Streets (Axel Blaze Thriller Book 4: (Axel Blaze Thriller Book 4)", 4),
        ]
        self.assertEqual(
            _normalize_title_for_mode(books[2].title, "match_other_titles", "Axel Blaze Thriller", 4, books),
            "Mean Streets: (Axel Blaze Thriller Book 4)",
        )


class CustomTitlePatternTest(unittest.TestCase):
    """The custom pattern mode was simplified from a mini templating
    language (with [[optional blocks]] and || fallback chains) down to
    plain token substitution with automatic cleanup of stray leftover
    punctuation when a token is blank.
    """

    def test_plain_token_substitution(self):
        result = _apply_custom_title_pattern(
            "{book_title} ({series_name} Book {book_number})",
            "Some Book: A Subtitle",
            "My Series",
            3,
            None,
        )
        self.assertEqual(result, "Some Book (My Series Book 3)")

    def test_blank_subtitle_token_leaves_no_dangling_dash(self):
        result = _apply_custom_title_pattern(
            "{book_title} - {book_subtitle}",
            "Some Book",
            "My Series",
            1,
            None,
        )
        self.assertEqual(result, "Some Book")

    def test_blank_series_name_leaves_no_leading_space_in_parens(self):
        result = _apply_custom_title_pattern(
            "{book_title} ({series_name} Book {book_number})",
            "Some Book",
            "",
            2,
            None,
        )
        self.assertEqual(result, "Some Book (Book 2)")


if __name__ == "__main__":
    unittest.main()
