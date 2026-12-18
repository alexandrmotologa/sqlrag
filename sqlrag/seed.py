"""Realistic B2B SaaS operational data and SLA contract corpus for sqlrag."""

from __future__ import annotations

from typing import Any

DEMO_WORKSPACE_ID = "00000000-0000-0000-0000-000000000001"
DEMO_SESSION_KEY = "demo-default"

SEED_ACCOUNTS: list[dict[str, Any]] = [
    {
        "account_id": "ACC-101",
        "name": "RheinCloud GmbH",
        "country": "DE",
        "segment": "Enterprise",
        "arr_eur": 148000.00,
        "sla_tier": "Enterprise-99.95",
        "status": "Active",
        "created_at": "2024-03-14T09:00:00Z",
    },
    {
        "account_id": "ACC-102",
        "name": "BavariaPay AG",
        "country": "DE",
        "segment": "Enterprise",
        "arr_eur": 210000.00,
        "sla_tier": "Platinum-99.99",
        "status": "Active",
        "created_at": "2023-11-02T09:00:00Z",
    },
    {
        "account_id": "ACC-103",
        "name": "ElbeLogistik SE",
        "country": "DE",
        "segment": "Mid-Market",
        "arr_eur": 64000.00,
        "sla_tier": "Standard-99.9",
        "status": "Active",
        "created_at": "2025-01-20T09:00:00Z",
    },
    {
        "account_id": "ACC-104",
        "name": "NordicGrid AB",
        "country": "SE",
        "segment": "Enterprise",
        "arr_eur": 185000.00,
        "sla_tier": "Enterprise-99.95",
        "status": "Active",
        "created_at": "2024-06-11T09:00:00Z",
    },
    {
        "account_id": "ACC-105",
        "name": "AlpenData GmbH",
        "country": "AT",
        "segment": "Mid-Market",
        "arr_eur": 72000.00,
        "sla_tier": "Standard-99.9",
        "status": "Active",
        "created_at": "2025-04-08T09:00:00Z",
    },
    {
        "account_id": "ACC-106",
        "name": "IsarBioTech GmbH",
        "country": "DE",
        "segment": "Enterprise",
        "arr_eur": 126000.00,
        "sla_tier": "Platinum-99.99",
        "status": "At-Risk",
        "created_at": "2024-09-18T09:00:00Z",
    },
]

SEED_SUBSCRIPTIONS: list[dict[str, Any]] = [
    {
        "subscription_id": "SUB-901",
        "account_id": "ACC-101",
        "plan_code": "ENT-DEDICATED",
        "mrr_eur": 12333.33,
        "uptime_commitment_pct": 99.950,
        "renewal_quarter": "2026-Q1",
        "auto_renew": True,
    },
    {
        "subscription_id": "SUB-902",
        "account_id": "ACC-102",
        "plan_code": "PLATINUM-HA",
        "mrr_eur": 17500.00,
        "uptime_commitment_pct": 99.990,
        "renewal_quarter": "2026-Q1",
        "auto_renew": True,
    },
    {
        "subscription_id": "SUB-903",
        "account_id": "ACC-103",
        "plan_code": "STD-MULTI-AZ",
        "mrr_eur": 5333.33,
        "uptime_commitment_pct": 99.900,
        "renewal_quarter": "2026-Q2",
        "auto_renew": True,
    },
    {
        "subscription_id": "SUB-904",
        "account_id": "ACC-104",
        "plan_code": "ENT-DEDICATED",
        "mrr_eur": 15416.67,
        "uptime_commitment_pct": 99.950,
        "renewal_quarter": "2026-Q2",
        "auto_renew": False,
    },
    {
        "subscription_id": "SUB-905",
        "account_id": "ACC-105",
        "plan_code": "STD-MULTI-AZ",
        "mrr_eur": 6000.00,
        "uptime_commitment_pct": 99.900,
        "renewal_quarter": "2026-Q3",
        "auto_renew": True,
    },
    {
        "subscription_id": "SUB-906",
        "account_id": "ACC-106",
        "plan_code": "PLATINUM-HA",
        "mrr_eur": 10500.00,
        "uptime_commitment_pct": 99.990,
        "renewal_quarter": "2026-Q1",
        "auto_renew": False,
    },
]

