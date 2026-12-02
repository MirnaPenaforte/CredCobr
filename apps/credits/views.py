from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
import re

from .export import build_credit_workbook
from .pdf import build_credit_pdf
from .models import CreditRecord, CreditSnapshot
from .permissions import can_view_credits
from .query import credit_records


@login_required
@require_GET
def credit_list(request):
    if not can_view_credits(request.user):
        raise PermissionDenied

    snapshot = CreditSnapshot.objects.filter(is_active=True).first()
    filters = {name: request.GET.get(name, "").strip() for name in (
        "q", "seller", "supervisor", "establishment", "ordering",
    )}
    try:
        queryset = credit_records(request.GET)
    except ValueError:
        return HttpResponseBadRequest("Ordenação inválida.")
    page = Paginator(queryset, 25).get_page(request.GET.get("page"))
    query_params = request.GET.copy()
    query_params.pop("page", None)
    return render(request, "credits/list.html", {
        "snapshot": snapshot,
        "page": page,
        "filters": filters,
        "query_string": query_params.urlencode(),
        "detail_query_string": request.GET.urlencode(),
    })


@login_required
@never_cache
@require_GET
def credit_export(request):
    if not can_view_credits(request.user):
        raise PermissionDenied
    if not CreditSnapshot.objects.filter(is_active=True).exists():
        raise Http404("A posição de créditos ainda não foi carregada.")
    try:
        records = credit_records(request.GET)
    except ValueError:
        return HttpResponseBadRequest("Ordenação inválida.")
    file = build_credit_workbook(records)
    filename = f"creditos_filtrados_{timezone.localtime():%Y%m%d_%H%M}.xlsx"
    return FileResponse(
        file, as_attachment=True, filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@login_required
@require_GET
def credit_detail(request, pk: int):
    if not can_view_credits(request.user):
        raise PermissionDenied

    record = get_object_or_404(CreditRecord.objects.select_related("snapshot"), pk=pk, snapshot__is_active=True)
    other_associations = CreditRecord.objects.filter(
        snapshot=record.snapshot, customer_code=record.customer_code,
    ).exclude(pk=record.pk).order_by("seller", "supervisor", "pk")
    return render(request, "credits/detail.html", {
        "record": record,
        "other_associations": other_associations,
        "return_query_string": request.GET.urlencode(),
    })


@login_required
@never_cache
@require_GET
def credit_detail_pdf(request, pk: int):
    if not can_view_credits(request.user):
        raise PermissionDenied
    record = get_object_or_404(CreditRecord.objects.select_related("snapshot"), pk=pk, snapshot__is_active=True)
    associations = list(CreditRecord.objects.filter(
        snapshot=record.snapshot, customer_code=record.customer_code,
    ).exclude(pk=record.pk).order_by("seller", "supervisor", "pk"))
    filename_code = re.sub(r"[^A-Za-z0-9_-]", "_", record.customer_code)
    filename = f"credito_cliente_{filename_code}.pdf"
    return FileResponse(
        build_credit_pdf(record, associations), as_attachment=True, filename=filename,
        content_type="application/pdf",
    )
