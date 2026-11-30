from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    icon = serializers.CharField(read_only=True)

    class Meta:
        model = Notification
        fields = ["id", "kind", "icon", "title", "message", "link", "is_read", "created_at"]


class NotificationViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """/notifications/?unread=1&kind=interview"""

    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        qs = self.request.user.notifications.all()
        if self.action == "list":
            if self.request.query_params.get("unread") == "1":
                qs = qs.filter(is_read=False)
            kind = self.request.query_params.get("kind")
            if kind in Notification.Kind.values:
                qs = qs.filter(kind=kind)
        return qs

    def list(self, request, *args, **kwargs):
        resp = super().list(request, *args, **kwargs)
        resp.data["unread"] = request.user.notifications.filter(is_read=False).count()
        return resp

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        n = self.get_object()
        if not n.is_read:
            n.is_read, n.read_at = True, timezone.now()
            n.save(update_fields=["is_read", "read_at", "updated_at"])
        return Response(self.get_serializer(n).data)

    @action(detail=False, methods=["post"])
    def read_all(self, request):
        count = request.user.notifications.filter(is_read=False).update(is_read=True, read_at=timezone.now())
        return Response({"marked": count})
