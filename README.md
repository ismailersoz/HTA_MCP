# HTA_MCP

A Model Context Protocol (MCP) server for health technology assessment (HTA) under NICE methods.

It gives an AI assistant tested tools that use 18 official or open data sources: literature, trials, regulators, NHS prices and costs, mortality and currency. It also calculates severity and checks digitised survival curves. A person approves each key step. Every tool call is logged.

**Version 0.3 (29 December 2026).** Early version. Outputs need review by a qualified person before use. This is an independent project with no connection to NICE.

## How it works

```mermaid
flowchart LR
    A[AI assistant] -->|calls tools| B[HTA_MCP]
    B --> C[18 data sources]
    B -->|writes items| D[(Project folder)]
    E[Author in Jupyter] -->|"approve()"| D
    D -->|approval checked| B
    B --> F[Audit report]
```

1. The assistant tests search terms and proposes a strategy.
2. The server stores the strategy with a SHA-256 hash and waits.
3. The author reads it in a notebook and records a decision, a name and a reason.
4. The server runs the approved strategy exactly as approved. It refuses a strategy that is not approved or has changed.
5. `export_audit` writes one report with all searches, decisions, checks, sources and tool calls.

The assistant has no approval tool. `approve()` exists only as a notebook function.

## Data sources

| Area | Source | Tool |
|---|---|---|
| Literature | PubMed | `count_hits`, `propose_search`, `run_search` |
| Literature, preprints | Europe PMC | `count_hits`, `propose_search`, `run_search` |
| Citation searching | OpenAlex | `find_citations` |
| References, retractions | Crossref, with Retraction Watch data | `check_reference` |
| Trials | ClinicalTrials.gov | `search_trials`, `get_trial` |
| Trials in the EU | EU Clinical Trials Information System (CTIS) | `search_trials` |
| EU approvals and indications | European Medicines Agency | `get_regulatory_status` |
| US approvals | Drugs@FDA, through openFDA | `get_regulatory_status` |
| US labels | DailyMed | `get_regulatory_status` |
| NHS hospital prices, generics | eMIT | `get_emit_price` |
| NHS hospital use, indicative cost | NHSBSA Secondary Care Medicines Data | `get_hospital_use_price` |
| NHS prices by HRG and attendance | NHS Payment Scheme 2026/27, Annex A | `get_nhs_tariff` |
| Community reimbursement prices | NHS Drug Tariff, Part VIIIA | `get_drug_tariff_price` |
| Community prescribing volume and cost | NHSBSA Prescription Cost Analysis | `get_prescribing_cost` |
| Staff, community and social care costs; NHS inflation | PSSRU Unit Costs 2025 | `get_unit_cost`, `inflate_cost` |
| Purchasing power parities | World Bank | `convert_cost_ppp` |
| General population mortality | ONS life tables, England | `get_life_table`, `severity_shortfall` |
| Deaths by cause, England | ONS, through Nomis | `get_deaths` |

All sources are free and need no login. EQ-5D-3L population norms are built into the code.

**Not covered:** Embase, Cochrane Library, NICE pages, BNF, MHRA approvals, INAHTA database, EQ-5D-5L norms. `list_sources` shows both lists.

### National Cost Collection

NHS England's publication page does not answer scripts, so the server cannot download this file. Download the National Schedule of NHS Costs in a browser from the [2024/25 publication page](https://www.england.nhs.uk/publication/2024-25-national-cost-collection-data-publication/), or a later year, and save it in the `costs` folder of the project. `search_cost_file` then finds a code or description and returns the sheet, row, cells and header. It reads xlsx, xlsm, csv, pdf and zip files, so any other cost file works the same way.

### Which cost to use

| Need | Source |
|---|---|
| Average cost of an NHS hospital service | National Cost Collection |
| Payment to the provider | NHS Payment Scheme |
| Staff time, community and social care | PSSRU Unit Costs |
| Generic medicine used in hospital | eMIT |
| Medicine dispensed in the community | Drug Tariff, or Prescription Cost Analysis for the average cost |
| Cost from an earlier year | `inflate_cost` |

## Tools

