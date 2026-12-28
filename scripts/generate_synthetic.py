"""Generate a deterministic synthetic FCRA-like credit profile dataset.

All records are 100% synthetic (zero real PII):
- SSNs use the IRS-unassigned 900-xx-xxxx range.
- Names, emails, and dates of birth are randomly synthesized.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

FIRST_NAMES = [
    "Aarav", "Maya", "Liam", "Sofia", "Noah", "Priya", "Ethan", "Elena",
    "Lucas", "Nadia", "Mateo", "Hannah", "Caleb", "Anika", "Owen", "Chloe",
    "Rohan", "Grace", "Julian", "Zoe", "David", "Tessa", "Marcus", "Leila",
]
LAST_NAMES = [
    "Patel", "Rivera", "Kim", "Bennett", "Shah", "Brooks", "Garcia", "Chen",
    "Foster", "Singh", "Hughes", "Morales", "Reed", "Nair", "Price", "Lopez",
    "Cooper", "Mehta", "Turner", "Ward", "Diaz", "Hayes", "Raman", "Park",
]
TENANTS = ["north", "south", "east", "west"]
STATES_BY_TENANT = {
    "north": ["IL", "MN", "WI", "MI", "OH"],
    "south": ["TX", "FL", "GA", "NC", "TN"],
    "east": ["NY", "MA", "PA", "VA", "NJ"],
    "west": ["CA", "WA", "OR", "CO", "AZ"],
}
STATUSES = ["active", "active", "active", "active", "review", "delinquent", "closed"]
DOMAINS = ["example.com", "demo.example.org", "synthetic.test"]


def generate_records(count: int = 2000, seed: int = 42) -> list[dict[str, object]]:
    rng = random.Random(seed)
    base_dob = date(1955, 1, 1)
    base_updated = date(2026, 7, 1)
    records: list[dict[str, object]] = []

    for i in range(1, count + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        tenant = rng.choice(TENANTS)
        state = rng.choice(STATES_BY_TENANT[tenant])
        status = rng.choice(STATUSES)

        if status == "delinquent":
            score = rng.randint(500, 650)
            delinquencies = rng.randint(1, 5)
            util = round(rng.uniform(55.0, 98.0), 1)
        elif status == "review":
            score = rng.randint(610, 720)
            delinquencies = rng.randint(0, 2)
            util = round(rng.uniform(35.0, 82.0), 1)
        else:
            score = max(560, min(850, int(rng.gauss(728, 58))))
            delinquencies = 0 if rng.random() < 0.85 else 1
            util = round(max(2.0, min(95.0, rng.gauss(28.0, 16.0))), 1)

        income = int(round(max(28000, min(320000, rng.gauss(96000, 42000))), -2))
        dob = base_dob + timedelta(days=rng.randint(0, 365 * 48))
        updated = base_updated + timedelta(days=rng.randint(0, 170))
        # Always IRS-unassigned 900-xx-xxxx range
        ssn = f"900-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}"
        email = f"{first.lower()}.{last.lower()}.{i}@{rng.choice(DOMAINS)}"

        records.append(
            {
                "record_id": f"CR-{i:06d}",
                "tenant_id": tenant,
                "state": state,
                "full_name": f"{first} {last}",
                "email": email,
                "dob": dob.isoformat(),
                "ssn": ssn,
                "credit_score": score,
                "annual_income": income,
                "utilization_pct": util,
                "delinquency_count": delinquencies,
                "account_status": status,
                "updated_at": updated.isoformat(),
            }
        )

    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic credit profile dataset")
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent.parent
        / "server"
        / "sample_data"
        / "credit_profiles_synthetic.json",
    )
    args = parser.parse_args()
    records = generate_records(count=args.count, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(records, indent=None), encoding="utf-8")
    print(f"Wrote {len(records)} synthetic records to {args.out}")


if __name__ == "__main__":
    main()
