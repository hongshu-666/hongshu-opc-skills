"""Two account questions: Xiaohongshu profile card URL validation and publication-date ordering."""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "account_data.py"
spec = importlib.util.spec_from_file_location("account_data", SCRIPT)
account = importlib.util.module_from_spec(spec)
spec.loader.exec_module(account)


class AccountTests(unittest.TestCase):
    def test_xiaohongshu_profile_work_url_accepted(self):
        row = {"id": "a" * 24,
               "url": f"https://www.xiaohongshu.com/user/profile/{'b' * 24}/{'a' * 24}?xsec_token=fixture"}
        account.validate(row, "xiaohongshu")

    def test_orders_works_by_publication_date(self):
        rows = {
            key: {"id": key, "published_display": day, "date_kind": "published", "likes_display": lk, "title_reviewed": True}
            for key, day, lk in [("a", "2025-01-01", "100万"), ("b", "2026-01-03", "2万"), ("c", "2026-01-02", "5万")]
        }
        self.assertEqual([r["id"] for r in account.choose({"count": 2}, rows, None, sort_mode="date")], ["b", "c"])
        result = account.summary({"count": 2}, rows, {}, sort_mode="likes", select_mode="date")
        self.assertEqual([r["id"] for r in result["selected_records"]], ["c", "b"])
        mixed = {**rows, "c": {**rows["c"], "published_display": "编辑于 2026-01-02", "date_kind": "edited"}}
        for cnt in (2, 3):
            with self.assertRaisesRegex(ValueError, "publication dates unproven"):
                account.choose({"count": cnt}, mixed, None, sort_mode="date")


if __name__ == "__main__":
    unittest.main()
