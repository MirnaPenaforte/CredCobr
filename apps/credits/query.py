from django.db.models import Q

from .models import CreditRecord


ORDER_FIELDS = {
    "customer_name", "customer_code", "credit_limit", "available_limit",
    "overdue_title_count", "average_overdue_days", "largest_overdue_days",
    "largest_purchase", "last_purchase", "seller", "supervisor", "supervisor_code",
    "establishment_code", "establishments",
}

SUGGESTION_FIELDS = {
    "seller": "seller",
    "supervisor": "supervisor",
    "establishment": "establishments",
}


def credit_records(params):
    queryset = CreditRecord.objects.filter(snapshot__is_active=True)
    query = params.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(customer_code__icontains=query)
            | Q(customer_name__icontains=query)
            | Q(document__icontains=query)
        )
    for parameter, lookup in {
        "seller": "seller__iexact",
        "establishment": "establishments__icontains",
    }.items():
        value = params.get(parameter, "").strip()
        if value:
            queryset = queryset.filter(**{lookup: value})
    supervisor = params.get("supervisor", "").strip()
    if supervisor:
        queryset = queryset.filter(
            Q(supervisor__iexact=supervisor) | Q(supervisor_code__iexact=supervisor)
        )
    ordering = params.get("ordering", "customer_name").strip()
    field = ordering[1:] if ordering.startswith("-") else ordering
    if field not in ORDER_FIELDS:
        raise ValueError("Campo de ordenação inválido.")
    return queryset.order_by(ordering, "pk")


def credit_filter_suggestions(
    params, field: str, term: str, *, limit: int = 10, offset: int = 0, browse: bool = False,
) -> tuple[list[str], bool]:
    """Suggest values from the active snapshot constrained by the other filters."""
    if field not in {"q", *SUGGESTION_FIELDS}:
        raise ValueError("Filtro inválido.")
    other_filters = {
        name: params.get(name, "")
        for name in ("q", *SUGGESTION_FIELDS)
        if name != field
    }
    queryset = credit_records(other_filters)
    term = "" if browse else term.strip()[:100]
    if field == "supervisor":
        names = queryset.exclude(supervisor="")
        codes = queryset.exclude(supervisor_code="")
        if term:
            names = names.filter(supervisor__icontains=term)
            codes = codes.filter(supervisor_code__icontains=term)
        values = list(
            names.order_by().values_list("supervisor", flat=True)
            .union(codes.order_by().values_list("supervisor_code", flat=True))
            .order_by("supervisor")[offset:offset + limit + 1]
        )
        return values[:limit], len(values) > limit
    if field != "q":
        model_field = SUGGESTION_FIELDS[field]
        if term:
            queryset = queryset.filter(**{f"{model_field}__icontains": term})
        values = list(queryset.order_by(model_field).values_list(model_field, flat=True).distinct()[offset:offset + limit + 1])
        return values[:limit], len(values) > limit

    if browse:
        values = list(queryset.order_by("customer_name").values_list("customer_name", flat=True).distinct()[offset:offset + limit + 1])
        return values[:limit], len(values) > limit

    fields = ("customer_code", "document", "customer_name") if term.isdigit() else (
        "customer_name", "customer_code", "document",
    )
    suggestions = []
    for model_field in fields:
        matching = queryset
        if term:
            matching = matching.filter(**{f"{model_field}__icontains": term})
        for value in matching.order_by(model_field).values_list(model_field, flat=True).distinct()[:limit]:
            if value not in suggestions:
                suggestions.append(value)
            if len(suggestions) == limit:
                return suggestions, False
    return suggestions, False
