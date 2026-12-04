"""Querysets for titles that still belong to the collection portfolio."""

from .models import Receivable


COLLECTIBLE_STATUSES = (
    Receivable.FinancialStatus.OPEN,
    Receivable.FinancialStatus.PARTIALLY_PAID,
)


def for_collection(queryset):
    return queryset.filter(is_current=True, financial_status__in=COLLECTIBLE_STATUSES)
