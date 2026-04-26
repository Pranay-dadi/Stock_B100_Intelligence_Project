"""companies/urls.py"""

from django.urls import path
from . import views

app_name = "companies"

urlpatterns = [
    path("",                        views.home,           name="home"),
    path("sectors/",                views.sector_list,    name="sector_list"),
    path("companies/",              views.company_list,   name="company_list"),
    path("companies/<str:symbol>/", views.company_detail, name="company_detail"),
]