from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


class Team(models.Model):
    name = models.CharField(max_length=128, unique=True)
    slug = models.SlugField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required")
        normalized_email = self.normalize_email(email).strip().lower()
        extra_fields.setdefault("full_name", normalized_email)
        user = self.model(email=normalized_email, **extra_fields)
        user.set_password(password)
        user.full_clean(exclude={"password"})
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True")
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        TEAM_USER = "team_user", "Team User"

    username = None
    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(max_length=160)
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.TEAM_USER)
    team = models.ForeignKey(Team, null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        ordering = ("email",)
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(role="admin", team__isnull=True)
                    | models.Q(role="team_user", team__isnull=False)
                ),
                name="accounts_user_role_team_consistent",
            ),
        ]

    @property
    def is_admin_role(self):
        return self.is_superuser or self.role == self.Role.ADMIN

    def clean(self):
        super().clean()
        if self.email:
            self.email = self.email.strip().lower()
        if self.role == self.Role.ADMIN and self.team_id:
            raise ValidationError({"team": "Admin users do not receive a team assignment."})
        if self.role == self.Role.TEAM_USER and not self.team_id:
            raise ValidationError({"team": "Team users must have a team assignment."})

    def get_full_name(self):
        return self.full_name or self.email

    def __str__(self):
        return self.email


class UserPreference(models.Model):
    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="preferences")
    display_name = models.CharField(max_length=100, blank=True)
    theme = models.CharField(max_length=8, choices=Theme.choices, default=Theme.LIGHT)
    notify_etl = models.BooleanField(default=True)
    notify_quality = models.BooleanField(default=True)
    notify_queue = models.BooleanField(default=True)

    def __str__(self):
        return f"Preferences for {self.user_id}"


class Notification(models.Model):
    class EventType(models.TextChoices):
        ETL_SUCCESS = "etl_success", "ETL success"
        ETL_FAILURE = "etl_failure", "ETL failure"
        DATA_QUALITY = "data_quality", "Data quality"
        QUEUE_UPDATE = "queue_update", "Queue update"

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    event_key = models.CharField(max_length=190)
    event_type = models.CharField(max_length=24, choices=EventType.choices)
    title = models.CharField(max_length=160)
    description = models.CharField(max_length=500)
    related_run_id = models.CharField(max_length=64, blank=True)
    team = models.ForeignKey(Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="notifications")
    created_at = models.DateTimeField()
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [models.UniqueConstraint(fields=("recipient", "event_key"), name="accounts_notification_recipient_event_uniq")]
        indexes = [
            models.Index(fields=("recipient", "read_at", "created_at"), name="acct_notif_read_idx"),
            models.Index(fields=("event_type", "created_at"), name="acct_notif_event_idx"),
        ]


class NotificationSystemState(models.Model):
    """One rollout watermark prevents old ETL history becoming new unread alerts."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled_from = models.DateTimeField()
