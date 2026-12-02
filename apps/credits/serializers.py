from rest_framework import serializers

from .models import CreditRecord


class CreditRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditRecord
        fields = (
            "id", "customer_code", "customer_name", "document", "credit_limit",
            "available_limit", "overdue_title_count", "average_overdue_days",
            "largest_overdue_days", "largest_purchase", "last_purchase", "seller",
            "supervisor_code", "supervisor", "establishment_code", "establishments",
        )
