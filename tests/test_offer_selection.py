from decimal import Decimal
from pathlib import Path
from unittest import TestCase

from src.optimization.offer_selection import build_portfolio


class TestOfferSelection(TestCase):
    def test_demo_filters_transactions_and_respects_budget(self):
        data = Path(__file__).resolve().parents[1] / "demo"
        submission, summary, _ = build_portfolio(data)

        self.assertEqual(list(submission.itertuples(index=False, name=None)), [(3, 2, 1), (5, 1, 1)])
        self.assertEqual(summary["budget"], Decimal("68.1875"))
        self.assertEqual(summary["cost"], Decimal("62.5"))
        self.assertEqual(summary["total_clients"], 5)
