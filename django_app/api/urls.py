"""api/urls.py"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CompanyViewSet, SectorViewSet, HealthScoreLeaderboardView

router = DefaultRouter()
router.register("companies",   CompanyViewSet,            basename="company")
router.register("sectors",     SectorViewSet,             basename="sector")
router.register("leaderboard", HealthScoreLeaderboardView, basename="leaderboard")

urlpatterns = [
    path("", include(router.urls)),
]