from __future__ import annotations

import unittest
from unittest.mock import patch

from iris2.app import create_app
from iris2.llm_integration.natural_query import parse_query


class NaturalLanguageQueryTest(unittest.TestCase):
    def test_wall_loss_threshold_is_parsed(self):
        parsed = parse_query("감육률 30% 이상 교환기")
        self.assertEqual(parsed["filters"]["wall_loss_percent"], 30.0)
        self.assertEqual(parsed["filters"]["comparison"], "이상")

    def test_equipment_code_and_recent_sort_are_parsed(self):
        parsed = parse_query("1104421 최근 검사")
        self.assertEqual(parsed["filters"]["equipment_code"], "1104421")
        self.assertTrue(parsed["filters"]["latest_first"])

    def test_never_inspected_is_parsed(self):
        self.assertTrue(parse_query("검사 없는 교환기")["filters"]["never_inspected"])

    def test_out_of_range_wall_loss_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_query("감육률 101% 이상")


class ReportReviewAuthorizationTest(unittest.TestCase):
    def test_approval_form_matches_server_permission(self):
        app = create_app(
            dict(TESTING=True, AUTH_DISABLED=False, CSRF_ENABLED=True,
                 REQUIRE_HTTPS=False, SESSION_COOKIE_SECURE=False),
            initialize_database=False,
        )
        rows = [
            dict(
                report_id=report_id, equipment_code="TEST",
                validation_status=validation, approval_status=approval,
                report=dict(claims=[dict(value=1)] * 6, recommendations=[dict(text="Test")]),
                evidence={},
            )
            for report_id, validation, approval in (
                ("pending", "PASS", "PENDING"),
                ("hold", "HOLD", "PENDING"),
                ("approved", "PASS", "APPROVED"),
            )
        ]
        with (
            patch("iris2.web.routes.llm_reports.list_drafts", return_value=dict(rows=rows, totals={})),
            patch("iris2.web.routes.llm_reports.approve_draft") as approve,
            patch("iris2.web.security.services.user_count", return_value=2),
            patch("iris2.web.security.services.user_access_profile") as profile,
            patch("iris2.web.security.services.active_theme_data", return_value=dict(preset_key="DEFAULT")),
            patch("iris2.web.security.organization_catalog", return_value=dict(entries=[], labels={})),
        ):
            for is_admin in (False, True):
                with self.subTest(is_admin=is_admin):
                    profile.return_value = dict(
                        user_id=1, username="reviewer", auth_stamp="test", is_active=True,
                        is_admin=is_admin, permissions={"INSPECTIONS": dict(can_view=True, can_edit=True)},
                    )
                    client = app.test_client()
                    with client.session_transaction() as session:
                        session.update(user_id=1, auth_stamp="test", csrf_token="test")
                    response = client.get("/reports/ai-review")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(b"/reports/ai-review/pending/approve" in response.data, is_admin)
                    self.assertNotIn(b"/reports/ai-review/hold/approve", response.data)
                    self.assertNotIn(b"/reports/ai-review/approved/approve", response.data)
                    response = client.post("/reports/ai-review/pending/approve", data={"csrf_token": "test"})
                    self.assertEqual(response.status_code, 302 if is_admin else 403)
            approve.assert_called_once_with("pending", "reviewer", "")


if __name__ == "__main__":
    unittest.main()
