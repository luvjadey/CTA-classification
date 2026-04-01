import argparse
import logging
import os
import re
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import pandas as pd
import requests
import requests_cache
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field, ValidationError

# the six official dod critical technology areas from cto.mil — no "other" category
# descriptions are used verbatim in the ollama prompt so the model knows exactly what each cta means
CTA_DESCRIPTIONS: Dict[str, str] = {
    "Applied Artificial Intelligence": (
        "Transforming the Department into an AI-First organization to revolutionize decision-making "
        "and operational efficiency. Covers machine learning, deep learning, computer vision, autonomous "
        "systems, human-machine teaming, predictive analytics, data fusion, sensor fusion, edge AI, "
        "and AI-driven decision support tools for warfighters."
    ),
    "Biomanufacturing": (
        "Harnessing living systems to produce critical capabilities and substances at scale, eliminating "
        "supply chain vulnerabilities and enhancing resilience. Includes synthetic biology, engineered "
        "organisms, bioprocessing, fermentation, bio-derived materials, biological production at scale, "
        "and biotechnology for sustainment and operational applications."
    ),
    "Contested Logistics Technologies": (
        "Overcoming the challenges of disrupted or denied logistics to ensure seamless resupply and "
        "operational continuity in contested environments. Covers advanced energy storage, additive "
        "manufacturing and 3D printing for spare parts, mobile power, autonomous resupply, field-deployable "
        "systems, supply chain resilience, and technologies that reduce logistics burden on warfighters."
    ),
    "Quantum and Battlefield Information Dominance": (
        "Delivering advanced capabilities to maintain communications, precision navigation and timing (PNT), "
        "and electromagnetic spectrum maneuverability, even in degraded or denied environments. Covers quantum "
        "computing, quantum sensing, quantum encryption, post-quantum cryptography, secure and tactical "
        "communications, command and control (C2/C4ISR), electronic warfare, signals intelligence (SIGINT), "
        "cybersecurity, zero trust, ISR, situational awareness, and mesh/tactical networking."
    ),
    "Scaled Hypersonics": (
        "Fielding Mach 5+ hypersonic weapons en masse to strike targets with unmatched speed, precision, "
        "and survivability. Covers hypersonic missile development, scramjet propulsion, boost-glide vehicles, "
        "thermal protection systems, reentry vehicles, high-speed propulsion, and hypersonic flight test "
        "and manufacturing at scale."
    ),
    "Scaled Directed Energy": (
        "Breaking through affordability and production barriers to deliver cost-effective, high-energy "
        "solutions capable of neutralizing threats with precision. Covers high-energy lasers (HEL), "
        "high-power microwave (HPM) systems, beam control and directors, counter-drone laser systems, "
        "counter-UAS directed energy, and speed-of-light engagement capabilities."
    ),
}

# valid cta label set used for validation — keeps the model from hallucinating new categories
VALID_CTA_LABELS = set(CTA_DESCRIPTIONS.keys())


# pydantic models for structured ollama output — following the pattern from the ollama structured output docs
class CTAMatch(BaseModel):
    label: str = Field(description="Exact CTA name from the provided list")
    confidence: float = Field(ge=0, le=1, description="Confidence score between 0 and 1")
    evidence: Optional[str] = Field(None, description="Short phrase from the text supporting this match")


class CTAResult(BaseModel):
    classifications: List[CTAMatch]

#if url is not a string, return None
def normalize_url(url: str) -> Optional[str]:
    if not isinstance(url, str):
        return None

    #trim spaces
    candidate = url.strip()
    if not candidate:
        return None

    #adds https:// if not present
    if not re.match(r"^https?://", candidate, flags=re.IGNORECASE):
        candidate = f"https://{candidate}"

    #makes URL consistent
    parsed = urlparse(candidate)
    if not parsed.netloc:
        return None
    return candidate

