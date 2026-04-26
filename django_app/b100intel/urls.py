"""b100intel/urls.py"""

from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import (
    SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView
)

urlpatterns = [
    path("admin/",    admin.site.urls),
    # Public website
    path("",          include("companies.urls")),
    # REST API v1
    path("api/v1/",   include("api.urls")),
    # API docs
    path("api/schema/",         SpectacularAPIView.as_view(),   name="schema"),
    path("api/docs/",           SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/docs/redoc/",     SpectacularRedocView.as_view(url_name="schema"),   name="redoc"),
]