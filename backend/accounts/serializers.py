from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from accounts.models import Team, User, UserPreference


class UserSerializer(serializers.ModelSerializer):
    team_id = serializers.PrimaryKeyRelatedField(
        source="team", queryset=Team.objects.all(), required=False, allow_null=True
    )
    team_name = serializers.CharField(source="team.name", read_only=True, allow_null=True)
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    class Meta:
        model = User
        fields = (
            "id", "email", "full_name", "role", "team_id", "team_name",
            "is_active", "created_at", "password",
        )
        read_only_fields = ("id", "created_at")

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        role = attrs.get("role", getattr(self.instance, "role", None))
        team = attrs.get("team", getattr(self.instance, "team", None))
        password = attrs.get("password")

        if role == User.Role.ADMIN and team is not None:
            raise serializers.ValidationError({"team_id": "Admin users do not receive a team assignment."})
        if role == User.Role.TEAM_USER and team is None:
            raise serializers.ValidationError({"team_id": "Team users must have a team assignment."})
        if self.instance is None and not password:
            raise serializers.ValidationError({"password": "A password is required when creating a user."})
        if password:
            validate_password(password, user=self.instance)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")
        return User.objects.create_user(password=password, **validated_data)

    @transaction.atomic
    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if password:
            instance.set_password(password)
        instance.full_clean(exclude={"password"})
        instance.save()
        return instance


class TeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = Team
        fields = ("id", "name", "slug")


class UserPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserPreference
        fields = ("display_name", "theme", "notify_etl", "notify_quality", "notify_queue")

    def validate_display_name(self, value):
        return value.strip()


class NotificationSerializer(serializers.ModelSerializer):
    read = serializers.SerializerMethodField()
    team_name = serializers.CharField(source="team.name", read_only=True, allow_null=True)

    class Meta:
        from accounts.models import Notification
        model = Notification
        fields = ("id", "event_type", "title", "description", "created_at", "read_at", "read", "team_name", "related_run_id")
        read_only_fields = fields

    def get_read(self, obj):
        return obj.read_at is not None
