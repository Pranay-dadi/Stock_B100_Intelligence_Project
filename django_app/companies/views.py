"""companies/views.py"""

from django.shortcuts import render, get_object_or_404
from django.db.models import Q
from django.core.cache import cache

from .models import (
    DimCompany, DimSector, FactProfitLoss,
    FactBalanceSheet, FactCashFlow, FactAnalysis,
    FactMlScores, FactProsCons, DimYear,
)


def _get_year_map():
    """Return {year_id: year_label} mapping."""
    cache_key = "year_map"
    data = cache.get(cache_key)
    if not data:
        data = {y.year_id: y.year_label
                for y in DimYear.objects.order_by("sort_order")}
        cache.set(cache_key, data, 3600)
    return data


def home(request):
    """Landing page — sector overview + top companies by health score."""
    sectors = DimSector.objects.all()
    # Latest ML scores
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute("""
            SELECT dc.symbol, dc.company_name, ds.sector_name,
                   ms.overall_score, hl.label_name, hl.color_hex
            FROM dim_company dc
            JOIN (
                SELECT DISTINCT ON (symbol)
                       symbol, overall_score, health_label_id
                FROM fact_ml_scores
                ORDER BY symbol, computed_at DESC
            ) ms ON dc.symbol = ms.symbol
            JOIN dim_health_label hl ON ms.health_label_id = hl.label_id
            LEFT JOIN dim_sector ds ON dc.sector_id = ds.sector_id
            ORDER BY ms.overall_score DESC
            LIMIT 20
        """)
        cols = [c[0] for c in cur.description]
        top_companies = [dict(zip(cols, row)) for row in cur.fetchall()]

    return render(request, "companies/home.html", {
        "sectors":       sectors,
        "top_companies": top_companies,
    })


def sector_list(request):
    sectors = DimSector.objects.all()
    sector_data = []
    for s in sectors:
        companies = DimCompany.objects.filter(sector=s).count()
        sector_data.append({"sector": s, "count": companies})
    return render(request, "companies/sector_list.html", {"sector_data": sector_data})


def company_list(request):
    q      = request.GET.get("q", "")
    sector = request.GET.get("sector", "")
    health = request.GET.get("health", "")

    companies = DimCompany.objects.select_related("sector").all()
    if q:
        companies = companies.filter(
            Q(company_name__icontains=q) | Q(symbol__icontains=q)
        )
    if sector:
        companies = companies.filter(sector__sector_code=sector)

    sectors = DimSector.objects.all()
    return render(request, "companies/company_list.html", {
        "companies": companies,
        "sectors":   sectors,
        "query":     q,
        "selected_sector": sector,
    })


def company_detail(request, symbol: str):
    company = get_object_or_404(DimCompany, symbol=symbol.upper())

    cache_key = f"company_detail_{symbol}"
    ctx = cache.get(cache_key)
    if not ctx:
        year_map = _get_year_map()

        pl_qs = (FactProfitLoss.objects
                 .filter(symbol=symbol)
                 .order_by("year_id"))
        pl_data = [
            {
                "year":           year_map.get(r.year_id, str(r.year_id)),
                "sales":          float(r.sales or 0),
                "net_profit":     float(r.net_profit or 0),
                "opm_pct":        float(r.opm_pct or 0),
                "npm_pct":        float(r.net_profit_margin_pct or 0),
                "eps":            float(r.eps or 0),
            }
            for r in pl_qs
        ]

        bs_qs = (FactBalanceSheet.objects
                 .filter(symbol=symbol)
                 .order_by("year_id"))
        bs_data = [
            {
                "year":           year_map.get(r.year_id, str(r.year_id)),
                "total_assets":   float(r.total_assets or 0),
                "borrowings":     float(r.borrowings or 0),
                "debt_to_equity": float(r.debt_to_equity or 0),
            }
            for r in bs_qs
        ]

        cf_qs = (FactCashFlow.objects
                 .filter(symbol=symbol)
                 .order_by("year_id"))
        cf_data = [
            {
                "year":           year_map.get(r.year_id, str(r.year_id)),
                "operating":      float(r.operating_activity or 0),
                "free_cash_flow": float(r.free_cash_flow or 0),
            }
            for r in cf_qs
        ]

        analysis = {
            row.period_label: {
                "sales_growth":  float(row.compounded_sales_growth_pct or 0),
                "profit_growth": float(row.compounded_profit_growth_pct or 0),
                "stock_cagr":    float(row.stock_price_cagr_pct or 0),
                "roe":           float(row.roe_pct or 0),
            }
            for row in FactAnalysis.objects.filter(symbol=symbol)
        }

        latest_score = (FactMlScores.objects
                        .filter(symbol=symbol)
                        .select_related("health_label")
                        .order_by("-computed_at")
                        .first())

        pros = list(FactProsCons.objects
                    .filter(symbol=symbol, is_pro=True)
                    .values_list("insight_text", flat=True))
        cons = list(FactProsCons.objects
                    .filter(symbol=symbol, is_pro=False)
                    .values_list("insight_text", flat=True))

        ctx = {
            "company":      company,
            "pl_data":      pl_data,
            "bs_data":      bs_data,
            "cf_data":      cf_data,
            "analysis":     analysis,
            "latest_score": latest_score,
            "pros":         pros,
            "cons":         cons,
        }
        cache.set(cache_key, ctx, 1800)

    return render(request, "companies/company_detail.html", ctx)