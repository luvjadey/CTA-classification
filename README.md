# CTA Classification

this project takes a list of Salesforce leads (defense companies) and figures out which DoD Critical Technology Areas (CTAs) each one belongs to. it scrapes each company's website, combines that with the Salesforce lead description, and sends it to a local Ollama LLM to do the classification. the results go into a new CSV with the predicted CTAs and confidence scores.

the six CTAs it classifies into come directly from the DoD's Office of the Under Secretary for Research and Engineering:
- Applied Artificial Intelligence
- Biomanufacturing
- Contested Logistics Technologies
- Quantum and Battlefield Information Dominance
- Scaled Hypersonics
- Scaled Directed Energy

---

## step 1 — install Python

you need Python 3.10 or newer. check if you already have it:
```powershell
python --version
```

if that errors or shows Python 2.x, download the latest from **https://www.python.org/downloads/**. during installation, make sure to check **"Add Python to PATH"** before clicking install.

---

## step 2 — install Ollama

Ollama is the local AI engine the script uses to classify companies. download and install it from **https://ollama.com/download** (pick Windows).

after installing, open a new PowerShell window and pull the model:
```powershell
ollama pull llama3.2
```

this downloads the AI model (~2GB), only needed once. then start Ollama if it's not already running as a tray app:
```powershell
ollama serve
```

leave that window open in the background while the script runs.

---

## step 3 — get the code

clone the repo:
```powershell
git clone <repo-url>
cd CTA-classification
```

or if you already have the folder just open PowerShell there.

---

## step 4 — install Python dependencies

```powershell
python -m pip install -r requirements.txt
```

this installs pandas, requests, beautifulsoup4, requests-cache, and pydantic. only need to do this once.

---

## step 5 — run it

```powershell
python cta_classification.py --input jade_leads.csv --output classified_output.csv
```

that's the main command. it will go through all 1,707 companies, scrape each website, and classify them. results are saved to `classified_output.csv` after every batch so nothing is lost if it's interrupted.

**this will take several hours** depending on your machine (overnight is a good time to run it).

---

## test it first on a few rows

before committing to the full run, test on a small batch to make sure everything is working:
```powershell
python cta_classification.py --input jade_leads.csv --output test_output.csv --batch-size 2
```

let it process a couple batches, then hit `Ctrl+C`. open `test_output.csv` and check that the `Predicted_CTA(s)` and `Confidence` columns look right. Applied Energetics (laser company) should come back as `Scaled Directed Energy` with 0.90+.

---

## resuming if interrupted

if you hit `Ctrl+C` or the script crashes, just run the same command again:
```powershell
python cta_classification.py --input jade_leads.csv --output classified_output.csv
```

it will detect the existing output file and automatically pick up from the last saved row:
```
Resuming — found 450 already processed rows, starting at row 451
```

---

## all the options

| flag | default | what it does |
|------|---------|--------------|
| `--input` | *(required)* | path to your input CSV |
| `--output` | *(required)* | where to write the output CSV |
| `--model` | `llama3.2` | ollama model to use |
| `--ollama-url` | `http://localhost:11434` | ollama API url |
| `--batch-size` | `5` | how many rows to process per batch |
| `--confidence-threshold` | `0.90` | rows below this get flagged for review |
| `--sleep-seconds` | `0.0` | pause between web requests |
| `--website-column` | `Website` | which CSV column has the company URLs |
| `--log-level` | `INFO` | set to `DEBUG` if you want verbose output |

---

## what the output looks like

the output CSV has all the original columns from `jade_leads.csv` plus:

| column | description |
|--------|-------------|
| `scrape_status` | whether the website scrape worked (`ok`, `request_failed`, etc.) |
| `WebsiteDescription` | text scraped from the company homepage |
| `Predicted_CTA(s)` | the CTA(s) the model assigned, semicolon-separated |
| `Confidence` | confidence score per CTA, e.g. `Scaled Directed Energy:0.95` |
| `needs_review` | `True` if max confidence was below 0.90 or no CTAs were found |

example row for Applied Energetics:
```
Predicted_CTA(s): Scaled Directed Energy
Confidence: Scaled Directed Energy:0.95
needs_review: False
```

---

## input file format

the script reads `jade_leads.csv` which needs these two columns:
- `Website` — company website URL
- `LeadDescription` — Salesforce description of the company

---

## how the confidence score works

the script uses ollama with structured JSON output and `temperature=0`. the prompt tells the model to assign **0.90 or higher** when a company clearly operates in a CTA. if a company doesn't clearly fit any CTA (like a shrimp farming company in a defense leads list), the model returns nothing and the row gets flagged for review.
