from django.urls import path

from . import views

urlpatterns = [
    path("spaces/<int:space_id>/calendar", views.space_calendar, name="space-calendar"),
    path("bookings/calculate", views.calculate, name="booking-calculate"),
    path("bookings/my", views.my_bookings, name="bookings-my"),
    path("bookings", views.create, name="booking-create"),
    path("bookings/<int:booking_id>/cancel-terms", views.cancel_terms, name="booking-cancel-terms"),
    path("bookings/<int:booking_id>", views.cancel, name="booking-cancel"),
    path("subscriptions/balance", views.subscription_balance, name="subscription-balance"),
]