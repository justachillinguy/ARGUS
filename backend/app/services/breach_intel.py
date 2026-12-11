"""Detailed public breach enrichment, data-exposure breakdown, and actionable removal/remediation guidance."""
from __future__ import annotations

from typing import Any


DATA_CLASS_RISK: dict[str, tuple[str, str]] = {
    "passwords": ("critical", "Rotate the password immediately on this service and any other account where it was reused; revoke active sessions."),
    "plaintext": ("critical", "Plaintext or weakly hashed password exposed — change passwords everywhere this credential was used."),
    "infostealer_telemetry": ("critical", "Infostealer malware log: scan the device for malware first, then rotate ALL browser-saved passwords, cookies, and API/SSH keys from a clean machine."),
    "credit cards": ("critical", "Monitor card statements, request card replacement from your issuer, and enable transaction alerts."),
    "social security numbers": ("critical", "Place a credit freeze with major credit bureaus and monitor for identity misuse."),
    "phone numbers": ("high", "Expect SMS phishing (smishing) or SIM-swap attempts; lock your carrier account with a port-out PIN."),
    "email addresses": ("medium", "Expect targeted phishing/credential stuffing; verify MFA is enabled on your primary inbox."),
    "ip addresses": ("low", "Review account login history for unfamiliar IP addresses and revoke unknown sessions."),
    "usernames": ("low", "Check for impersonation or credential-stuffing attempts using the same handle."),
    "names": ("low", "Be cautious of personalized pretexting or social-engineering messages."),
}


def build_breach_remediation(breach_data: dict[str, Any]) -> dict[str, Any]:
    """Generate truthful, provider-grounded breach remediation & removal guidance."""
    name = str(breach_data.get("name") or "this breach")
    domain = str(breach_data.get("domain") or "").strip().lower()
    provider = str(breach_data.get("provider") or "Public breach feed")
    data_classes = [str(x).strip() for x in (breach_data.get("data_classes") or []) if str(x).strip()]
    password_data_implicated = bool(breach_data.get("password_data_implicated")) or str(breach_data.get("password_risk") or "").lower() in {"plaintext", "easytocrack"}

    immediate_actions: list[str] = []
    seen_actions: set[str] = set()

    def add_action(text: str) -> None:
        if text not in seen_actions:
            seen_actions.add(text)
            immediate_actions.append(text)

    if password_data_implicated or any("password" in item.lower() for item in data_classes):
        add_action("Password data was implicated by provider metadata; change the affected password, rotate any reused passwords, enable MFA or passkeys, and revoke active sessions. ARGUS does not access password contents.")

    max_severity = "medium"
    sev_rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
    for dc in data_classes:
        low_dc = dc.lower()
        for key, (sev, guidance) in DATA_CLASS_RISK.items():
            if key in low_dc:
                if sev_rank[sev] > sev_rank[max_severity]:
                    max_severity = sev
                add_action(guidance)

    if not immediate_actions:
        add_action(f"Verify whether you still hold an account on {domain or name}; rotate its password and enable MFA if active.")

    if breach_data.get("scope") == "public_service_breach_history":
        # Data classes describe the historical incident, not this analyst or account.
        immediate_actions = ["If you had an affected account, confirm exposure through the provider or service before taking account-specific action. " + action for action in immediate_actions]
        return {
            "severity": max_severity,
            "immediate_actions": immediate_actions,
            "removal_channels": [],
            "reality_note": "Severity describes the reported incident data classes. This public catalog match does not establish that any particular account was affected.",
        }

    removal_channels: list[dict[str, str]] = []
    if domain:
        removal_channels.append({
            "target": f"Account & Data Deletion ({domain})",
            "url": f"https://{domain}",
            "action": f"Sign in to {domain} to delete unused accounts, or send a GDPR Article 17 / CCPA data-erasure request to the organization's privacy/DPO contact.",
        })
    if "xposedornot" in provider.lower():
        removal_channels.append({
            "target": "XposedOrNot Privacy Shield",
            "url": "https://xposedornot.com/shield",
            "action": "Activate XposedOrNot Shield to suppress public email lookup results and receive private notifications.",
        })
    if "have i been pwned" in provider.lower() or "hibp" in provider.lower():
        removal_channels.append({
            "target": "Have I Been Pwned Opt-Out",
            "url": "https://haveibeenpwned.com/OptOut",
            "action": "Suppress public domain/email visibility on HIBP using their verified email opt-out flow.",
        })
    if "hudson rock" in provider.lower():
        removal_channels.append({
            "target": "Hudson Rock Cavalier",
            "url": "https://www.hudsonrock.com/",
            "action": "Contact Hudson Rock for verified credential-remediation or delisting requests after cleaning the infected endpoint.",
        })

    return {
        "severity": max_severity,
        "immediate_actions": immediate_actions,
        "removal_channels": removal_channels,
        "reality_note": (
            "Removing or suppressing a record from a breach-monitoring index stops public lookup visibility, "
            "but does not erase third-party copies already distributed elsewhere — always rotate exposed credentials and enable MFA."
        ),
    }