#strip non-readable parts, messy html into searchable text
def extract_visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(["script", "style", "noscript", "svg", "img"]):
        tag.decompose()

    text = soup.get_text(separator=" ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()

#download site/extract text
def fetch_website_text(session: requests.Session, url: str, timeout: int = 12) -> Tuple[str, str]:
    last_error = ""
    normalized = normalize_url(url)
    if not normalized:
        return "", "invalid_url"

    candidates = [normalized]
    if normalized.startswith("https://"):
        candidates.append("http://" + normalized[len("https://"):])

    headers = {
        "User-Agent": "CTA-Classifier/1.0 (+https://example.com)",
    }

    for candidate in candidates:
        try:
            response = session.get(candidate, timeout=timeout, headers=headers, allow_redirects=True)
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type.lower():
                return "", f"unsupported_content_type:{content_type}"
            return extract_visible_text(response.text), "ok"
        except requests.RequestException as exc:
            last_error = str(exc)

    return "", f"request_failed:{last_error[:200]}"

# temperature=0 is critical here — we need deterministic structured output, not creative generation
# higher temps cause the model to return inconsistent json keys or make up cta names
def classify_with_ollama(
    combined_text: str,
    model: str,
    ollama_url: str,
) -> CTAResult:
    category_lines = "\n".join(
        f"- {label}: {desc}" for label, desc in CTA_DESCRIPTIONS.items()
    )

    # being explicit about 0.90+ confidence is what fixes the low-score problem from the keyword approach
    # small models follow examples much better than abstract rules — concrete yes/no cases are key
    prompt = (
        "You are a DoD defense technology analyst. Classify the company below into DoD Critical Technology Areas (CTAs).\n\n"
        "IMPORTANT — most companies do NOT qualify. Only classify when the company's core product is a defense technology.\n\n"
        "Examples of companies that get EMPTY classifications (return []):\n"
        "- kids finance app → not defense tech → []\n"
        "- aircraft document management software → not defense tech → []\n"
        "- shrimp farming → not defense tech → []\n"
        "- business analytics platform → not defense tech → []\n"
        "- alcohol dispensing software → not defense tech → []\n"
        "- optical design software for commercial use → not defense tech → []\n\n"
        "Examples of correct classifications:\n"
        "- company that builds high-energy laser weapons → Scaled Directed Energy: 0.95\n"
        "- company developing autonomous underwater vehicles for Navy ISR → Applied Artificial Intelligence: 0.92\n"
        "- company making hypersonic missile propulsion systems → Scaled Hypersonics: 0.97\n"
        "- company producing synthetic biology for military sustainment → Biomanufacturing: 0.91\n\n"
        "Rules:\n"
        "- Only classify if the company's PRIMARY product or service is a weapon, military sensor, defense system, or dual-use military technology\n"
        "- Do NOT classify based on indirect or tangential connections to defense\n"
        "- Return multiple CTAs only if the company genuinely operates across multiple defense areas\n"
        "- Use the EXACT label names listed below\n"
        "- When confident, use 0.90 or higher\n\n"
        f"Official CTAs:\n{category_lines}\n\n"
        f"Company Information:\n{combined_text}\n\n"
        'Return a JSON object with key "classifications". '
        'Each item needs: "label" (exact CTA name), "confidence" (0.0-1.0), "evidence" (direct quote from the text).'
    )

    schema = CTAResult.model_json_schema()
    payload = {
        "model": model,
        "prompt": prompt,
        "format": schema,
        "stream": False,
        "options": {"temperature": 0},
    }

    try:
        response = requests.post(
            f"{ollama_url}/api/generate",
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        content = response.json().get("response", "{}")
        result = CTAResult.model_validate_json(content)
        # strip out hallucinated labels and anything the model returned with 0.00 confidence
        valid = [m for m in result.classifications if m.label in VALID_CTA_LABELS and m.confidence > 0.0]
        return CTAResult(classifications=valid)
    except (requests.RequestException, ValidationError, ValueError) as exc:
        logging.warning("ollama classification failed: %s", exc)
        return CTAResult(classifications=[])


# batching avoids hammering ollama with all rows at once — lets each group finish before starting the next
# writes results to disk after every batch so ctrl+c or a crash won't lose progress
def classify_dataframe(
    df: pd.DataFrame,
    output_path: str,
    append_mode: bool,
    website_column: str,
    sleep_seconds: float,
    model: str,
    ollama_url: str,
    batch_size: int,
    confidence_threshold: float,
    total_rows: int,
    lead_description_column: str = "LeadDescription",
) -> None:
    if website_column not in df.columns:
        raise ValueError(f"Column '{website_column}' not found in CSV.")

    requests_cache.install_cache("cta_http_cache", backend="sqlite", expire_after=60 * 60 * 24)
    session = requests.Session()

    total = len(df)
    has_lead_desc = lead_description_column in df.columns
    # first write includes header only if we're not appending to an existing file
    first_write = not append_mode

    for batch_start in range(0, total, batch_size):
        batch_end = min(batch_start + batch_size, total)
        batch = df.iloc[batch_start:batch_end].copy()
        logging.info("Processing batch rows %s-%s of %s total", batch_start + 1, batch_end, total_rows)

        batch_scrape_statuses: List[str] = []
        batch_website_descriptions: List[str] = []
        batch_cta_labels: List[str] = []
        batch_confidence: List[str] = []
        batch_needs_review: List[bool] = []

        for _, row in batch.iterrows():
            raw_url = str(row.get(website_column, ""))
            lead_desc = str(row.get(lead_description_column, "")) if has_lead_desc else ""

            text, status = fetch_website_text(session, raw_url)
            batch_scrape_statuses.append(status)
            batch_website_descriptions.append(text)

            # combine scraped website text with the salesforce lead description as one payload
            website_snippet = text[:1500].strip()
            lead_snippet = lead_desc[:500].strip()
            combined = (
                f"Website content:\n{website_snippet}\n\nSalesforce Description:\n{lead_snippet}"
            ).strip()

            result = classify_with_ollama(combined, model=model, ollama_url=ollama_url)

            labels = [m.label for m in result.classifications]
            confidence_parts = [f"{m.label}:{m.confidence:.2f}" for m in result.classifications]
            max_confidence = max((m.confidence for m in result.classifications), default=0.0)
            needs_review = len(labels) == 0 or max_confidence < confidence_threshold

            batch_cta_labels.append("; ".join(labels))
            batch_confidence.append(", ".join(confidence_parts))
            batch_needs_review.append(needs_review)

            logging.info("url=%s status=%s labels=%s", raw_url, status, labels)
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

        # write this batch to disk immediately so progress isn't lost if interrupted
        batch["scrape_status"] = batch_scrape_statuses
        batch["WebsiteDescription"] = batch_website_descriptions
        batch["Predicted_CTA(s)"] = batch_cta_labels
        batch["Confidence"] = batch_confidence
        batch["needs_review"] = batch_needs_review

        batch.to_csv(output_path, mode="a", header=first_write, index=False)
        first_write = False
        logging.info("Saved batch to %s", output_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Enrich Salesforce leads with scraped website text and classify each company "
            "into DoD Critical Technology Areas (CTAs) using a local Ollama LLM."
        )
    )
    parser.add_argument("--input", required=True, help="Path to input Salesforce leads CSV.")
    parser.add_argument("--output", required=True, help="Path to output enriched CSV.")
    parser.add_argument(
        "--website-column",
        default="Website",
        help="CSV column containing company website URLs (default: Website).",
    )
    parser.add_argument(
        "--model",
        default="llama3.2",
        help="Ollama model to use for classification (default: llama3.2).",
    )
    parser.add_argument(
        "--ollama-url",
        default="http://localhost:11434",
        help="Base URL for the Ollama API (default: http://localhost:11434).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=5,
        help="Number of rows to process per batch (default: 5).",
    )
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=0.90,
        help="Flag rows for review when max confidence is below this value (default: 0.90).",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=0.0,
        help="Delay in seconds between web requests (default: 0.0).",
    )
    parser.add_argument("--log-level", default="INFO", help="Logging level (DEBUG, INFO, etc.).")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    logging.info("Reading input CSV: %s", args.input)
    df = pd.read_csv(args.input, encoding="cp1252")
    total_rows = len(df)
    logging.info("Loaded %s rows", total_rows)

    # resume from where we left off if the output file already exists
    start_row = 0
    append_mode = False
    if os.path.exists(args.output):
        try:
            existing = pd.read_csv(args.output)
            start_row = len(existing)
            append_mode = True
            logging.info("Resuming — found %s already processed rows, starting at row %s", start_row, start_row + 1)
        except Exception:
            logging.warning("Could not read existing output file — starting fresh")

    df = df.iloc[start_row:].reset_index(drop=True)

    if len(df) == 0:
        logging.info("All rows already processed. Output is at: %s", args.output)
        return

    try:
        classify_dataframe(
            df=df,
            output_path=args.output,
            append_mode=append_mode,
            website_column=args.website_column,
            sleep_seconds=args.sleep_seconds,
            model=args.model,
            ollama_url=args.ollama_url,
            batch_size=args.batch_size,
            confidence_threshold=args.confidence_threshold,
            total_rows=total_rows,
        )
        logging.info("Done. Results saved to: %s", args.output)
    except KeyboardInterrupt:
        logging.info("Stopped by user — partial results saved to: %s", args.output)


if __name__ == "__main__":
    main()
