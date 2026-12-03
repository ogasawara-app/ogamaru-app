import copy
import unittest
from datetime import datetime, timedelta
from schedule_health import JST, inspect_pair, inspect_snapshot


NOW = datetime(2026, 11, 30, 14, 30, tzinfo=JST)


def normal():
    return {
        "schema_version": 2, "notice_schema": 1,
        "updated_iso": (NOW - timedelta(minutes=20)).isoformat(),
        "source_status": {
            "ogamaru_next": "ok", "ogamaru_info": "ok",
            "ogamaru_blog_feed": "ogamaru_blog_feed_http: ok (5 items)",
            "hahajima_operator": "ok", "hahajima_status": "ok"
        },
        "hahajima_status": {"target_date": "2026-11-30", "status": "通常運航", "is_alert": "false"},
        "hahajima_live_rows": [
            {"target_date": "2026-11-30", "direction": "out", "departure": "07:30", "cancelled": False, "is_alert": False},
            {"target_date": "2026-11-30", "direction": "back", "departure": "14:00", "cancelled": False, "is_alert": False}
        ],
        "alerts": [], "unresolved_notices": [], "cancellations": [], "persisted_overrides": [],
        "parsed_override": None, "fingerprint": "test"
    }


class HealthTests(unittest.TestCase):
    def test_normal_and_legitimate_change(self):
        data = normal()
        self.assertEqual(inspect_snapshot(data, NOW), ({}, {}))
        data["hahajima_live_rows"][0].update(departure="11:00", is_alert=True)
        data["hahajima_status"].update(status="父島発 11:00（変更情報あり）", is_alert="true")
        self.assertEqual(inspect_snapshot(data, NOW), ({}, {}))
        data["hahajima_live_rows"][0].update(departure=None, cancelled=True)
        data["hahajima_status"]["status"] = "父島発 欠航・運休"
        self.assertEqual(inspect_snapshot(data, NOW), ({}, {}))

    def test_delayed_and_stale(self):
        data = normal()
        data["updated_iso"] = (NOW - timedelta(minutes=80)).isoformat()
        e, w = inspect_snapshot(data, NOW)
        self.assertFalse(e)
        self.assertIn("公開:delayed", w)
        data["updated_iso"] = (NOW - timedelta(minutes=121)).isoformat()
        self.assertIn("公開:stale", inspect_snapshot(data, NOW)[0])

    def test_bad_sources_and_conflict(self):
        data = normal()
        data["source_status"].update(ogamaru_next="error: private detail", ogamaru_blog_feed="error", hahajima_operator="error")
        data["hahajima_status"]["status"] = "東海汽船と補助情報に相違あり（要確認）"
        e, _ = inspect_snapshot(data, NOW)
        for code in ("ogamaru_next", "blog", "haha_operator", "haha_conflict"):
            self.assertIn("公開:" + code, e)
        self.assertNotIn("private detail", str(e))

    def test_wrong_departure_and_summary(self):
        data = normal()
        data["hahajima_live_rows"][1].update(departure="26:00", is_alert=True)
        e, _ = inspect_snapshot(data, NOW)
        for code in ("bad_time", "summary_conflict", "summary_alert", "incomplete_normal"):
            self.assertIn("公開:" + code, e)

    def test_night_and_rest(self):
        data = normal()
        data["hahajima_live_rows"] = []
        data["hahajima_status"]["status"] = "運航なし"
        data["source_status"]["hahajima_operator"] = "stale_or_uncertain"
        self.assertFalse(inspect_snapshot(data, NOW)[0])
        night = NOW.replace(hour=3)
        data["updated_iso"] = night.isoformat()
        data["hahajima_status"]["status"] = "確認不能"
        self.assertFalse(inspect_snapshot(data, night)[0])
        data["updated_iso"] = NOW.isoformat()
        self.assertIn("公開:haha_unknown", inspect_snapshot(data, NOW)[0])

    def test_scheduled_rest_rows(self):
        data = normal()
        data["hahajima_status"]["status"] = "運航なし"
        data["source_status"]["hahajima_status"] = "stale_or_uncertain"
        for row in data["hahajima_live_rows"]:
            row.update(departure=None, scheduled_rest=True)
        errors, warnings = inspect_snapshot(data, NOW)
        self.assertFalse(errors)
        self.assertIn("公開:haha_secondary", warnings)
        data["hahajima_live_rows"][0]["scheduled_rest"] = False
        self.assertIn("公開:missing_time", inspect_snapshot(data, NOW)[0])
        data["hahajima_live_rows"][0].update(scheduled_rest=True, departure="07:30")
        self.assertIn("公開:rest_conflict", inspect_snapshot(data, NOW)[0])

    def test_deployment(self):
        repository = normal()
        public = copy.deepcopy(repository)
        public["updated_iso"] = (NOW - timedelta(minutes=50)).isoformat()
        self.assertIn("公開:deploy_lag", inspect_pair(public, repository, NOW)["errors"])
        public["updated_iso"] = repository["updated_iso"]
        public["fingerprint"] = "different"
        self.assertIn("公開:fingerprint", inspect_pair(public, repository, NOW)["errors"])

    def test_duplicate_invalid_schema_and_time(self):
        data = normal()
        data["hahajima_live_rows"].append(copy.deepcopy(data["hahajima_live_rows"][0]))
        data["persisted_overrides"] = [{"target_date":"2026-12-01","type":"dep","new_time":"99:99"}]
        e, _ = inspect_snapshot(data, NOW)
        self.assertIn("公開:duplicate_leg", e)
        self.assertIn("公開:oga_time", e)
        self.assertIn("公開:schema", inspect_snapshot(None, NOW)[0])


if __name__ == "__main__":
    unittest.main()
