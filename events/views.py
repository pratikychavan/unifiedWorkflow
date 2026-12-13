from django.conf import settings
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from events.models import EventReceipt
from events.serializers import EventIngestSerializer, EventReceiptSerializer
from events.services import ingest_event


class EventWebhookAuthentication:
    """Simple shared-token auth for event ingress."""

    def authenticate(self, request):
        token = request.headers.get("X-Event-Token") or request.META.get("HTTP_X_EVENT_TOKEN")
        expected = getattr(settings, "EVENT_WEBHOOK_TOKEN", "")
        if token and expected and token == expected:
            return (None, token)
        return None


class EventIngestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        token = request.headers.get("X-Event-Token") or ""
        if token != getattr(settings, "EVENT_WEBHOOK_TOKEN", ""):
            return Response({"detail": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)
        ser = EventIngestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        key = ser.validated_data["idempotency_key"]
        existed = EventReceipt.objects.filter(idempotency_key=key).exists()
        receipt = ingest_event(
            idempotency_key=key,
            event_type=ser.validated_data["event_type"],
            task_id=ser.validated_data["task_id"],
            payload=ser.validated_data.get("payload") or {},
        )
        code = status.HTTP_200_OK if existed else status.HTTP_201_CREATED
        return Response(EventReceiptSerializer(receipt).data, status=code)


class EventReceiptViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = EventReceipt.objects.all().order_by("-created_at")
    serializer_class = EventReceiptSerializer
    permission_classes = [IsAuthenticated]
