#!/usr/bin/env bash
# Builds report/report.pdf and report/cfo_memo.pdf from the markdown.
# Needs pandoc and Google Chrome (or Chromium). Run from the repo root:
#     bash report/build_pdfs.sh
set -euo pipefail
cd "$(dirname "$0")"

# The report gets an appendix with every query (taken from outputs/answer_table.md)
{ cat report.md; printf '\n\n## Appendix: the query behind each answer\n\n';
  sed -n '/^## Queries/,$p' ../outputs/answer_table.md | tail -n +2; } > _report_full.md

for doc in _report_full cfo_memo; do
  extra=""; [ "$doc" = cfo_memo ] && extra="-c memo.css"
  pandoc "$doc.md" -s --metadata lang=en -c style.css $extra --embed-resources -o "$doc.html"
done
for pair in "_report_full:report" "cfo_memo:cfo_memo"; do
  src=${pair%%:*}; dst=${pair##*:}
  google-chrome --headless=new --no-sandbox --disable-gpu --no-pdf-header-footer \
      --print-to-pdf="$dst.pdf" "file://$PWD/$src.html" 2>/dev/null
done
rm -f _report_full.md _report_full.html cfo_memo.html
echo "built report/report.pdf and report/cfo_memo.pdf"
