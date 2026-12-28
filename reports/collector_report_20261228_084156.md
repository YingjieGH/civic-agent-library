# Collector report (20261228_084156)

- Sources: npm, github
- Queries: 'government chatbot', 'city 311 ai', 'public sector ai agent', 'permit assistant llm', 'benefits eligibility chatbot', 'civic tech llm', 'public records ai', 'municipal ai assistant'
- Mode: saved to database as discovered

## Numbers

| Measure | Count | Share |
|---|---|---|
| Results returned by sources | 200 | |
| Duplicates within this run | 78 | 39% |
| Unique candidates | 122 | |
| Already in the library | 0 | |
| Passed the keyword filter | 1 | 1% |
| Rejected by the filter | 121 | 99% |
| Added to review queue | 1 | |
| License known (unique candidates) | 116 | 95% |
| Has a description | 121 | 99% |
| Links checked | 0 | run with --check-links |

Missing for every candidate: risks, human oversight and evidence. Only a human reviewer can fill those in.

## Problems during the run

- github / 'government chatbot': GitHub search returned HTTP 403. No linked GitHub account. Connect your GitHub account at https://claude.ai/customize/connectors?auth_start=github&auth_start_force=1&auth_start_org=3d5fe256-929

## Candidates that passed the filter

| Name | Source | Public-sector signals | AI signals | License |
|---|---|---|---|---|
| [@betanyc/nyc-311-mcp](https://github.com/BetaNYC/nyc-311-mcp) | npm | government, city, civic, 311 | assistant, ai | MIT |

## Next step: measure reliability

Open `collector_labels_20261228_084156.csv`, fill in `human_label` with yes / no / unsure for each row (is this really an AI agent used by or built for the public sector?), then run:

    python -m civic_library.evaluate reports/collector_labels_20261228_084156.csv
