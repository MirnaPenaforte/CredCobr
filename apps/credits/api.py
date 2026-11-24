from django.db.models import Q
from rest_framework import generics, permissions
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CreditRecord, CreditSnapshot
from .serializers import CreditRecordSerializer


class CreditViewerPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user.is_authenticated
            and (request.user.is_superuser or request.user.role in {"administrator", "manager"})
        )


class CreditPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


ORDER_FIELDS = {
    "customer_name", "customer_code", "credit_limit", "available_limit",
    "overdue_title_count", "average_overdue_days", "largest_purchase",
    "last_purchase", "seller", "supervisor",
}


class CreditRecordQueryMixin:
    permission_classes = [CreditViewerPermission]

    def get_queryset(self):
        queryset = CreditRecord.objects.filter(snapshot__is_active=True)
        params = self.request.query_params
        query = params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(customer_code__icontains=query)
                | Q(customer_name__icontains=query)
                | Q(document__icontains=query)
            )
        for parameter, lookup in {
            "seller": "seller__iexact",
            "supervisor": "supervisor__iexact",
            "establishment": "establishments__icontains",
        }.items():
            value = params.get(parameter, "").strip()
            if value:
                queryset = queryset.filter(**{lookup: value})
        ordering = params.get("ordering", "customer_name").strip()
        field = ordering.lstrip("-")
        if field not in ORDER_FIELDS or ordering.count("-") > 1 or ("-" in ordering and not ordering.startswith("-")):
            raise ValidationError({"ordering": "Campo de ordenação inválido."})
        return queryset.order_by(ordering, "pk")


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
