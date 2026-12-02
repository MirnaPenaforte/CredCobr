from django.urls import path

from .views import credit_detail, credit_detail_pdf, credit_export, credit_list


urlpatterns = [
    path("", credit_list, name="credit-list"),
    path("export/", credit_export, name="credit-export"),
    path("<int:pk>/pdf/", credit_detail_pdf, name="credit-detail-pdf"),
    path("<int:pk>/", credit_detail, name="credit-detail"),
]