SEED_INVOICES: list[dict[str, Any]] = [
    {
        "invoice_id": "INV-2026-Q4-101",
        "account_id": "ACC-101",
        "quarter": "Q4",
        "amount_eur": 37000.00,
        "status": "Paid",
        "issued_at": "2026-10-01",
    },
    {
        "invoice_id": "INV-2026-Q4-102",
        "account_id": "ACC-102",
        "quarter": "Q4",
        "amount_eur": 52500.00,
        "status": "Open",
        "issued_at": "2026-10-01",
    },
    {
        "invoice_id": "INV-2026-Q4-103",
        "account_id": "ACC-103",
        "quarter": "Q4",
        "amount_eur": 16000.00,
        "status": "Paid",
        "issued_at": "2026-10-01",
    },
    {
        "invoice_id": "INV-2026-Q4-104",
        "account_id": "ACC-104",
        "quarter": "Q4",
        "amount_eur": 46250.00,
        "status": "Overdue",
        "issued_at": "2026-10-01",
    },
    {
        "invoice_id": "INV-2026-Q4-105",
        "account_id": "ACC-105",
        "quarter": "Q4",
        "amount_eur": 18000.00,
        "status": "Paid",
        "issued_at": "2026-10-01",
    },
    {
        "invoice_id": "INV-2026-Q4-106",
        "account_id": "ACC-106",
        "quarter": "Q4",
        "amount_eur": 31500.00,
        "status": "Overdue",
        "issued_at": "2026-10-01",
    },
    {
        "invoice_id": "INV-2026-Q3-101",
        "account_id": "ACC-101",
        "quarter": "Q3",
        "amount_eur": 37000.00,
        "status": "Paid",
        "issued_at": "2026-07-01",
    },
    {
        "invoice_id": "INV-2026-Q3-102",
        "account_id": "ACC-102",
        "quarter": "Q3",
        "amount_eur": 52500.00,
        "status": "Paid",
        "issued_at": "2026-07-01",
    },
]

SEED_INCIDENTS: list[dict[str, Any]] = [
    {
        "incident_id": "INC-401",
        "account_id": "ACC-101",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 48,
        "root_cause": "Primary pgBouncer connection pool exhaustion in eu-central-1",
        "resolved": True,
        "occurred_at": "2026-10-12",
    },
    {
        "incident_id": "INC-402",
        "account_id": "ACC-101",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 52,
        "root_cause": "BGP route flap on Frankfurt ingress POP",
        "resolved": True,
        "occurred_at": "2026-11-04",
    },
    {
        "incident_id": "INC-403",
        "account_id": "ACC-101",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 42,
        "root_cause": "WAL archive volume saturation during snapshot compaction",
        "resolved": True,
        "occurred_at": "2026-12-03",
    },
    {
        "incident_id": "INC-404",
        "account_id": "ACC-101",
        "severity": "P2",
        "quarter": "Q4",
        "downtime_minutes": 18,
        "root_cause": "Webhook retry queue latency spike",
        "resolved": True,
        "occurred_at": "2026-12-09",
    },
    {
        "incident_id": "INC-405",
        "account_id": "ACC-102",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 61,
        "root_cause": "HSM signing node failover stall in Munich cluster",
        "resolved": True,
        "occurred_at": "2026-10-08",
    },
    {
        "incident_id": "INC-406",
        "account_id": "ACC-102",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 39,
        "root_cause": "SEPA settlement worker deadlock after schema migration",
        "resolved": True,
        "occurred_at": "2026-10-27",
    },
    {
        "incident_id": "INC-407",
        "account_id": "ACC-102",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 44,
        "root_cause": "Kafka broker leader election storm",
        "resolved": True,
        "occurred_at": "2026-11-19",
    },
    {
        "incident_id": "INC-408",
        "account_id": "ACC-102",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 42,
        "root_cause": "TLS OCSP responder timeout on payment gateway",
        "resolved": True,
        "occurred_at": "2026-12-11",
    },
    {
        "incident_id": "INC-409",
        "account_id": "ACC-103",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 28,
        "root_cause": "Transient DNS resolver timeout on Hamburg edge",
        "resolved": True,
        "occurred_at": "2026-11-14",
    },
    {
        "incident_id": "INC-410",
        "account_id": "ACC-104",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 36,
        "root_cause": "Stockholm read-replica replication lag over threshold",
        "resolved": True,
        "occurred_at": "2026-10-19",
    },
    {
        "incident_id": "INC-411",
        "account_id": "ACC-104",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 41,
        "root_cause": "Cross-AZ storage controller reset",
        "resolved": True,
        "occurred_at": "2026-11-22",
    },
    {
        "incident_id": "INC-412",
        "account_id": "ACC-104",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 38,
        "root_cause": "Ingress controller OOMKill during peak telemetry burst",
        "resolved": True,
        "occurred_at": "2026-12-06",
    },
    {
        "incident_id": "INC-413",
        "account_id": "ACC-105",
        "severity": "P2",
        "quarter": "Q4",
        "downtime_minutes": 15,
        "root_cause": "Scheduled batch export contention",
        "resolved": True,
        "occurred_at": "2026-11-02",
    },
    {
        "incident_id": "INC-414",
        "account_id": "ACC-105",
        "severity": "P2",
        "quarter": "Q4",
        "downtime_minutes": 21,
        "root_cause": "Redis cache eviction burst",
        "resolved": True,
        "occurred_at": "2026-12-01",
    },
    {
        "incident_id": "INC-415",
        "account_id": "ACC-106",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 34,
        "root_cause": "Compute node kernel panic in eu-central-1b",
        "resolved": True,
        "occurred_at": "2026-10-29",
    },
    {
        "incident_id": "INC-416",
        "account_id": "ACC-106",
        "severity": "P1",
        "quarter": "Q4",
        "downtime_minutes": 30,
        "root_cause": "Expired internal mTLS intermediate certificate",
        "resolved": True,
        "occurred_at": "2026-12-04",
    },
]

