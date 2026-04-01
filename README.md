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

## what you need before running

- **Python 3.10 or newer**
- **Ollama** installed and running locally — download it at https://ollama.com
- the `llama3.2` model pulled (or whatever model you want to use)

pull the model once you have ollama installed:
```bash
ollama pull llama3.2
```

make sure ollama is running (it usually starts automatically, but if not):
```bash
ollama serve
```

---

## setup

1. clone the repo and go into the folder:
```bash
git clone <repo-url>
cd CTA-classification
```

2. install the python dependencies:
```bash
pip install -r requirements.txt
```

---

## how to run it

basic usage — this is the main command you'll run:
```bash
python cta_classification.py --input jade_leads.csv --output classified_output.csv
```

that's it. it will scrape each company's website, send the combined text to ollama, and write the results to `classified_output.csv`.

**if you want to test it on a small batch first** (recommended before running all 1700+ rows):
```bash
python cta_classification.py --input jade_leads.csv --output test_output.csv --batch-size 2
```
let it run through a few batches, then hit `Ctrl+C` and open `test_output.csv` to check the output looks right.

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
| `--sleep-seconds` | `0.0` | pause between web requests (be polite to sites) |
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

example row for Applied Energetics (laser company):
```
Predicted_CTA(s): Scaled Directed Energy
Confidence: Scaled Directed Energy:0.95
needs_review: False
```

---

## inputs

the script reads from `jade_leads.csv` which needs these columns:
- `Website` — company website URL
- `LeadDescription` — Salesforce description of the company

---

## how the confidence score works

the script uses ollama (local LLM) with structured JSON output and `temperature=0`. the prompt tells the model to assign **0.90 or higher** when a company clearly operates in a CTA. this is very different from the old keyword-matching approach which was capped around 15% because it divided keyword hits by too large a denominator.

if a company doesn't clearly fit any CTA (e.g. a shrimp farming company in a defense leads list), the model returns an empty classifications list and the row gets flagged for review.
