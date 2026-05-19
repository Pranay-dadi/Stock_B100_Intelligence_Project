#!/bin/bash
# scripts/export_for_powerbi.sh
# Exports all warehouse tables to CSVs for Power BI (dual-boot workflow)

OUTDIR="$HOME/Documents/Bold_Analytics_Internship/StockProject/data/powerbi_export"
mkdir -p "$OUTDIR"
PSQL="psql -U b100user -d b100intel -h localhost -p 5431"

echo "Exporting warehouse tables to: $OUTDIR"
echo ""

tables=(
  "dim_company"
  "dim_year"
  "dim_sector"
  "dim_health_label"
  "fact_profit_loss"
  "fact_balance_sheet"
  "fact_cash_flow"
  "fact_analysis"
  "fact_pros_cons"
  "dim_document"
)

for t in "${tables[@]}"; do
  echo "  → $t"
  $PSQL -c "\COPY $t TO '$OUTDIR/${t}.csv' CSV HEADER;"
done

echo "  → fact_ml_scores (latest per company)"
$PSQL -c "\COPY (
  SELECT DISTINCT ON (symbol) *
  FROM fact_ml_scores
  ORDER BY symbol, computed_at DESC
) TO '$OUTDIR/fact_ml_scores.csv' CSV HEADER;"

echo ""
echo "✓ Export complete!"
echo ""
echo "Row counts:"
for f in "$OUTDIR"/*.csv; do
  count=$(tail -n +2 "$f" | wc -l)
  printf "  %6d rows  →  %s\n" "$count" "$(basename $f)"
done

echo ""
echo "Zipping..."
cd "$(dirname "$OUTDIR")"
zip -r powerbi_data.zip powerbi_export/
echo "✓ Zip ready: $(dirname "$OUTDIR")/powerbi_data.zip"
