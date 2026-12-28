# Collector report (20261228_084244)

- Sources: npm
- Queries: 'government chatbot', 'city 311 ai', 'public sector ai agent', 'permit assistant llm', 'benefits eligibility chatbot', 'civic tech llm', 'public records ai', 'municipal ai assistant'
- Mode: dry run (nothing saved)

## Numbers

| Measure | Count | Share |
|---|---|---|
| Results returned by sources | 200 | |
| Duplicates within this run | 78 | 39% |
| Unique candidates | 122 | |
| Already in the library | 1 | |
| Passed the keyword filter | 2 | 2% |
| Rejected by the filter | 120 | 98% |
| Added to review queue | 0 | |
| License known (unique candidates) | 116 | 95% |
| Has a description | 121 | 99% |
| Links checked | 0 | run with --check-links |

Missing for every candidate: risks, human oversight and evidence. Only a human reviewer can fill those in.

## Candidates that passed the filter

| Name | Source | Public-sector signals | AI signals | License |
|---|---|---|---|---|
| [@betanyc/nyc-311-mcp](https://github.com/BetaNYC/nyc-311-mcp) | npm | government, city, civic, 311 | assistant, ai, mcp | MIT |
| [pigeongov](https://github.com/CMLKevin/pigeongov) | npm | government, benefits, snap, medicaid, tax | mcp | MIT |

## Next step: measure reliability

Open `collector_labels_20261228_084244.csv`, fill in `human_label` with yes / no / unsure for each row (is this really an AI agent used by or built for the public sector?), then run:

    python -m civic_library.evaluate reports/collector_labels_20261228_084244.csv
