"""Pre-filled text for national reporting bodies. The operator submits it by hand, always."""

from __future__ import annotations

from dataclasses import dataclass

from baitline.intel.taxonomy import label
from baitline.models import ScamReport


@dataclass(frozen=True)
class Body:
    name: str
    country: str
    url: str
    note: str


# Names and addresses checked on 23 December 2026; sources in docs/DECISIONS.md.
BODIES: dict[str, Body] = {
    "us-ftc": Body(
        "FTC ReportFraud", "United States", "https://reportfraud.ftc.gov/", "Any fraud or scam."
    ),
    "us-ic3": Body(
        "FBI Internet Crime Complaint Center (IC3)",
        "United States",
        "https://www.ic3.gov/",
        "Internet-enabled crime.",
    ),
    "uk-report-fraud": Body(
        "Report Fraud",
        "England, Wales and Northern Ireland",
        "https://www.reportfraud.police.uk/",
        "Replaced Action Fraud on 4 December 2025. In Scotland, call Police Scotland on 101.",
    ),
    "au-scamwatch": Body(
        "Scamwatch (National Anti-Scam Centre)",
        "Australia",
        "https://www.scamwatch.gov.au/report-a-scam",
        "For scams in general. Not a police report.",
    ),
    "au-reportcyber": Body(
        "ReportCyber",
        "Australia",
        "https://www.cyber.gov.au/report-and-recover/report",
        "For cybercrime where money or data was lost.",
    ),
}


def render(body_id: str, report: ScamReport) -> str:
    b = BODIES[body_id]
    lines = [
        f"Report for: {b.name} ({b.country})",
        f"Submit by hand at: {b.url}",
        f"Note: {b.note}",
        "",
        "IMPORTANT: say that this contact was handled by an automated decoy, that no money was lost,",
        "and that phone numbers and bank accounts may belong to other victims.",
        "",
        f"Type of scam: {label(report.scam_type)}",
        f"Date and time (UTC): {report.started_at:%Y-%m-%d %H:%M}",
        f"How they made contact: {report.channel.value}",
        f"Organisation they claimed to be: {report.impersonated or 'not stated'}",
        "Money lost: none (automated decoy)",
        "",
        "What they did:",
    ]
    lines += [f"  - {s.replace('_', ' ')}" for s in report.script_steps] or ["  - not established"]
    lines += ["", "Details they gave:"]
    lines += [
        f'  - {i.type.value.replace("_", " ")}: {i.value} (they said: "{i.evidence.quote[:160]}")'
        for i in report.indicators
    ] or ["  - none"]
    return "\n".join(lines) + "\n"
