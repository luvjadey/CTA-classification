The current formula in classify_text() divides keyword hits by a fraction of total keywords. Even 3 matches out of 29 keywords = 0.41 max. It physically can't reach 0.90 with this math.

The fix: Replace the keyword scorer entirely with Ollama LLM calls using Pydantic structured outputs — exactly the pattern from the PM's reference code. Temperature=0 + a well-crafted prompt with full CTA descriptions gets the model to return 0.90+ when a company clearly fits.

Problem	Fix
15% confidence	Replaced keyword formula with Ollama LLM + explicit 0.90+ instruction in prompt
7th "Other" CTA column	Removed — only 6 official CTAs, validated against VALID_CTA_LABELS set
Wrong output column names	Renamed to WebsiteDescription, Predicted_CTA(s), Confidence
Duplicate return None bug	Removed the extra line
No batch processing	Added --batch-size (default 5) with batch logging
No needs_review flag	Added — True when confidence < 0.90 or no CTAs assigned