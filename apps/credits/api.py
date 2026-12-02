from rest_framework import generics, permissions
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CreditSnapshot
from .permissions import can_view_credits
from .query import credit_filter_suggestions, credit_records
from .serializers import CreditRecordSerializer


class CreditViewerPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        return can_view_credits(request.user)


class CreditPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class CreditRecordQueryMixin:
    permission_classes = [CreditViewerPermission]

    def get_queryset(self):
        try:
            return credit_records(self.request.query_params)
        except ValueError as exc:
            raise ValidationError({"ordering": str(exc)}) from exc


class CreditRecordListView(CreditRecordQueryMixin, generics.ListAPIView):
    serializer_class = CreditRecordSerializer
    pagination_class = CreditPagination


class CreditRecordDetailView(CreditRecordQueryMixin, generics.RetrieveAPIView):
    serializer_class = CreditRecordSerializer


class CreditStatusView(APIView):
    permission_classes = [CreditViewerPermission]

    def get(self, request):
        snapshot = CreditSnapshot.objects.filter(is_active=True).first()
        if snapshot is None:
            return Response({"available": False, "row_count": 0, "loaded_at": None})
        return Response({
            "available": True,
            "row_count": snapshot.row_count,
            "loaded_at": snapshot.imported_at,
            "source": snapshot.source,
        })


class CreditFilterOptionsView(APIView):
    permission_classes = [CreditViewerPermission]

    def get(self, request):
        try:
            browse = request.query_params.get("browse") == "1"
            offset = int(request.query_params.get("offset", "0")) if browse else 0
            if offset < 0 or offset > 100000:
                raise ValueError("Posição de opções inválida.")
            options, has_more = credit_filter_suggestions(
                request.query_params,
                request.query_params.get("field", ""),
                request.query_params.get("term", ""),
                limit=100 if browse else 10,
                offset=offset,
                browse=browse,
            )
        except ValueError as exc:
            raise ValidationError({"field": str(exc)}) from exc
        response = Response({"options": options, "has_more": has_more})
        response["Cache-Control"] = "private, no-store"
        return response
