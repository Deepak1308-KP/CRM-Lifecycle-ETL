from datetime import date
from datetime import timedelta
from unittest.mock import MagicMock
from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Notification, Team, User, UserPreference
from crm_data import repository


class PhaseNineApiTests(APITestCase):
    password = "LongEnough-TestPassword-42!"

    @classmethod
    def setUpTestData(cls):
        cls.service = Team.objects.get(slug="service")
        cls.sales = Team.objects.get(slug="inside_sales")
        cls.admin = User.objects.create_user(email="phase9-admin@example.test", password=cls.password,
                                            full_name="Phase Admin", role=User.Role.ADMIN)
        cls.service_user = User.objects.create_user(email="phase9-service@example.test", password=cls.password,
                                                    full_name="Service Teammate", role=User.Role.TEAM_USER,
                                                    team=cls.service)
        cls.sales_user = User.objects.create_user(email="phase9-sales@example.test", password=cls.password,
                                                  full_name="Sales Teammate", role=User.Role.TEAM_USER,
                                                  team=cls.sales)

    def login_as(self, user):
        self.client.force_authenticate(user=user)

    @patch("crm_data.views.repository.search_leads_for_user", return_value=[])
    @patch("crm_data.views.repository.latest_successful_snapshot")
    def test_search_uses_current_user_scope_and_returns_empty_for_short_query(self, latest, search):
        snapshot = {"run_id": "r1", "business_as_of_date": date(2026, 11, 16),
                    "rule_version": "routing-v1", "scoring_version": "scoring-v1"}
        latest.return_value = snapshot
        self.login_as(self.service_user)
        short = self.client.get("/api/search/?q=a")
        self.assertEqual(short.status_code, 200)
        search.assert_not_called()
        response = self.client.get("/api/search/?q=inside%20sales&team=Inside%20Sales")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(search.call_args.args[0], self.service_user)
        self.assertEqual(search.call_args.args[1], snapshot)

    @patch("crm_data.repository.fetch_all", return_value=[])
    def test_search_sql_uses_database_team_and_includes_stage_team_identifiers(self, fetch):
        snapshot = {"business_as_of_date": date(2026, 11, 16), "rule_version": "routing-v1"}
        repository.search_leads_for_user(self.service_user, snapshot, "P0")
        sql, params = fetch.call_args.args
        self.assertIn("r.assigned_team = %s", sql)
        self.assertIn("r.lifecycle_stage LIKE %s", sql)
        self.assertIn("l.source_lead_id LIKE %s", sql)
        self.assertIn("Service", params)
        self.assertNotIn("Inside Sales", params)

    @patch("accounts.notifications.sync_warehouse_notifications", return_value=0)
    def test_notifications_are_isolated_and_mark_read_is_scoped(self, _sync):
        own = Notification.objects.create(recipient=self.service_user, event_key="event-1",
            event_type=Notification.EventType.QUEUE_UPDATE, title="Service queue updated", description="Queue changed.",
            team=self.service, created_at=timezone.now())
        other = Notification.objects.create(recipient=self.sales_user, event_key="event-1",
            event_type=Notification.EventType.QUEUE_UPDATE, title="Sales queue updated", description="Queue changed.",
            team=self.sales, created_at=timezone.now())
        self.login_as(self.service_user)
        listing = self.client.get(reverse("notifications"))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([item["id"] for item in listing.data["results"]], [own.id])
        self.assertEqual(listing.data["unread_count"], 1)
        self.assertEqual(self.client.post(reverse("notification-read", args=[other.id])).status_code, 404)
        read = self.client.post(reverse("notification-read", args=[own.id]))
        self.assertEqual(read.status_code, 200)
        self.assertTrue(read.data["read"])
        self.assertEqual(self.client.get(reverse("notifications")).data["unread_count"], 0)

    @patch("accounts.notifications.sync_warehouse_notifications", return_value=0)
    def test_read_all_only_updates_current_users_notifications(self, _sync):
        first = Notification.objects.create(recipient=self.service_user, event_key="mine", event_type="etl_success",
            title="Run done", description="Done", created_at=timezone.now())
        other = Notification.objects.create(recipient=self.sales_user, event_key="theirs", event_type="etl_success",
            title="Run done", description="Done", created_at=timezone.now())
        self.login_as(self.service_user)
        response = self.client.post(reverse("notification-read-all"))
        self.assertEqual(response.data["updated"], 1)
        first.refresh_from_db(); other.refresh_from_db()
        self.assertIsNotNone(first.read_at)
        self.assertIsNone(other.read_at)

    def test_settings_cannot_change_role_or_team(self):
        self.login_as(self.service_user)
        response = self.client.patch(reverse("user-settings"), {"role": "admin", "team": self.sales.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.service_user.refresh_from_db()
        self.assertEqual(self.service_user.role, User.Role.TEAM_USER)
        self.assertEqual(self.service_user.team, self.service)

    def test_settings_persist_display_name_theme_and_notification_preferences(self):
        self.login_as(self.service_user)
        response = self.client.patch(reverse("user-settings"), {
            "full_name": "Pat Service", "display_name": "Service Lead", "theme": "dark", "notify_queue": False,
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["preferences"]["display_name"], "Service Lead")
        self.assertEqual(response.data["preferences"]["theme"], "dark")
        self.assertFalse(response.data["preferences"]["notify_queue"])
        self.service_user.refresh_from_db()
        self.assertEqual(self.service_user.team, self.service)

    def test_password_change_checks_current_password_and_hashes_new_password(self):
        self.login_as(self.service_user)
        wrong = self.client.post(reverse("change-password"), {
            "current_password": "incorrect", "new_password": "Newly-Secure-Password-448!",
        }, format="json")
        self.assertEqual(wrong.status_code, 400)
        correct = self.client.post(reverse("change-password"), {
            "current_password": self.password, "new_password": "Newly-Secure-Password-448!",
        }, format="json")
        self.assertEqual(correct.status_code, 200, correct.data)
        self.service_user.refresh_from_db()
        self.assertTrue(self.service_user.check_password("Newly-Secure-Password-448!"))
        self.assertNotEqual(self.service_user.password, "Newly-Secure-Password-448!")

    def test_notification_preferences_are_per_user(self):
        prefs, _ = UserPreference.objects.get_or_create(user=self.service_user)
        prefs.notify_etl = False
        prefs.save()
        other, _ = UserPreference.objects.get_or_create(user=self.sales_user)
        self.assertFalse(prefs.notify_etl)
        self.assertTrue(other.notify_etl)

    @patch("accounts.notifications.connections")
    def test_warehouse_sync_creates_only_real_run_and_quality_events_for_admin(self, connections_mock):
        from accounts.notifications import sync_warehouse_notifications
        cursor = MagicMock()
        cursor.description = [(name,) for name in (
            "run_id", "started_at", "finished_at", "business_as_of_date", "rule_version",
            "scoring_version", "rejected_row_counts", "run_status",
        )]
        finished = timezone.now() + timedelta(seconds=1)
        cursor.fetchall.return_value = [("run-after-rollout", finished, finished, date(2026, 11, 16),
                                         "routing-v1", "scoring-v1", {"leads": {"field_rejects": 2}}, "SUCCESS")]
        context = MagicMock()
        context.__enter__.return_value = cursor
        connections_mock.__getitem__.return_value.cursor.return_value = context
        created = sync_warehouse_notifications()
        self.assertEqual(created, 2)
        admin_events = Notification.objects.filter(recipient=self.admin)
        self.assertEqual(admin_events.count(), 2)
        self.assertEqual(set(admin_events.values_list("event_type", flat=True)), {"etl_success", "data_quality"})
        self.assertFalse(Notification.objects.filter(recipient=self.service_user).exists())
