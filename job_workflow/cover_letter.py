from __future__ import annotations

from typing import Any


def generate_tailored_cover_letter(packet: dict[str, Any]) -> str:
    company = (packet.get("company") or "the team").strip()
    title = (packet.get("title") or "this role").strip()
    location = (packet.get("location") or "").strip()
    url = (packet.get("canonical_url") or packet.get("url") or "").strip()
    loc_phrase = f" in {location}" if location else ""
    title_lower = title.lower()

    if "devops" in title_lower or "infrastructure" in title_lower or "capacity" in title_lower:
        focus_para = (
            "My engineering work centers on building resilient, observable, and deterministic systems—including "
            "durable workflow automation with SQLite WAL persistence, idempotent step ledgers, and lease-based "
            "crash recovery, alongside automated CI/CD, verification pipelines, and Google Sheets/Workspace "
            "synchronization in Python and PowerShell."
        )
        closing_para = (
            f"I bring practical experience hardening runtime environments, preventing silent failures, and "
            f"automating operational workflows, and I welcome the opportunity to contribute to {company}'s "
            f"systems reliability and engineering operations."
        )
    elif "product manager" in title_lower or "gtm" in title_lower or "agent" in title_lower:
        focus_para = (
            "I build AI-assisted workflow systems, deterministic guardrails, and structured evaluation harnesses in "
            "Python with Google Workspace integrations, focusing on turning reliable agent capabilities into "
            "measurable operational workflows with clear human-in-the-loop boundaries and governance."
        )
        closing_para = (
            f"Combining hands-on AI systems engineering with GRC and IT auditing principles allows me to translate "
            f"user and go-to-market needs into safe, high-trust workflows, and I would love to discuss how I can "
            f"support {company}'s product goals."
        )
    elif "manager" in title_lower or "trust" in title_lower or "security" in title_lower or "director" in title_lower:
        focus_para = (
            "My background bridges technical workflow and data automation with deterministic prompt-injection "
            "guardrails, automated test and evaluation suites, financial/accounting rigor, and IT auditing, GRC, "
            "and ISO/IEC 42001 AI governance practices."
        )
        closing_para = (
            f"I focus on auditability, schema and security enforcement, and dependable execution across teams, "
            f"and I welcome the chance to connect regarding the {title} opportunity at {company}."
        )
    else:
        focus_para = (
            "I specialize in building durable data and workflow pipelines in Python and SQL, structuring "
            "evaluation benchmarks, enforcing validation guardrails, and automating state synchronization and "
            "reporting across systems."
        )
        closing_para = (
            f"I enjoy diagnosing bottlenecks, maintaining strict auditability, and delivering reliable tooling "
            f"for high-accountability environments, and I would value the opportunity to contribute to {company}."
        )

    lines = [
        f"Dear Hiring Team at {company},",
        "",
        f"I am writing to express my strong interest in the {title} role{loc_phrase}. {focus_para}",
        "",
        closing_para,
        "",
        "Sincerely,",
        "Getamesay Assefa Zegeye",
    ]
    if url:
        lines.extend(["", f"Posting Reference: {url}"])
    return "\n".join(lines)
