from datetime import date
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import Team, User
from crm_data import repository


class AuthenticationAndAuthorizationTests(APITestCase):
    password = "LongEnough-TestPassword-42!"

    @classmethod
    def setUpTestData(cls):
        cls.service = Team.objects.get(slug="service")
        cls.inside_sales = Team.objects.get(slug="inside_sales")
        cls.admin = User.objects.create_user(
            email="admin@example.test", password=cls.password, full_name="CRM Admin", role=User.Role.ADMIN
        )
        cls.service_user = User.objects.create_user(
            email="service@example.test", password=cls.password, full_name="Service User",
            role=User.Role.TEAM_USER, team=cls.service,
        )
        cls.sales_user = User.objects.create_user(
            email="sales@example.test", password=cls.password, full_name="Sales User",
            role=User.Role.TEAM_USER, team=cls.inside_sales,
        )

    def authenticate_as(self, user):
        response = self.client.post(reverse("token_obtain_pair"), {"email": user.email, "password": self.password})
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return response.data

    def test_login_returns_jwt_and_password_is_hashed(self):
        self.assertNotEqual(self.admin.password, self.password)
        tokens = self.authenticate_as(self.admin)
        self.assertIn("refresh", tokens)
        self.assertIn("access", tokens)
        profile = self.client.get(reverse("current_user"))
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.data["role"], "admin")
        self.assertEqual(profile.data["email"], self.admin.email)

    def test_invalid_login_is_rejected(self):
        response = self.client.post(reverse("token_obtain_pair"), {"email": self.admin.email, "password": "wrong-password"})
        self.assertEqual(response.status_code, 401)

    def test_refresh_and_logout_revoke_refresh_token(self):
        tokens = self.authenticate_as(self.admin)
        refresh_response = self.client.post(reverse("token_refresh"), {"refresh": tokens["refresh"]})
        self.assertEqual(refresh_response.status_code, 200)
        self.assertIn("access", refresh_response.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh_response.data['access']}")
        logout_response = self.client.post(reverse("logout"), {"refresh": refresh_response.data.get("refresh", tokens["refresh"])}, format="json")
        self.assertEqual(logout_response.status_code, 205)
        rejected_refresh = self.client.post(reverse("token_refresh"), {"refresh": tokens["refresh"]})
        self.assertEqual(rejected_refresh.status_code, 401)

    def test_team_user_cannot_access_admin_api(self):
        self.authenticate_as(self.service_user)
        with patch("crm_data.views.repository.latest_successful_snapshot") as latest:
            response = self.client.get("/api/lifecycle/")
        self.assertEqual(response.status_code, 403)
        latest.assert_not_called()

    def test_team_user_is_denied_every_admin_only_api(self):
        self.authenticate_as(self.service_user)
        for path in ("/api/dashboard/", "/api/lifecycle/", "/api/etl-runs/", "/api/etl-runs/trigger/",
                     "/api/etl-runs/logs/", "/api/data-quality/", "/api/analytics/summary/",
                     "/api/users/", "/api/teams/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)

    def test_admin_can_access_admin_api(self):
        self.authenticate_as(self.admin)
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=None):
            response = self.client.get("/api/lifecycle/")
        self.assertEqual(response.status_code, 200)

    def test_team_user_scope_is_taken_from_database_and_ignores_requested_team(self):
        self.authenticate_as(self.service_user)
        snapshot = {"run_id": "test", "business_as_of_date": date(2026, 11, 16), "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=snapshot), \
             patch("crm_data.views.repository.get_leads_for_user", return_value=(0, [])) as get_leads:
            response = self.client.get("/api/leads/?team=Inside%20Sales")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_leads.call_args.kwargs["requested_team"], "")
        conditions, params = repository._lead_scope(self.service_user, snapshot, requested_team="Inside Sales")
        self.assertIn("r.assigned_team = %s", conditions)
        self.assertIn("r.suppressed = 0", conditions)
        self.assertIn("Service", params)
        self.assertNotIn("Inside Sales", params)

    def test_admin_lead_query_is_not_limited_to_a_team(self):
        self.authenticate_as(self.admin)
        snapshot = {"run_id": "test", "business_as_of_date": date(2026, 11, 16), "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=snapshot), \
             patch("crm_data.views.repository.get_leads_for_user", return_value=(0, [])):
            response = self.client.get("/api/leads/")
        self.assertEqual(response.status_code, 200)
        conditions, _ = repository._lead_scope(self.admin, snapshot)
        self.assertNotIn("r.assigned_team = %s", conditions)

    def test_team_queue_scope_is_taken_from_database(self):
        self.authenticate_as(self.sales_user)
        snapshot = {"run_id": "test", "business_as_of_date": date(2026, 11, 16), "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=snapshot), \
             patch("crm_data.views.repository.get_queue_data", return_value=(0, [], [])) as get_queue:
            response = self.client.get("/api/queues/?team=Service")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_queue.call_args.kwargs["requested_team"], "")
        conditions, params = repository._lead_scope(self.sales_user, snapshot, actionable_only=True, requested_team="Service")
        self.assertIn("r.assigned_team = %s", conditions)
        self.assertIn("r.suppressed = 0", conditions)
        self.assertIn("Inside Sales", params)
        self.assertNotIn("Service", params)

    def test_team_user_cannot_retrieve_another_teams_lead_detail(self):
        self.authenticate_as(self.service_user)
        snapshot = {"run_id": "test", "business_as_of_date": date(2026, 11, 16),
                    "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=snapshot), \
             patch("crm_data.views.repository.get_lead_detail", return_value=None) as get_detail:
            response = self.client.get("/api/leads/L0099/?team=Inside%20Sales")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(get_detail.call_args.kwargs["requested_team"], "")

    def test_lead_pagination_rejects_invalid_page(self):
        self.authenticate_as(self.admin)
        snapshot = {"run_id": "test", "business_as_of_date": date(2026, 11, 16),
                    "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=snapshot):
            response = self.client.get("/api/leads/?page=0")
        self.assertEqual(response.status_code, 400)

    def test_dashboard_uses_real_repository_payload_and_is_admin_only(self):
        self.authenticate_as(self.admin)
        snapshot = {"run_id": "run-1", "business_as_of_date": date(2026, 11, 16),
                    "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        dashboard = {"metrics": {"total_leads": 259}, "lifecycle_distribution": [], "team_workload": [],
                     "quality": {}, "recent_runs": [], "recent_activity": []}
        with patch("crm_data.views.repository.latest_successful_snapshot", return_value=snapshot), \
             patch("crm_data.views.repository.get_dashboard", return_value=dashboard):
            response = self.client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["dashboard"]["metrics"]["total_leads"], 259)

    def test_admin_can_trigger_existing_pipeline(self):
        self.authenticate_as(self.admin)
        result = {"run_id": "run-2", "run_status": "SUCCESS", "business_as_of_date": "2026-11-16",
                  "duration_seconds": 1.2, "output_row_counts": {"canonical_leads": 259}, "reconciliation": {}}
        with patch("crm_data.views.run_pipeline", return_value=result) as run:
            response = self.client.post("/api/etl-runs/trigger/", {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["run_id"], "run-2")
        run.assert_called_once()

    def test_only_admin_can_manage_user_role_assignments(self):
        self.authenticate_as(self.service_user)
        response = self.client.get("/api/users/")
        self.assertEqual(response.status_code, 403)

        self.authenticate_as(self.admin)
        users = self.client.get("/api/users/")
        self.assertEqual(users.status_code, 200)
        created = self.client.post("/api/users/", {
            "email": "new.user@example.test", "full_name": "New User", "role": "team_user",
            "team_id": self.service.pk, "password": "Another-Long-Test-Password-924!",
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        new_user = User.objects.get(email="new.user@example.test")
        self.assertTrue(new_user.check_password("Another-Long-Test-Password-924!"))
        self.assertEqual(new_user.team, self.service)

    def test_user_role_and_team_combination_is_validated(self):
        self.authenticate_as(self.admin)
        response = self.client.post("/api/users/", {
            "email": "invalid.user@example.test", "full_name": "Invalid User", "role": "team_user",
            "password": "Another-Long-Test-Password-924!",
        }, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("team_id", response.data)
