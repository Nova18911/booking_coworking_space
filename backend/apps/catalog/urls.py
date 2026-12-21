from django.urls import path

from . import views

urlpatterns = [
    # каталог (клиент и сотрудники)
    path("spaces", views.spaces_catalog, name="spaces"),
path("spaces/<int:space_id>", views.space_public, name="space"),
    path("services", views.services_public, name="services"),
    # администрирование
    path("admin/spaces", views.admin_spaces, name="admin-spaces"),
    path("admin/spaces/<int:space_id>", views.admin_space_detail, name="admin-space"),
    path("admin/tariffs", views.admin_tariffs, name="admin-tariffs"),
    path("admin/tariffs/<int:tariff_id>", views.admin_tariff_detail, name="admin-tariff"),
    path("admin/services", views.admin_services, name="admin-services"),
    path("admin/services/<int:service_id>", views.admin_service_detail, name="admin-service"),
]