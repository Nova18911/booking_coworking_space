from django.urls import path

from . import admin_views, views

urlpatterns = [
    path("spaces/<int:space_id>/calendar", views.space_calendar, name="space-calendar"),
    path("bookings/calculate", views.calculate, name="booking-calculate"),
    path("bookings/my", views.my_bookings, name="bookings-my"),
    path("bookings", views.create, name="booking-create"),
    path("bookings/<int:booking_id>/cancel-terms", views.cancel_terms, name="booking-cancel-terms"),
    path("bookings/<int:booking_id>", views.cancel, name="booking-cancel"),
    # администратор
    path("admin/bookings", admin_views.bookings_list, name="admin-bookings"),
    path("admin/bookings/<int:booking_id>/confirm", admin_views.confirm, name="admin-booking-confirm"),
    path("admin/bookings/<int:booking_id>/reject", admin_views.reject, name="admin-booking-reject"),
    path("subscriptions/balance", views.subscription_balance, name="subscription-balance"),
]