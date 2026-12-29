"""Unit tests for the pure parts of strategy.py (no network)."""

import math
import unittest
from datetime import datetime, timezone

import strategy


class TrendScoreTest(unittest.TestCase):
    def test_uptrend_scores_positive(self):
        closes = [1.0 * (1.001 ** i) for i in range(40)]
        self.assertGreater(strategy.trend_score(closes), 0)

    def test_downtrend_scores_negative(self):
        closes = [1.0 * (0.999 ** i) for i in range(40)]
        self.assertLess(strategy.trend_score(closes), 0)

    def test_short_series_scores_zero(self):
        self.assertEqual(strategy.trend_score([1.0, 1.1]), 0.0)

    def test_pick_pair_takes_strongest_absolute(self):
        symbol, direction, _ = strategy.pick_pair(
            {"EUR-USD.KRAKEN": 0.4, "GBP-USD.KRAKEN": -1.2})
        self.assertEqual(symbol, "GBP-USD.KRAKEN")
        self.assertEqual(direction, -1)


class MarketClosedTest(unittest.TestCase):
    def test_new_year_closure(self):
        now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(strategy.market_closed(now))

    def test_daily_rollover(self):
        now = datetime(2026, 12, 30, 22, 5, tzinfo=timezone.utc)
        self.assertTrue(strategy.market_closed(now))

    def test_open_hours(self):
        now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
        self.assertFalse(strategy.market_closed(now))


class UnitValueTest(unittest.TestCase):
    def test_quote_usd(self):
        self.assertEqual(strategy.unit_value_usd("GBP-USD.KRAKEN", 1.27),
                         1.27)

    def test_base_usd(self):
        self.assertEqual(strategy.unit_value_usd("USD-CAD.KRAKEN", 1.44),
                         1.0)


if __name__ == "__main__":
    unittest.main()
