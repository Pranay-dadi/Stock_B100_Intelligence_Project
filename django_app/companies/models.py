"""
companies/models.py
────────────────────
Django models that mirror the PostgreSQL star schema.
These are managed=False (unmanaged) because the schema is
already created by warehouse/schema.sql via Docker init.
"""

from django.db import models


class DimSector(models.Model):
    sector_id   = models.AutoField(primary_key=True)
    sector_name = models.CharField(max_length=100, unique=True)
    sector_code = models.CharField(max_length=20,  unique=True)
    description = models.TextField(null=True, blank=True)

    class Meta:
        managed  = False
        db_table = "dim_sector"
        ordering = ["sector_name"]

    def __str__(self):
        return self.sector_name


class DimCompany(models.Model):
    symbol        = models.CharField(max_length=20, primary_key=True)
    company_name  = models.CharField(max_length=200)
    sector        = models.ForeignKey(
        DimSector, on_delete=models.SET_NULL,
        null=True, blank=True, db_column="sector_id"
    )
    sub_sector    = models.CharField(max_length=100, null=True, blank=True)
    company_logo  = models.TextField(null=True, blank=True)
    website       = models.TextField(null=True, blank=True)
    nse_url       = models.TextField(null=True, blank=True)
    bse_url       = models.TextField(null=True, blank=True)
    face_value    = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    book_value    = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    roce_pct      = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    roe_pct       = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    about_company = models.TextField(null=True, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        managed  = False
        db_table = "dim_company"
        ordering = ["company_name"]

    def __str__(self):
        return f"{self.symbol} — {self.company_name}"


class DimYear(models.Model):
    year_id      = models.AutoField(primary_key=True)
    year_label   = models.CharField(max_length=20, unique=True)
    fiscal_year  = models.IntegerField(null=True)
    quarter      = models.CharField(max_length=5, null=True)
    is_ttm       = models.BooleanField(default=False)
    is_half_year = models.BooleanField(default=False)
    sort_order   = models.IntegerField()

    class Meta:
        managed  = False
        db_table = "dim_year"
        ordering = ["sort_order"]

    def __str__(self):
        return self.year_label


class DimHealthLabel(models.Model):
    label_id   = models.AutoField(primary_key=True)
    label_name = models.CharField(max_length=20, unique=True)
    min_score  = models.DecimalField(max_digits=5, decimal_places=2)
    max_score  = models.DecimalField(max_digits=5, decimal_places=2)
    color_hex  = models.CharField(max_length=7)

    class Meta:
        managed  = False
        db_table = "dim_health_label"

    def __str__(self):
        return self.label_name


class FactProfitLoss(models.Model):
    id                    = models.BigAutoField(primary_key=True)
    symbol                = models.CharField(max_length=20, db_index=True)
    year_id               = models.IntegerField()
    sales                 = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    expenses              = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    operating_profit      = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    opm_pct               = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    other_income          = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    interest              = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    depreciation          = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    profit_before_tax     = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    tax_pct               = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    net_profit            = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    eps                   = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    dividend_payout_pct   = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    net_profit_margin_pct = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    expense_ratio_pct     = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    interest_coverage     = models.DecimalField(max_digits=10, decimal_places=2, null=True)

    class Meta:
        managed  = False
        db_table = "fact_profit_loss"
        unique_together = [("symbol", "year_id")]

    def __str__(self):
        return f"{self.symbol} Y{self.year_id}"


class FactBalanceSheet(models.Model):
    id                = models.BigAutoField(primary_key=True)
    symbol            = models.CharField(max_length=20, db_index=True)
    year_id           = models.IntegerField()
    equity_capital    = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    reserves          = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    borrowings        = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    other_liabilities = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    total_liabilities = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    fixed_assets      = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    cwip              = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    investments       = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    other_assets      = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    total_assets      = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    debt_to_equity    = models.DecimalField(max_digits=10, decimal_places=4, null=True)
    equity_ratio      = models.DecimalField(max_digits=8, decimal_places=4, null=True)

    class Meta:
        managed  = False
        db_table = "fact_balance_sheet"
        unique_together = [("symbol", "year_id")]


class FactCashFlow(models.Model):
    id                 = models.BigAutoField(primary_key=True)
    symbol             = models.CharField(max_length=20, db_index=True)
    year_id            = models.IntegerField()
    operating_activity = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    investing_activity = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    financing_activity = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    net_cash_flow      = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    free_cash_flow     = models.DecimalField(max_digits=18, decimal_places=2, null=True)

    class Meta:
        managed  = False
        db_table = "fact_cash_flow"
        unique_together = [("symbol", "year_id")]


class FactAnalysis(models.Model):
    id                           = models.BigAutoField(primary_key=True)
    symbol                       = models.CharField(max_length=20, db_index=True)
    period_label                 = models.CharField(max_length=10)
    compounded_sales_growth_pct  = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    compounded_profit_growth_pct = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    stock_price_cagr_pct         = models.DecimalField(max_digits=8, decimal_places=2, null=True)
    roe_pct                      = models.DecimalField(max_digits=8, decimal_places=2, null=True)

    class Meta:
        managed  = False
        db_table = "fact_analysis"
        unique_together = [("symbol", "period_label")]


class FactMlScores(models.Model):
    id                  = models.BigAutoField(primary_key=True)
    symbol              = models.CharField(max_length=20, db_index=True)
    computed_at         = models.DateTimeField()
    overall_score       = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    profitability_score = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    growth_score        = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    leverage_score      = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    cashflow_score      = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    dividend_score      = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    trend_score         = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    health_label        = models.ForeignKey(
        DimHealthLabel, on_delete=models.SET_NULL,
        null=True, db_column="health_label_id"
    )
    model_version       = models.CharField(max_length=20, default="v1.0")

    class Meta:
        managed  = False
        db_table = "fact_ml_scores"

    def __str__(self):
        return f"{self.symbol} → {self.overall_score}"


class FactProsCons(models.Model):
    id           = models.BigAutoField(primary_key=True)
    symbol       = models.CharField(max_length=20, db_index=True)
    is_pro       = models.BooleanField()
    category     = models.CharField(max_length=100, null=True, blank=True)
    insight_text = models.TextField()
    source       = models.CharField(max_length=10, default="MANUAL")
    confidence   = models.DecimalField(max_digits=4, decimal_places=3, default=1.0)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed  = False
        db_table = "fact_pros_cons"