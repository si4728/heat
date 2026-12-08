from datetime import date
from unittest import TestCase

from iris2.application.exchanger_replacement import parse_replacement_date


class ExchangerReplacementTests(TestCase):
    def test_year_only_keeps_its_precision_and_uses_january_first(self):
        self.assertEqual(parse_replacement_date("2013"), (date(2013, 1, 1), True))
        self.assertEqual(parse_replacement_date("2013-01-01"), (date(2013, 1, 1), False))

    def test_invalid_or_future_dates_do_not_become_records(self):
        for value in ("2013-02-29", "20130101", "2013-01", "9999"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_replacement_date(value)