| Tool | What it does |
|---|---|
| `count_hits` | Tests search terms in PubMed or Europe PMC. Returns counts and unrecognised terms |
| `propose_search` | Stores the final strategy and waits for the author |
| `run_search` | Runs an approved strategy, saves all records as CSV and marks duplicates |
| `get_trial` | Gets a ClinicalTrials.gov record and saves it in full |
| `search_trials` | Searches ClinicalTrials.gov or EU CTIS |
| `find_citations` | Lists papers that cite a paper, or its references |
| `check_reference` | Checks a DOI and shows corrections and retractions |
| `get_regulatory_status` | Shows EU status and indication, US applications and US labels |
| `get_hospital_use_price` | Shows quantity used in NHS hospitals and the indicative cost per unit |
| `get_deaths` | Shows deaths in England by ICD-10 code, sex and age |
| `get_nhs_tariff` | Gives NHS Payment Scheme prices by code or words, with sheet, row and header |
| `get_drug_tariff_price` | Gives the current Drug Tariff price per pack |
| `get_prescribing_cost` | Shows items, quantity and cost per unit dispensed in the community in the latest month |
| `get_unit_cost` | Finds the pages of the PSSRU manual that hold the words. A person reads the value |
| `search_cost_file` | Searches a cost file saved by hand, such as the National Cost Collection |
| `inflate_cost` | Uprates a cost with the NHS Cost Inflation Index, 2014/15 to 2024/25 |
| `convert_cost_ppp` | Converts a cost to UK pounds with purchasing power parities |
| `list_sources` | Lists sources, and important sources that are not covered |
| `get_life_table` | Gives the probability of death by age and sex in England (ONS), with sheet and row |
| `get_emit_price` | Gives NHS hospital prices for generic medicines (eMIT), with row and file hash |
| `severity_shortfall` | Calculates absolute and proportional QALY shortfall, the QALY weight and the distance to each cut-off |
| `validate_digitisation` | Compares rebuilt survival data with the statistics published in the paper |
| `request_approval` | Creates an item for the author to approve, such as inputs or a model specification |
| `list_approvals` | Shows all items and decisions |
| `export_audit` | Writes `audit_report.md` |

Decision points: H1 protocol, H2 search, H3 included studies, H4 inputs and model specification, H5 results, H6 release.

In version 0.3 only `run_search` is blocked until approval. The other decision points are recorded in the audit report.

## Install

Python 3.12 or later.

```
pip install -r requirements.txt
```

### Claude Desktop

Open the configuration file:

- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`

Add the server and use full paths. If the file already has an `mcpServers` section, add only the `hta_mcp` entry to it.

```json
{
  "mcpServers": {
    "hta_mcp": {
      "command": "C:\\path\\to\\python.exe",
      "args": ["C:\\HTA\\HTA_MCP\\hta_mcp_v0.3.py"],
      "env": {
        "HTA_MCP_DIR": "C:\\HTA\\my_project",
        "NCBI_EMAIL": "you@example.org"
      }
    }
  }
}
```

To find the path of Python, run `import sys; print(sys.executable)` in the environment where the packages are installed. Quit Claude Desktop fully and open it again.

### Settings

| Variable | Purpose |
|---|---|
| `HTA_MCP_DIR` | Project folder. Use one folder per assessment, and the same path in the client and in Jupyter |
| `NCBI_EMAIL` | Optional. Contact address sent to PubMed with each request |
| `NCBI_API_KEY` | Optional. PubMed key. Keep it out of files that you share |
| `HTA_TARIFF_URL`, `HTA_PSSRU_URL` | Optional. Address of a newer edition of the NHS Payment Scheme workbook or the PSSRU manual |
| `OPENALEX_API_KEY` | Optional. OpenAlex key, for heavier use. Keep it out of files that you share |

## Example

Ask the assistant:

> Test search terms for tislelizumab in nasopharyngeal cancer in PubMed and Europe PMC, then propose a final search.

The assistant returns an item number, for example `S001`. Then approve it in Jupyter:

```python
import os
os.environ["HTA_MCP_DIR"] = r"C:\HTA\my_project"
%run C:\HTA\HTA_MCP\hta_mcp_v0.3.py
approve("S001")
```

The strategy is shown, and the notebook asks for a name, a decision and a reason. Then ask the assistant to run `S001`.

## Project folder

| File or folder | Content |
|---|---|
| `items/` | Strategies and other items sent for approval |
| `approvals.jsonl` | Decisions |
| `searches/` | Search and citation results |
| `sources/` | Downloaded files and records |
| `costs/` | Cost files that you save by hand |
| `results/` | Digitisation checks |
| `audit.jsonl` | Log of tool calls |
| `audit_report.md` | Report for the assessment |

Each line in the two logs holds the hash of the line before it, so an ordinary edit is detected.

## Validation of digitised curves

Accuracy is judged against the aggregate statistics published in the paper. A second person who digitises the same figure tests agreement between readers, and both can share the same error.

| Published statistic | What it tests |
|---|---|
| Any value given to the reconstruction algorithm (often numbers at risk, sample size, events) | Consistency only |
| Median and survival at fixed times | Reading of the curve |
| Hazard ratio, its confidence interval, and events when held back | Rebuilt patient data |

Tolerances: hazard ratio and each limit within 0.05 on the log scale; median within 0.25 months or twice the axis resolution, whichever is larger; survival at fixed times within 0.01; sample size and events exact. These are the author's own limits. If no published statistic was held back, the result is "not validated".

The input is a CSV file in the project folder with the columns `endpoint`, `arm`, `time_months` and `event`.

## Severity

- Life tables: ONS, England, 2017–2019.
- Population norms: EQ-5D-3L (NICE Decision Support Unit 2022, Health Survey for England 2014).
- Discount rate: 3.5%.
- Weights: 1.2 from an absolute shortfall of 12 or a proportional shortfall of 0.85; 1.7 from 18 or 0.95.
- Topics invited after 27 August 2026 are refused, because they use EQ-5D-5L norms.

## Tests

Run in Jupyter, in the repository folder, with an internet connection:

```python
%run test_hta_mcp_v0.3.1.py
```

There are 44 tests. They use a real MCP client, live sources and simulated survival data. They cover refusals as well as results: a search that is not approved, a strategy changed after approval, an edited approval file and a file outside the project folder.

All 44 passed on 29 December 2026 on Linux, from Python and from Jupyter, with Python 3.13 and 3.14. If a source limits requests, its test can fail; run the tests again after a few minutes. Windows, macOS and Claude Desktop have not been tested.

## Limits

- It does not digitise curves, fit survival models or build an economic model.
- Embase and the Cochrane Library are not covered. A search for a NICE submission needs them.
- `find_citations` and `search_trials` run without approval. They supplement an approved database search and do not replace it.
- The indicative cost from NHSBSA uses list prices for brands and community reimbursement prices for generics. It leaves out confidential discounts.
- NHS Payment Scheme prices are payments to providers, before the market forces factor. They are not average costs.
- The NHS Payment Scheme and PSSRU addresses are for one edition. Set a new address when a new edition is published. The inflation index is built into the code and needs an update each year. The 2024/25 figure is provisional.
- Prescription Cost Analysis gives net ingredient cost, before discounts and without dispensing fees.
- The National Cost Collection search was tested on a sample file, not on the published file.
- `convert_cost_ppp` does not adjust for inflation.
- Deaths by cause are not incidence or prevalence.
- Large downloads (ONS, eMIT, EMA, cause list) are kept in `sources/` and reused. Delete them to refresh.
- Duplicates are matched by DOI only.
- A person with access to the folder and the code could rewrite a whole log.
- An assistant that also has access to your files or a terminal could write to the project folder without this server.
- Published statistics are typed in. Check them against the paper.

## NICE content

The server does not retrieve NICE pages. NICE requires written permission for the use of its content for AI purposes: <https://www.nice.org.uk/reusing-our-content>.

## Files

| File | Purpose |
|---|---|
| `hta_mcp_v0.3.py` | The server |
| `test_hta_mcp_v0.3.1.py` | Tests |
| `requirements.txt` | Python packages |

SHA-256 of `hta_mcp_v0.3.py`: `8d3a309fb96862bef649b08a673ccfaa3d1282aec25c78dd82706a62bb96c024`

## Licence

No licence has been chosen yet. All rights are reserved.

## Changes

- **Tests 0.3.1** (29 December 2026): the tests start in Jupyter on Windows. The server is unchanged.
- **0.3** (29 December 2026): costing. Four more data sources, search of cost files saved by hand, and six more tools.
- **0.2** (29 December 2026): nine more data sources and eight more tools.
- **0.1** (26 December 2026): first version with five data sources and 11 tools.
