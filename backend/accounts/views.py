from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.models import Notification, Team, User, UserPreference
from accounts.permissions import IsAdminRole
from accounts.serializers import NotificationSerializer, TeamSerializer, UserPreferenceSerializer, UserSerializer


class LoginThrottle(AnonRateThrottle):
    scope = "anon"


class LoginView(TokenObtainPairView):
    throttle_classes = (LoginThrottle,)


class RefreshView(TokenRefreshView):
    throttle_classes = (LoginThrottle,)


class CurrentUserView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        user = request.user
        preferences, _ = UserPreference.objects.get_or_create(user=user)
        return Response({
            "id": user.pk,
            "email": user.email,
            "name": user.get_full_name(),
            "role": User.Role.ADMIN if user.is_admin_role else User.Role.TEAM_USER,
            "team": ({"id": user.team_id, "name": user.team.name, "slug": user.team.slug}
                     if user.team_id else None),
            "preferences": UserPreferenceSerializer(preferences).data,
        })


class SettingsView(APIView):
    permission_classes = (IsAuthenticated,)

    @staticmethod
    def _payload(user, preferences):
        return {
            "id": user.pk, "email": user.email, "name": user.get_full_name(),
            "role": User.Role.ADMIN if user.is_admin_role else User.Role.TEAM_USER,
            "team": ({"id": user.team_id, "name": user.team.name, "slug": user.team.slug} if user.team_id else None),
            "preferences": UserPreferenceSerializer(preferences).data,
        }

    def get(self, request):
        preferences, _ = UserPreference.objects.get_or_create(user=request.user)
        return Response(self._payload(request.user, preferences))

    @transaction.atomic
    def patch(self, request):
        allowed = {"full_name", "display_name", "theme", "notify_etl", "notify_quality", "notify_queue"}
        forbidden = set(request.data) - allowed
        if forbidden:
            raise ValidationError({key: "This account field cannot be changed in Settings." for key in sorted(forbidden)})
        user = request.user
        if "full_name" in request.data:
            full_name = str(request.data["full_name"]).strip()
            if not full_name or len(full_name) > 160:
                raise ValidationError({"full_name": "Enter a display name between 1 and 160 characters."})
            user.full_name = full_name
            user.save(update_fields=("full_name", "updated_at"))
        preferences, _ = UserPreference.objects.get_or_create(user=user)
        serializer = UserPreferenceSerializer(preferences, data={key: value for key, value in request.data.items() if key in allowed - {"full_name"}}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self._payload(user, serializer.instance))


class ChangePasswordView(APIView):
    permission_classes = (IsAuthenticated,)

    @transaction.atomic
    def post(self, request):
        current = request.data.get("current_password", "")
        new = request.data.get("new_password", "")
        if not isinstance(current, str) or not request.user.check_password(current):
            raise ValidationError({"current_password": "Current password is incorrect."})
        if not isinstance(new, str) or not new:
            raise ValidationError({"new_password": "A new password is required."})
        try:
            validate_password(new, user=request.user)
        except DjangoValidationError as exc:
            raise ValidationError({"new_password": list(exc.messages)}) from exc
        request.user.set_password(new)
        request.user.save(update_fields=("password", "updated_at"))
        return Response({"detail": "Password changed successfully."})


class NotificationListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        from accounts.notifications import sync_warehouse_notifications
        try:
            sync_warehouse_notifications()
        except Exception:
            # Notification reads must remain available if the warehouse is offline.
            import logging
            logging.getLogger(__name__).exception("Could not synchronize warehouse notifications")
        notifications = Notification.objects.filter(recipient=request.user)
        if request.query_params.get("unread_only", "").lower() in {"1", "true", "yes"}:
            notifications = notifications.filter(read_at__isnull=True)
        return Response({"unread_count": Notification.objects.filter(recipient=request.user, read_at__isnull=True).count(),
                         "results": NotificationSerializer(notifications[:30], many=True).data})


class NotificationReadView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, notification_id=None):
        if notification_id is None:
            updated = Notification.objects.filter(recipient=request.user, read_at__isnull=True).update(read_at=timezone.now())
            return Response({"updated": updated})
        notification = Notification.objects.filter(recipient=request.user, pk=notification_id).first()
        if notification is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("Notification was not found.")
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=("read_at",))
        return Response(NotificationSerializer(notification).data)


class LogoutView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        refresh_value = request.data.get("refresh")
        if not refresh_value:
            return Response({"detail": "Refresh token is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            refresh = RefreshToken(refresh_value)
            if str(refresh.get("user_id")) != str(request.user.pk):
                return Response({"detail": "Refresh token does not belong to the authenticated user."},
                                status=status.HTTP_403_FORBIDDEN)
            refresh.blacklist()
        except TokenError:
            return Response({"detail": "Refresh token is invalid or expired."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_205_RESET_CONTENT)


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.select_related("team").all()
    serializer_class = UserSerializer
    permission_classes = (IsAdminRole,)


class TeamListView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        return Response(TeamSerializer(Team.objects.all(), many=True).data)
