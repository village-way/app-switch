import unittest
from unittest.mock import Mock

from quotas import (QuotaError, antigravity_account, antigravity_snapshot, checked_quota,
                    codex_account, codex_snapshot, zhanlu_account, zhanlu_snapshot)


class QuotaTests(unittest.TestCase):
    def test_switch_during_quota_read_discards_previous_balance(self):
        a = {"account": {"email": "a@example.test"}}
        b = {"account": {"email": "b@example.test"}}
        identity = Mock(side_effect=[a, b, b, b])
        usage = Mock(side_effect=[{"windows": [100]}, {"windows": [15]}])
        result = checked_quota(identity, codex_account, usage)
        self.assertEqual((result["account"]["label"], result["windows"]), ("b@example.test", [15]))
        with self.assertRaises(QuotaError):
            checked_quota(Mock(side_effect=[a, b, a, b]), codex_account, lambda _: {"windows": [100]})

    def test_quota_failure_is_scoped_to_verified_account(self):
        user = {"userStatus": {"name": "Alex", "email": "alex@example.test"}}
        failed = Mock(side_effect=QuotaError("offline"))
        result = checked_quota(lambda: user, antigravity_account, failed)
        self.assertEqual(result["account"]["label"], "Alex")
        self.assertEqual(result["account"]["contact"], "alex@example.test")
        self.assertTrue(result["account"]["key"])
        self.assertEqual((result["error"], result["windows"]), ("offline", []))

    def test_zhanlu_masks_phone_and_distinguishes_account_and_tenant(self):
        def profile(phone, tenant):
            return zhanlu_account({"metadata": {"name": "Alex", "telephone": phone, "lingjiTenantId": tenant,
                                                "organization": "Example", "apiKey": "sample-secret"}})
        first = profile("13000001234", "workspace-a")
        self.assertEqual(first["contact"], "尾号 1234")
        self.assertNotIn("13000001234", str(first))
        self.assertNotIn("sample-secret", str(first))
        self.assertNotEqual(first["key"], profile("13100001234", "workspace-a")["key"])
        self.assertNotEqual(first["key"], profile("13000001234", "workspace-b")["key"])
        self.assertIsNone(zhanlu_account({"metadata": {"name": "Alex"}})["key"])

    def test_codex_uses_reported_window_and_preserves_zero(self):
        general = {"limitId": "codex", "planType": "plus",
                   "primary": {"windowDurationMins": 10080, "usedPercent": 100, "resetsAt": 1800000000},
                   "secondary": {"windowDurationMins": 300, "usedPercent": 0},
                   "credits": {"hasCredits": False, "balance": "0"}}
        extra = {"limitName": "Extra", "primary": {"windowDurationMins": 60, "usedPercent": 7}}
        result = codex_snapshot({"rateLimits": general, "rateLimitsByLimitId": {"codex": general, "extra": extra}})
        self.assertEqual([(w["label"], w["remaining"], w["group"]) for w in result["windows"]],
                         [("每周限额", 0, None), ("5 小时限额", 100, None), ("60 分钟限额", 93, "Extra")])
        self.assertEqual(result["windows"][0]["resetsAt"], 1800000000)
        self.assertEqual(result["credits"], "0 积分")

    def test_missing_limits_do_not_become_zero(self):
        with self.assertRaises(QuotaError):
            codex_snapshot({"rateLimits": {"primary": {"usedPercent": None}}})
        credits = codex_snapshot({"rateLimits": {"credits": {"unlimited": True}}})
        self.assertEqual(credits["windows"], [])
        self.assertEqual(credits["credits"], "不限量")

    def test_antigravity_preserves_group_cadence_zero_and_missing_reset(self):
        groups = [{"displayName": "Gemini Models", "buckets": [
            {"window": "weekly", "remainingFraction": 0, "resetTime": "2027-01-15T08:00:00Z"},
            {"window": "5h", "remainingFraction": 0.8},
            {"window": "5h", "disabled": True, "remainingFraction": 1}]},
                  {"displayName": "Other", "buckets": [
                      {"window": "weekly", "remaining": {"remainingFraction": 0.9}},
                      {"window": "5h"}]}]
        rows = antigravity_snapshot({"response": {"groups": groups}})["windows"]
        self.assertEqual([(w["group"], w["minutes"], w["remaining"]) for w in rows],
                         [("Gemini Models", 300, 80), ("Gemini Models", 10080, 0), ("Other", 10080, 90)])
        self.assertIsNone(rows[0]["resetsAt"])
        self.assertEqual(rows[1]["resetsAt"], 1800000000)
        with self.assertRaises(QuotaError):
            antigravity_snapshot({"response": {"groups": []}})

    def test_zhanlu_preserves_daily_percentage_and_activity_source(self):
        daily = {"remainingBudget": 1999.6, "maxBudget": 2000, "remainingPercent": 99}
        self.assertEqual(zhanlu_snapshot({}, daily)["windows"][0]["remaining"], 99)
        self.assertEqual(zhanlu_snapshot({}, daily)["credits"], "1999.6 / 2000")
        activity = zhanlu_snapshot({"metadata": {"activityQuotaUsed": "10", "activityQuotaTotal": "10"}}, daily)
        self.assertEqual(activity["windows"][0]["remaining"], 0)
        self.assertIsNone(activity["windows"][0]["minutes"])
        with self.assertRaises(QuotaError):
            zhanlu_snapshot({}, {"maxBudget": 0})
