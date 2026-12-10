"""Central configuration: paths, thresholds and fraud-signal weights.

All decision thresholds live here so they can be reviewed and tuned in one place.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
CONTRACT_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
POLICIES_PATH = SYNTHETIC_DIR / "policies.json"
EVIDENCE_SCHEMA_PATH = ROOT / "contracts" / "evidence-store.schema.json"
RESULTS_DIR = ROOT / "results"

# Supported attachment types (extension -> modality)
SUPPORTED_EXTENSIONS = {
    ".svg": "image",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".txt": "pdf",   # the starter kit uses .txt as a readable stand-in for a PDF
    ".pdf": "pdf",
}

# Fraud score thresholds (score in [0, 1])
FRAUD_HIGH_THRESHOLD = 0.50     # >= : fraud review
FRAUD_MEDIUM_THRESHOLD = 0.25   # >= : human review

# Minimum overall confidence for an automatic decision
MIN_AUTO_CONFIDENCE = 0.70

# Amount gap between declared amount and repair estimate (ratio = max/min)
AMOUNT_GAP_MINOR = 1.5
AMOUNT_GAP_MAJOR = 3.0

# A policy that started less than this many days before the incident is a weak signal
NEW_POLICY_DAYS = 30
# A declaration made more than this many days after the incident is a weak signal
LATE_DECLARATION_DAYS = 30
# Above this declared amount (EUR) a weak "high amount" signal is raised
HIGH_AMOUNT_EUR = 8000

# Weights of each fraud signal. The score is the capped sum of triggered weights.
# Clause C-04: any MATERIAL contradiction (date, damage description, estimate) requires
# a fraud review, so each material signal alone reaches the high threshold (0.5).
# Minor inconsistencies and context signals only add up.
FRAUD_WEIGHTS = {
    "estimate_before_incident": 0.50,   # material: date contradiction
    "amount_gap_major": 0.50,           # material: estimate contradiction
    "zone_mismatch": 0.50,              # material: damage description contradiction
    "amount_gap_minor": 0.15,           # minor inconsistency
    "severity_mismatch": 0.15,          # minor inconsistency
    "new_policy": 0.10,                 # context only
    "late_declaration": 0.10,           # context only
    "high_amount": 0.05,                # context only
}
# Signals that are inconsistencies between pieces (the others are context only)
INCONSISTENCY_SIGNALS = {"estimate_before_incident", "amount_gap_major", "zone_mismatch",
                         "amount_gap_minor", "severity_mismatch"}

# Image quality checks for raster photos
MIN_IMAGE_SIDE_PX = 200
MIN_LAPLACIAN_VARIANCE = 40.0   # below: blurry
MIN_BRIGHTNESS = 35             # mean grey level below: too dark
MAX_BRIGHTNESS = 235            # mean grey level above: overexposed

# Illustrative cost model (EUR) for the optional LLM letter step
LLM_COST_PER_1K_TOKENS_EUR = 0.0005
LLM_TOKENS_PER_LETTER = 600
