from django.urls import path

from .views import FaqView, TicketView, TrackView

urlpatterns = [
    path("faq/", FaqView.as_view(), name="faq"),
    path("ticket/", TicketView.as_view(), name="ticket"),
    path("track/", TrackView.as_view(), name="track"),
]
