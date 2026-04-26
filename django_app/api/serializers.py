"""api/serializers.py"""

from rest_framework import serializers
from companies.models import (
    DimCompany, DimSector, FactProfitLoss,
    FactBalanceSheet, FactCashFlow, FactAnalysis,
    FactMlScores, FactProsCons,
)


class SectorSerializer(serializers.ModelSerializer):
    class Meta:
        model  = DimSector
        fields = ["sector_id", "sector_name", "sector_code"]


class CompanyListSerializer(serializers.ModelSerializer):
    sector_name = serializers.CharField(source="sector.sector_name", read_only=True)

    class Meta:
        model  = DimCompany
        fields = [
            "symbol", "company_name", "sector_name",
            "face_value", "book_value", "roce_pct", "roe_pct",
            "company_logo", "website",
        ]


class CompanyDetailSerializer(serializers.ModelSerializer):
    sector_name = serializers.CharField(source="sector.sector_name", read_only=True)

    class Meta:
        model  = DimCompany
        fields = "__all__"


class ProfitLossSerializer(serializers.ModelSerializer):
    class Meta:
        model  = FactProfitLoss
        exclude = ["id"]


class BalanceSheetSerializer(serializers.ModelSerializer):
    class Meta:
        model  = FactBalanceSheet
        exclude = ["id"]


class CashFlowSerializer(serializers.ModelSerializer):
    class Meta:
        model  = FactCashFlow
        exclude = ["id"]


class AnalysisSerializer(serializers.ModelSerializer):
    class Meta:
        model  = FactAnalysis
        exclude = ["id"]


class HealthScoreSerializer(serializers.ModelSerializer):
    health_label = serializers.CharField(source="health_label.label_name", read_only=True)
    health_color = serializers.CharField(source="health_label.color_hex",  read_only=True)

    class Meta:
        model  = FactMlScores
        fields = [
            "symbol", "computed_at", "overall_score",
            "profitability_score", "growth_score", "leverage_score",
            "cashflow_score", "dividend_score", "trend_score",
            "health_label", "health_color", "model_version",
        ]


class ProsConsSerializer(serializers.ModelSerializer):
    class Meta:
        model  = FactProsCons
        fields = ["is_pro", "category", "insight_text", "source", "confidence"]


class CompanyFullSerializer(serializers.ModelSerializer):
    """All data in one response — for channel partners."""
    sector_name   = serializers.CharField(source="sector.sector_name", read_only=True)
    profit_loss   = serializers.SerializerMethodField()
    balance_sheet = serializers.SerializerMethodField()
    cash_flow     = serializers.SerializerMethodField()
    analysis      = serializers.SerializerMethodField()
    health_score  = serializers.SerializerMethodField()
    pros_cons     = serializers.SerializerMethodField()

    class Meta:
        model  = DimCompany
        fields = [
            "symbol", "company_name", "sector_name",
            "face_value", "book_value", "roce_pct", "roe_pct",
            "company_logo", "website", "about_company",
            "profit_loss", "balance_sheet", "cash_flow",
            "analysis", "health_score", "pros_cons",
        ]

    def get_profit_loss(self, obj):
        qs = FactProfitLoss.objects.filter(symbol=obj.symbol).order_by("year_id")
        return ProfitLossSerializer(qs, many=True).data

    def get_balance_sheet(self, obj):
        qs = FactBalanceSheet.objects.filter(symbol=obj.symbol).order_by("year_id")
        return BalanceSheetSerializer(qs, many=True).data

    def get_cash_flow(self, obj):
        qs = FactCashFlow.objects.filter(symbol=obj.symbol).order_by("year_id")
        return CashFlowSerializer(qs, many=True).data

    def get_analysis(self, obj):
        qs = FactAnalysis.objects.filter(symbol=obj.symbol)
        return AnalysisSerializer(qs, many=True).data

    def get_health_score(self, obj):
        score = (FactMlScores.objects
                 .filter(symbol=obj.symbol)
                 .select_related("health_label")
                 .order_by("-computed_at")
                 .first())
        return HealthScoreSerializer(score).data if score else None

    def get_pros_cons(self, obj):
        qs = FactProsCons.objects.filter(symbol=obj.symbol)
        return ProsConsSerializer(qs, many=True).data