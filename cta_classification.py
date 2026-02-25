import argparse
import logging
import re
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import pandas as pd
import requests
import requests_cache
from bs4 import BeautifulSoup 

#rule-based classifier, keywords/phrases searched
CTA_REFERENCE: Dict[str, List[str]] = {
    "Applied Artificial Intelligence": [
        "artificial intelligence",
        "ai",
        "machine learning",
        "ml",
        "deep learning",
        "neural network",
        "computer vision",
        "edge ai",
        "autonomy",
        "autonomous",
        "human-machine teaming",
        "decision support",
        "predictive analytics",
        "data fusion",
        "sensor fusion",
        "perception",
    ],
    "Biomanufacturing": [
        "biomanufacturing",
        "bio-manufacturing",
        "synthetic biology",
        "engineered biology",
        "living systems",
        "bioprocessing",
        "fermentation",
        "genetically engineered",
        "bio-derived",
        "biological production",
    ],
    "Quantum and Battlefield Information Dominance": [
        "quantum sensing",
        "quantum computing",
        "quantum encryption",
        "post-quantum",
        "pqc",
        "secure communications",
        "encrypted communications",
        "tactical communications",
        "data link",
        "secure datalink",
        "resilient comms",
        "mesh network",
        "mesh networking",
        "manet",
        "tactical radio",
        "c2",
        "command and control",
        "c4isr",
        "isr",
        "situational awareness",
        "sigint",
        "signals intelligence",
        "electronic warfare",
        "ew",
        "electromagnetic spectrum",
        "spectrum operations",
        "pnt",
        "navigation and timing",
        "cross-domain",
        "cross domain",
        "zero trust",
        "cyber defense",
        "cybersecurity",
    ],
    "Contested Logistics Technologies": [
        "contested logistics",
        "sustainment",
        "resupply",
        "supply chain",
        "supply-chain",
        "denied environments",
        "austere environments",
        "expeditionary",
        "field deployable",
        "rapid deployment",
        "off-grid",
        "mobile power",
        "energy resilience",
        "distributed manufacturing",
        "point-of-need",
        "point of need",
        "additive manufacturing",
        "3d printing",
        "spare parts",
    ],
    "Scaled Directed Energy": [
        "directed energy",
        "high-energy laser",
        "high energy laser",
        "hel",
        "high-power microwave",
        "high power microwave",
        "hpm",
        "laser weapon",
        "microwave weapon",
        "counter-drone laser",
        "counter uas laser",
        "beam control",
        "beam director",
        "speed-of-light",
    ],
    "Scaled Hypersonics": [
        "hypersonic",
        "mach 5",
        "mach 6",
        "mach 7",
        "mach 8",
        "scramjet",
        "boost-glide",
        "boost glide",
        "glide vehicle",
        "hypersonic missile",
        "thermal protection",
        "reentry vehicle",
        "high-speed propulsion",
        "high speed propulsion",
        "hypersonic flight",
    ],
}

#if url is not a string, return None
def normalize_url(url: str) -> Optional[str]:
    if not isinstance(url, str):
        return None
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

#keyword-based classification, list of matches, numeric confidence score
def classify_text(text: str, min_hits: int = 1) -> Tuple[List[str], Dict[str, float], Dict[str, List[str]]]:
    lowered = text.lower()
    labels: List[str] = []
    confidence_by_label: Dict[str, float] = {}
    evidence_by_label: Dict[str, List[str]] = {}

    for label, keywords in CTA_REFERENCE.items():
        hits = [kw for kw in keywords if kw in lowered]
        if len(hits) >= min_hits:
            labels.append(label)
            confidence = min(1.0, round(len(hits) / max(3, len(keywords) / 4), 2))
            confidence_by_label[label] = confidence
            evidence_by_label[label] = hits[:8]

    return labels, confidence_by_label, evidence_by_label


def classify_dataframe(
    df: pd.DataFrame,
    website_column: str,
    sleep_seconds: float,
    min_hits: int,
) -> pd.DataFrame:
    if website_column not in df.columns:
        raise ValueError(f"Column '{website_column}' was not found in CSV.")

    requests_cache.install_cache("cta_http_cache", backend="sqlite", expire_after=60 * 60 * 24)
    session = requests.Session()

    scraped_texts: List[str] = []
    scrape_statuses: List[str] = []
    cta_labels_out: List[str] = []
    cta_confidence_out: List[str] = []
    #check confidence formula
    cta_evidence_out: List[str] = []

    for idx, raw_url in enumerate(df[website_column].fillna(""), start=1):
        text, status = fetch_website_text(session, str(raw_url))
        scraped_texts.append(text)
        scrape_statuses.append(status)

        labels, confidence_map, evidence_map = classify_text(text, min_hits=min_hits)
        cta_labels_out.append("; ".join(labels))
        cta_confidence_out.append(", ".join([f"{k}:{v:.2f}" for k, v in confidence_map.items()]))
        cta_evidence_out.append(
            " | ".join([f"{k}: {', '.join(v)}" for k, v in evidence_map.items()])
        )

        logging.info("Processed row %s/%s url=%s status=%s labels=%s", idx, len(df), raw_url, status, labels)
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    result = df.copy()
    result["scrape_status"] = scrape_statuses
    result["scraped_text"] = scraped_texts
    result["cta_labels"] = cta_labels_out
    result["cta_confidence"] = cta_confidence_out
    result["cta_evidence"] = cta_evidence_out

    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Enrich Salesforce leads with scraped website text and classify each company "
            "into DoD Critical Technology Areas (CTA)."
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
        "--sleep-seconds",
        type=float,
        default=0.0,
        help="Delay between requests to be polite to websites.",
    )
    parser.add_argument(
        "--min-hits",
        type=int,
        default=1,
        help="Minimum keyword hits required to assign a CTA label.",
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
    df = pd.read_csv(args.input)
    logging.info("Loaded %s rows", len(df))

    enriched = classify_dataframe(
        df=df,
        website_column=args.website_column,
        sleep_seconds=args.sleep_seconds,
        min_hits=args.min_hits,
    )

    enriched.to_csv(args.output, index=False)
    logging.info("Wrote enriched output CSV: %s", args.output)


if __name__ == "__main__":
    main()