SEED_CHUNKS: list[dict[str, Any]] = [
    {
        "chunk_id": "CHK-101-A",
        "account_id": "ACC-101",
        "doc_title": "RheinCloud Master SLA v4.2",
        "section_ref": "Section 4.2 - Quarterly P1 Outage Credit",
        "content": (
            "If RheinCloud GmbH experiences more than 2 Priority-1 (P1) outages within any calendar "
            "quarter, Customer is entitled to a 15% quarterly invoice service credit, capped at "
            "EUR 5,550 per quarter."
        ),
    },
    {
        "chunk_id": "CHK-101-B",
        "account_id": "ACC-101",
        "doc_title": "RheinCloud Master SLA v4.2",
        "section_ref": "Section 6.1 - Renewal & Payment Terms",
        "content": (
            "RheinCloud invoices are due Net 30 in EUR. Auto-renewal occurs unless written "
            "non-renewal notice is delivered 60 days prior to the renewal quarter."
        ),
    },
    {
        "chunk_id": "CHK-102-A",
        "account_id": "ACC-102",
        "doc_title": "BavariaPay Enterprise MSA",
        "section_ref": "Section 7.1 - Platinum SLA Remedies",
        "content": (
            "Exceeding 2 Priority-1 (P1) incidents in a calendar quarter triggers a 25% SLA credit "
            "on the affected quarter's billed invoice, plus mandatory root-cause executive review "
            "within 5 business days."
        ),
    },
    {
        "chunk_id": "CHK-102-B",
        "account_id": "ACC-102",
        "doc_title": "BavariaPay Enterprise MSA",
        "section_ref": "Section 9.3 - Billing & Late Payment Grace",
        "content": (
            "Open quarterly invoices carry a 15-day grace period past Net 30 before late-fee "
            "accrual; undisputed SLA credits offset the open balance directly."
        ),
    },
    {
        "chunk_id": "CHK-103-A",
        "account_id": "ACC-103",
        "doc_title": "ElbeLogistik Order Form",
        "section_ref": "Section 3.4 - Standard SLA Credit Threshold",
        "content": (
            "Service credits apply only when Priority-1 incidents exceed 2 per quarter "
            "(10% credit tier); single-incident quarters carry no financial credit."
        ),
    },
    {
        "chunk_id": "CHK-104-A",
        "account_id": "ACC-104",
        "doc_title": "NordicGrid SLA Addendum",
        "section_ref": "Section 5.1 - Nordic Enterprise Credit Schedule",
        "content": (
            "More than 2 P1 outages in a quarter entitles NordicGrid AB to a 12% service credit "
            "applied against the next renewal invoice. Overdue balances pause automated renewal "
            "discounts until settled."
        ),
    },
    {
        "chunk_id": "CHK-105-A",
        "account_id": "ACC-105",
        "doc_title": "AlpenData MSA",
        "section_ref": "Section 6.2 - Severity Classification Credits",
        "content": (
            "Standard-99.9 tier requires 99.9% monthly uptime; P2 incidents do not accrue "
            "automatic SLA service credits."
        ),
    },
    {
        "chunk_id": "CHK-106-A",
        "account_id": "ACC-106",
        "doc_title": "IsarBioTech Platinum Rider",
        "section_ref": "Section 4.1 - Early Breach Warning Tier",
        "content": (
            "Two P1 outages in a quarter trigger a 5% warning credit; more than two P1 outages "
            "escalate to a 20% SLA credit. Overdue invoices over 30 days require Finance sign-off "
            "prior to credit release."
        ),
    },
    {
        "chunk_id": "CHK-GLOBAL-1",
        "account_id": None,
        "doc_title": "Global Enterprise SLA Policy 2026",
        "section_ref": "Section 2.1 - P1 Incident Definition",
        "content": (
            "A Priority-1 (P1) incident is defined as a complete production outage or severe API "
            "degradation exceeding 5% error rate for more than 10 consecutive minutes."
        ),
    },
    {
        "chunk_id": "CHK-GLOBAL-2",
        "account_id": None,
        "doc_title": "Global Enterprise SLA Policy 2026",
        "section_ref": "Section 8.3 - Force Majeure & Approval Gate",
        "content": (
            "Service credits exclude scheduled maintenance and force majeure events. All SLA "
            "credit memos require explicit Finance/Ops approval before ERP dispatch and must be "
            "claimed within 30 calendar days of quarter close."
        ),
    },
]
