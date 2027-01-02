from django.urls import path

from . import views

app_name = "partners"

urlpatterns = [
    path("r/<slug:slug>/", views.referral_landing, name="referral_landing"),
    path("contract/<str:token>/", views.contract_public, name="contract_public"),
    path("contract/<str:token>/download/", views.contract_download, name="contract_download"),
    path("contract/<str:token>/accept/", views.contract_accept, name="contract_accept"),
]
