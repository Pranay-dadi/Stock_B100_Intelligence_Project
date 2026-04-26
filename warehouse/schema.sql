-- =============================================================================
-- B100 Intelligence — Star Schema DDL
-- PostgreSQL 15
-- Run order: dimensions first, then facts
-- =============================================================================

-- Drop in reverse dependency order (safe re-run)
DROP TABLE IF EXISTS fact_pros_cons      CASCADE;
DROP TABLE IF EXISTS fact_ml_scores      CASCADE;
DROP TABLE IF EXISTS fact_analysis       CASCADE;
DROP TABLE IF EXISTS fact_cash_flow      CASCADE;
DROP TABLE IF EXISTS fact_balance_sheet  CASCADE;
DROP TABLE IF EXISTS fact_profit_loss    CASCADE;
DROP TABLE IF EXISTS dim_health_label    CASCADE;
DROP TABLE IF EXISTS dim_sector          CASCADE;
DROP TABLE IF EXISTS dim_year            CASCADE;
DROP TABLE IF EXISTS dim_company         CASCADE;

-- =============================================================================
-- DIMENSION TABLES
-- =============================================================================

CREATE TABLE dim_sector (
    sector_id   SERIAL PRIMARY KEY,
    sector_name VARCHAR(100) NOT NULL UNIQUE,
    sector_code VARCHAR(20)  NOT NULL UNIQUE,
    description TEXT
);

