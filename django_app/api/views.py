"""api/views.py"""

from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from django.db.models import Q
from drf_spectacular.utils import extend_schema, OpenApiParameter

from companies.models import (
    DimCompany, DimSector, FactProfitLoss,
    FactBalanceSheet, FactCashFlow, FactAnalysis,
    FactMlScores, FactProsCons,
)
from .serializers import (
    CompanyListSerializer, CompanyDetailSerializer, CompanyFullSerializer,
    SectorSerializer, ProfitLossSerializer, BalanceSheetSerializer,
    CashFlowSerializer, AnalysisSerializer, HealthScoreSerializer,
    ProsConsSerializer,
)


class SectorViewSet(viewsets.ReadOnlyModelViewSet):
    """List all sectors and the companies in each sector."""
    queryset = DimSector.objects.all()
    serializer_class = SectorSerializer

    @action(detail=True, url_path="companies")
    def companies(self, request, pk=None):
        sector = self.get_object()
        qs = DimCompany.objects.filter(sector=sector)
        serializer = CompanyListSerializer(qs, many=True)
        return Response(serializer.data)


class CompanyViewSet(viewsets.ReadOnlyModelViewSet):
    """
    List and retrieve Nifty 100 companies.
    Filter by ?sector=IT or ?q=tata for full text search.
    """
    queryset = DimCompany.objects.select_related("sector").all()
    serializer_class = CompanyListSerializer
    lookup_field = "symbol"
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["company_name", "roce_pct", "roe_pct"]
    ordering = ["company_name"]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return CompanyDetailSerializer
        return CompanyListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        q      = self.request.query_params.get("q")
        sector = self.request.query_params.get("sector")
        if q:
            qs = qs.filter(
                Q(company_name__icontains=q) | Q(symbol__icontains=q)
            )
        if sector:
            qs = qs.filter(sector__sector_code__iexact=sector)
        return qs

    @extend_schema(summary="Full company data (channel partner endpoint)")
    @action(detail=True, url_path="full")
    def full(self, request, symbol=None):
        """Returns all financial data for a single company in one response."""
        company = self.get_object()
        serializer = CompanyFullSerializer(company)
        return Response(serializer.data)

    @action(detail=True, url_path="profit-loss")
    def profit_loss(self, request, symbol=None):
        company = self.get_object()
        qs = FactProfitLoss.objects.filter(symbol=company.symbol).order_by("year_id")
        return Response(ProfitLossSerializer(qs, many=True).data)

    @action(detail=True, url_path="balance-sheet")
    def balance_sheet(self, request, symbol=None):
        company = self.get_object()
        qs = FactBalanceSheet.objects.filter(symbol=company.symbol).order_by("year_id")
        return Response(BalanceSheetSerializer(qs, many=True).data)

    @action(detail=True, url_path="cash-flow")
    def cash_flow(self, request, symbol=None):
        company = self.get_object()
        qs = FactCashFlow.objects.filter(symbol=company.symbol).order_by("year_id")
        return Response(CashFlowSerializer(qs, many=True).data)

    @action(detail=True, url_path="analysis")
    def analysis(self, request, symbol=None):
        company = self.get_object()
        qs = FactAnalysis.objects.filter(symbol=company.symbol)
        return Response(AnalysisSerializer(qs, many=True).data)

    @action(detail=True, url_path="health-score")
    def health_score(self, request, symbol=None):
        company = self.get_object()
        score = (FactMlScores.objects
                 .filter(symbol=company.symbol)
                 .select_related("health_label")
                 .order_by("-computed_at")
                 .first())
        if not score:
            return Response({"detail": "No score computed yet."}, status=status.HTTP_404_NOT_FOUND)
        return Response(HealthScoreSerializer(score).data)

    @action(detail=True, url_path="pros-cons")
    def pros_cons(self, request, symbol=None):
        company = self.get_object()
        qs = FactProsCons.objects.filter(symbol=company.symbol)
        return Response(ProsConsSerializer(qs, many=True).data)


class HealthScoreLeaderboardView(viewsets.ReadOnlyModelViewSet):
    """
    GET /api/v1/leaderboard/ — Top companies ranked by health score.
    Supports ?limit=10&sector=IT
    """
    serializer_class = HealthScoreSerializer

    def get_queryset(self):
        from django.db import connection
        sector = self.request.query_params.get("sector")
        limit  = int(self.request.query_params.get("limit", 100))
        sector_filter = "AND ds.sector_code = %s" if sector else ""
        params = [sector, limit] if sector else [limit]

        with connection.cursor() as cur:
            cur.execute(f"""
                SELECT ms.symbol, ms.computed_at, ms.overall_score,
                       ms.profitability_score, ms.growth_score, ms.leverage_score,
                       ms.cashflow_score, ms.dividend_score, ms.trend_score,
                       ms.health_label_id, ms.model_version
                FROM fact_ml_scores ms
                JOIN dim_company dc ON ms.symbol = dc.symbol
                LEFT JOIN dim_sector ds ON dc.sector_id = ds.sector_id
                WHERE ms.id IN (
                    SELECT DISTINCT ON (symbol) id
                    FROM fact_ml_scores
                    ORDER BY symbol, computed_at DESC
                )
                {sector_filter}
                ORDER BY ms.overall_score DESC
                LIMIT %s
            """, params)
            cols = [c[0] for c in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]

        # Convert to model-like objects using raw queryset
        ids = [r["symbol"] for r in rows]
        return (FactMlScores.objects
                .filter(symbol__in=ids)
                .select_related("health_label")
                .order_by("-overall_score"))[:limit]