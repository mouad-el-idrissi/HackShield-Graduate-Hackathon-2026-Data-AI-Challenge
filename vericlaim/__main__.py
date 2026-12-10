"""Command line entry point.

    python -m vericlaim synthetic            # run the 4 official synthetic cases
    python -m vericlaim run path/claim.json  # run one claim file
    python -m vericlaim run path/claims.json --id CLM-SYN-003
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config
from .pipeline import process_claim


def _print(result: dict, verbose: bool) -> None:
    """Print a readable summary of one result (and the trace and letter if verbose)."""
    d = result["decision"]
    print(f"\n=== {d['claim_id']} ===")
    print(f"decision : {d['decision']}  |  route: {d['route']}  |  confidence: {d['confidence']}")
    print(f"fraud    : score {d['fraud_score']} ({d['fraud_risk']})")
    for s in d["fraud_signals"]:
        print(f"           - {s}")
    if d.get("ml_fraud_probability") is not None:
        factors = ", ".join(f"{f['factor']} ({f['effect']})" for f in d["ml_top_factors"])
        print(f"ml model : fraud probability {d['ml_fraud_probability']} (advisory) - {factors}")
    if d["eligible_amount_eur"] is not None:
        print(f"amount   : {d['eligible_amount_eur']:.0f} EUR")
    print(f"citations: {', '.join(d['citations']) or '-'}")
    print(f"why      : {d['explanation']}")
    if d["error_states"]:
        print(f"states   : {', '.join(d['error_states'])}")
    print(f"time     : {result['timings_ms']['total']} ms")
    if verbose:
        print("trace:")
        for t in result["trace"]:
            print(f"  {t}")
        print("letter:\n" + result["letter"]["text"])


def _load(path: Path) -> list[dict]:
    """Read a claim file containing one claim or a list of claims."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else [data]


def main(argv: list[str] | None = None) -> int:
    """Command line entry point: 'synthetic' runs the official claims, 'run' runs a claim file."""
    ap = argparse.ArgumentParser(prog="vericlaim", description="VeriClaim claim triage prototype")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("synthetic", help="run the official synthetic cases")
    s1.add_argument("--out", default=str(config.RESULTS_DIR / "synthetic"), help="output folder")
    s1.add_argument("-v", "--verbose", action="store_true")
    s2 = sub.add_parser("run", help="run a claim file (JSON object or list)")
    s2.add_argument("path")
    s2.add_argument("--id", help="claim id to select inside a list")
    s2.add_argument("--out", help="write the full result JSON here")
    s2.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "synthetic":
        path = config.SYNTHETIC_DIR / "claims.json"
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for raw in _load(path):
            res = process_claim(raw, path.parent)
            _print(res, args.verbose)
            (out / f"{res['decision']['claim_id']}.json").write_text(
                json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nFull results written to {out}")
        return 0

    path = Path(args.path)
    claims = _load(path)
    if args.id:
        claims = [c for c in claims if c.get("claim_id") == args.id]
        if not claims:
            print(f"Claim {args.id} not found", file=sys.stderr)
            return 1
    results = [process_claim(raw, path.parent) for raw in claims]
    for res in results:
        _print(res, args.verbose)
    if args.out:
        Path(args.out).write_text(json.dumps(results if len(results) > 1 else results[0],
                                             indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