CREATE TABLE dim_company (
    symbol        VARCHAR(20)  PRIMARY KEY,
    company_name  VARCHAR(200) NOT NULL,
    sector_id     INT          REFERENCES dim_sector(sector_id),
    sub_sector    VARCHAR(100),
    company_logo  TEXT,
    website       TEXT,
    nse_url       TEXT,
    bse_url       TEXT,
    face_value    NUMERIC(10,2),
    book_value    NUMERIC(12,2),
    roce_pct      NUMERIC(8,2),
    roe_pct       NUMERIC(8,2),
    about_company TEXT,
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    updated_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE dim_year (
    year_id      SERIAL PRIMARY KEY,
    year_label   VARCHAR(20) NOT NULL UNIQUE,   -- 'Mar 2024', 'TTM', 'Sep 2024'
    fiscal_year  INT,                            -- 2024
    quarter      VARCHAR(5),                     -- 'Q4', 'Q2', 'TTM'
    is_ttm       BOOLEAN DEFAULT FALSE,
    is_half_year BOOLEAN DEFAULT FALSE,
    sort_order   INT NOT NULL                    -- for chronological ordering
);

CREATE TABLE dim_health_label (
    label_id   SERIAL PRIMARY KEY,
    label_name VARCHAR(20)  NOT NULL UNIQUE,    -- EXCELLENT/GOOD/AVERAGE/WEAK/POOR
    min_score  NUMERIC(5,2) NOT NULL,
    max_score  NUMERIC(5,2) NOT NULL,
    color_hex  CHAR(7)      NOT NULL            -- '#2ECC71'
);

-- Seed health labels
INSERT INTO dim_health_label (label_name, min_score, max_score, color_hex) VALUES
    ('EXCELLENT', 80,  100, '#27AE60'),
    ('GOOD',      60,   79, '#2ECC71'),
    ('AVERAGE',   40,   59, '#F39C12'),
    ('WEAK',      20,   39, '#E67E22'),
    ('POOR',       0,   19, '#E74C3C');

-- =============================================================================
-- FACT TABLES
-- =============================================================================

CREATE TABLE fact_profit_loss (
    id                    BIGSERIAL PRIMARY KEY,
    symbol                VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    year_id               INT         NOT NULL REFERENCES dim_year(year_id),
    sales                 NUMERIC(18,2),
    expenses              NUMERIC(18,2),
    operating_profit      NUMERIC(18,2),
    opm_pct               NUMERIC(8,2),
    other_income          NUMERIC(18,2),
    interest              NUMERIC(18,2),
    depreciation          NUMERIC(18,2),
    profit_before_tax     NUMERIC(18,2),
    tax_pct               NUMERIC(8,2),
    net_profit            NUMERIC(18,2),
    eps                   NUMERIC(10,2),
    dividend_payout_pct   NUMERIC(8,2),
    -- Computed columns
    net_profit_margin_pct NUMERIC(8,2)  GENERATED ALWAYS AS (
        CASE WHEN sales <> 0 THEN ROUND((net_profit / sales) * 100, 2) ELSE NULL END
    ) STORED,
    expense_ratio_pct     NUMERIC(8,2)  GENERATED ALWAYS AS (
        CASE WHEN sales <> 0 THEN ROUND((expenses / sales) * 100, 2) ELSE NULL END
    ) STORED,
    interest_coverage     NUMERIC(10,2) GENERATED ALWAYS AS (
        CASE WHEN interest <> 0 THEN ROUND(operating_profit / interest, 2) ELSE NULL END
    ) STORED,
    created_at            TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (symbol, year_id)
);

CREATE TABLE fact_balance_sheet (
    id                BIGSERIAL PRIMARY KEY,
    symbol            VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    year_id           INT         NOT NULL REFERENCES dim_year(year_id),
    equity_capital    NUMERIC(18,2),
    reserves          NUMERIC(18,2),
    borrowings        NUMERIC(18,2),
    other_liabilities NUMERIC(18,2),
    total_liabilities NUMERIC(18,2),
    fixed_assets      NUMERIC(18,2),
    cwip              NUMERIC(18,2),
    investments       NUMERIC(18,2),
    other_assets      NUMERIC(18,2),
    total_assets      NUMERIC(18,2),
    -- Computed columns
    debt_to_equity    NUMERIC(10,4) GENERATED ALWAYS AS (
        CASE WHEN (equity_capital + reserves) > 0
             THEN ROUND(borrowings / (equity_capital + reserves), 4)
             ELSE NULL END
    ) STORED,
    equity_ratio      NUMERIC(8,4) GENERATED ALWAYS AS (
        CASE WHEN total_assets > 0
             THEN ROUND((equity_capital + reserves) / total_assets, 4)
             ELSE NULL END
    ) STORED,
    created_at        TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (symbol, year_id)
);

CREATE TABLE fact_cash_flow (
    id                    BIGSERIAL PRIMARY KEY,
    symbol                VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    year_id               INT         NOT NULL REFERENCES dim_year(year_id),
    operating_activity    NUMERIC(18,2),
    investing_activity    NUMERIC(18,2),
    financing_activity    NUMERIC(18,2),
    net_cash_flow         NUMERIC(18,2),
    -- Computed columns
    free_cash_flow        NUMERIC(18,2) GENERATED ALWAYS AS (
        operating_activity + investing_activity
    ) STORED,
    created_at            TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (symbol, year_id)
);

CREATE TABLE fact_analysis (
    id                           BIGSERIAL PRIMARY KEY,
    symbol                       VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    period_label                 VARCHAR(10) NOT NULL,   -- '10Y','5Y','3Y','TTM'
    compounded_sales_growth_pct  NUMERIC(8,2),
    compounded_profit_growth_pct NUMERIC(8,2),
    stock_price_cagr_pct         NUMERIC(8,2),
    roe_pct                      NUMERIC(8,2),
    created_at                   TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (symbol, period_label)
);

CREATE TABLE fact_ml_scores (
    id                  BIGSERIAL PRIMARY KEY,
    symbol              VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    overall_score       NUMERIC(5,2),
    profitability_score NUMERIC(5,2),
    growth_score        NUMERIC(5,2),
    leverage_score      NUMERIC(5,2),
    cashflow_score      NUMERIC(5,2),
    dividend_score      NUMERIC(5,2),
    trend_score         NUMERIC(5,2),
    health_label_id     INT REFERENCES dim_health_label(label_id),
    model_version       VARCHAR(20) DEFAULT 'v1.0',
    UNIQUE (symbol, computed_at)
);

CREATE TABLE fact_pros_cons (
    id           BIGSERIAL PRIMARY KEY,
    symbol       VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    is_pro       BOOLEAN NOT NULL,
    category     VARCHAR(100),
    insight_text TEXT    NOT NULL,
    source       VARCHAR(10) DEFAULT 'MANUAL' CHECK (source IN ('MANUAL','ML')),
    confidence   NUMERIC(4,3) DEFAULT 1.0,
    generated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE dim_document (
    id         BIGSERIAL PRIMARY KEY,
    symbol     VARCHAR(20) NOT NULL REFERENCES dim_company(symbol) ON DELETE CASCADE,
    year       INT         NOT NULL,
    report_url TEXT,
    UNIQUE (symbol, year)
);

-- =============================================================================
-- CROSS-TABLE COMPUTED VIEWS (used by Power BI)
-- =============================================================================

CREATE OR REPLACE VIEW v_profitability AS
SELECT
    pl.symbol,
    dc.company_name,
    ds.sector_name,
    dy.year_label,
    dy.fiscal_year,
    dy.sort_order,
    pl.sales,
    pl.net_profit,
    pl.net_profit_margin_pct,
    pl.opm_pct,
    pl.eps,
    pl.interest_coverage,
    bs.total_assets,
    CASE WHEN bs.total_assets > 0
         THEN ROUND((pl.net_profit / bs.total_assets) * 100, 2)
         ELSE NULL
    END AS return_on_assets_pct,
    CASE WHEN bs.total_assets > 0
         THEN ROUND(pl.sales / bs.total_assets, 4)
         ELSE NULL
    END AS asset_turnover
FROM fact_profit_loss pl
JOIN dim_company dc  ON pl.symbol  = dc.symbol
JOIN dim_year    dy  ON pl.year_id = dy.year_id
LEFT JOIN dim_sector   ds ON dc.sector_id = ds.sector_id
LEFT JOIN fact_balance_sheet bs ON pl.symbol = bs.symbol AND pl.year_id = bs.year_id;

CREATE OR REPLACE VIEW v_leverage AS
SELECT
    bs.symbol,
    dc.company_name,
    ds.sector_name,
    dy.year_label,
    dy.fiscal_year,
    dy.sort_order,
    bs.equity_capital,
    bs.reserves,
    bs.borrowings,
    bs.total_assets,
    bs.debt_to_equity,
    bs.equity_ratio,
    pl.interest_coverage,
    pl.net_profit
FROM fact_balance_sheet bs
JOIN dim_company dc ON bs.symbol  = dc.symbol
JOIN dim_year    dy ON bs.year_id = dy.year_id
LEFT JOIN dim_sector       ds ON dc.sector_id = ds.sector_id
LEFT JOIN fact_profit_loss pl ON bs.symbol = pl.symbol AND bs.year_id = pl.year_id;

CREATE OR REPLACE VIEW v_cashflow_quality AS
SELECT
    cf.symbol,
    dc.company_name,
    ds.sector_name,
    dy.year_label,
    dy.fiscal_year,
    dy.sort_order,
    cf.operating_activity,
    cf.investing_activity,
    cf.financing_activity,
    cf.net_cash_flow,
    cf.free_cash_flow,
    pl.net_profit,
    CASE WHEN pl.net_profit <> 0
         THEN ROUND(cf.operating_activity / pl.net_profit, 4)
         ELSE NULL
    END AS cash_conversion_ratio
FROM fact_cash_flow cf
JOIN dim_company dc ON cf.symbol  = dc.symbol
JOIN dim_year    dy ON cf.year_id = dy.year_id
LEFT JOIN dim_sector       ds ON dc.sector_id = ds.sector_id
LEFT JOIN fact_profit_loss pl ON cf.symbol = pl.symbol AND cf.year_id = pl.year_id;

CREATE OR REPLACE VIEW v_company_scorecard AS
SELECT
    dc.symbol,
    dc.company_name,
    ds.sector_name,
    dc.roce_pct,
    dc.roe_pct,
    dc.face_value,
    dc.book_value,
    ms.overall_score,
    ms.profitability_score,
    ms.growth_score,
    ms.leverage_score,
    ms.cashflow_score,
    ms.dividend_score,
    hl.label_name      AS health_label,
    hl.color_hex       AS health_color
FROM dim_company dc
LEFT JOIN dim_sector      ds ON dc.sector_id    = ds.sector_id
LEFT JOIN LATERAL (
    SELECT * FROM fact_ml_scores
    WHERE symbol = dc.symbol
    ORDER BY computed_at DESC LIMIT 1
) ms ON TRUE
LEFT JOIN dim_health_label hl ON ms.health_label_id = hl.label_id;

-- =============================================================================
-- INDEXES
-- =============================================================================

CREATE INDEX idx_fpl_symbol     ON fact_profit_loss(symbol);
CREATE INDEX idx_fpl_year       ON fact_profit_loss(year_id);
CREATE INDEX idx_fbs_symbol     ON fact_balance_sheet(symbol);
CREATE INDEX idx_fbs_year       ON fact_balance_sheet(year_id);
CREATE INDEX idx_fcf_symbol     ON fact_cash_flow(symbol);
CREATE INDEX idx_fcf_year       ON fact_cash_flow(year_id);
CREATE INDEX idx_fan_symbol     ON fact_analysis(symbol);
CREATE INDEX idx_fml_symbol     ON fact_ml_scores(symbol);
CREATE INDEX idx_fml_computed   ON fact_ml_scores(computed_at DESC);
CREATE INDEX idx_fpc_symbol     ON fact_pros_cons(symbol);
CREATE INDEX idx_dc_sector      ON dim_company(sector_id);
CREATE INDEX idx_dy_sort        ON dim_year(sort_order);
CREATE INDEX idx_dy_fiscal_year ON dim_year(fiscal_year);