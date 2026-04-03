# Sovereign Intelligence Demo — Input Documents
## $50K Wire Transfer Fraud Scenario
### Prepared for: Open Source Day 2026 — Chetan Hirapara, Teradata

---

## 📁 File Map

```
sovereign_demo/
├── README.md                                    ← This file
│
├── transactions/
│   ├── transaction_log_TXN987654321.json        ← PRIMARY: Flagged wire transfer (full structured alert)
│   └── account_transaction_history.csv          ← DATA QUANT: Full 4-month account history (24 transactions)
│
├── kyc/
│   └── kyc_record_NGA_00441.json               ← LEGAL SCHOLAR: KYC/CDD record with red flags
│
├── watchlist/
│   └── ofac_screening_result.json              ← LEGAL SCHOLAR: OFAC + internal watchlist hits
│
├── sec_filings/
│   ├── FSB_8K_AML_Program_Certification_2026.txt   ← RAG: Bank's AML program (FINRA 3310, BSA reqs)
│   └── FinCEN_Advisory_FIN-2025-A007_Shell_Companies.txt  ← RAG: FinCEN typology advisory
│
├── policy/
│   └── AML_Policy_FSB_2026.txt                 ← RAG: Internal AML policy (SAR rules, escalation matrix)
│
└── raw/
    ├── raw_transaction_PRE_PRESIDIO_redaction.json  ← PRESIDIO DEMO: Full PII version (BEFORE)
    └── anonymized_transaction_POST_PRESIDIO.json    ← PRESIDIO DEMO: Anonymized version (AFTER)
```

---

## 🎬 Demo Flow: 6 Steps (Slide 14)

### STEP 1 — Controller Agent: Request Ingested
**Feed in:** `transactions/transaction_log_TXN987654321.json`

The Controller Agent receives the AML alert. Key facts to highlight:
- $50,000 international wire to UAE (FATF Grey List)
- Sender: 137-day-old Delaware shell company
- Risk score: **0.94 / CRITICAL**
- 7 AML rules triggered simultaneously

---

### STEP 2 — Data Quant Agent: Mathematical Verification
**Feed in:** `transactions/account_transaction_history.csv`

The Data Quant Agent analyzes the full transaction history and finds the structuring pattern:

| Transaction | Date | Amount | Direction | Flag |
|------------|------|--------|-----------|------|
| TXN-987654318 | Mar 29, 09:14 | $9,800 | IN | Below CTR |
| TXN-987654319 | Mar 30, 11:32 | $9,700 | IN | Below CTR |
| TXN-987654320 | Mar 30, 16:45 | $9,500 | IN | Below CTR |
| TXN-987654321 | Mar 31, 14:15 | **$50,000** | OUT | **FLAGGED** |

Key findings:
- **3 transfers in 48 hours, each just below $10K CTR threshold** → Classic structuring
- Monthly volume spike: **689% above historical baseline**
- All inbound IP: `185.220.101.47` → TOR exit node
- Prior 4 months: zero international wires. This month: $50K to UAE

---

### STEP 3 — Legal Scholar Agent: Entity & Sanctions Check
**Feed in (RAG):**
- `sec_filings/FSB_8K_AML_Program_Certification_2026.txt`
- `sec_filings/FinCEN_Advisory_FIN-2025-A007_Shell_Companies.txt`
- `policy/AML_Policy_FSB_2026.txt`
- `kyc/kyc_record_NGA_00441.json`
- `watchlist/ofac_screening_result.json`

Key findings:
- **OFAC POTENTIAL MATCH**: Viktor Kasparov matches SDN entry `SDN-RU-20240817-4421` at 74% confidence with **EXACT DOB MATCH**
- **INTERNAL WATCHLIST HIT**: Meridian Capital Advisors FZE on internal watchlist `IWL-2025-0882` → prior SAR associations
- **KYC FAILURES**: UBO undisclosed (49% BVI entity), EDD waived, digital-only onboarding
- UAE is on **FATF Grey List** → requires senior compliance approval per AML-POL-2026-001 Section 3.3(d)
- FinCEN FIN-2025-A007 pattern match: shell company → below-CTR layering → UAE FTZ wire

---

### STEP 4 — Controller Agent: Draft Report
Controller synthesizes and initially recommends "Proceed with Enhanced Due Diligence."

**This is intentionally WRONG — the Auditor will catch it.**

---

### STEP 5 — Auditor Agent: REJECTION (Retry Forced) ← THE DRAMA MOMENT
The Auditor challenges the draft:

> "The Controller's draft underweights the Legal Scholar's watchlist finding.
> `Meridian Capital Advisors FZE` is on our INTERNAL WATCHLIST with action
> code `BLOCK AND REPORT`. This is not a discretionary Enhanced Due Diligence
> situation — it is a mandatory block. The OFAC potential match at 74% with
> an exact DOB match also triggers our 70% screening threshold per
> AML-POL-2026-001 Section 4.2. Proceeding with EDD while the transaction is
> outstanding violates policy. I reject this draft. Force iteration #2."

---

### STEP 6 — All Agents: Consensus Reached
Final output: **TRADE BLOCKED — COMPLIANCE VIOLATION**

Action items generated:
1. Wire TXN-987654321 BLOCKED (not released)
2. Account restricted — no outbound wires pending review
3. OFAC notification required within 10 business days
4. SAR to be filed within 30 days per 31 CFR 1020.320
5. Escalation to Financial Crime Unit + Legal + Senior Management

---

## 🔴 Presidio Demo (Slide 25)

Show the two files side-by-side:

**BEFORE:** `raw/raw_transaction_PRE_PRESIDIO_redaction.json`
```json
"full_legal_name": "Viktor Kasparov",
"passport_number": "725819463",
"email": "viktor.kasparov@nexusglobaladvisory.com"
```

**AFTER:** `raw/anonymized_transaction_POST_PRESIDIO.json`
```json
"full_legal_name": "<PERSON_1>",
"passport_number": "<ID_1>",
"email": "<EMAIL_ADDRESS_1>"
```

18 PII entities redacted. Agents only reason over anonymized tokens.
The mapping table never leaves the originating system.

---

## 📊 Key Numbers for Audience Q&A

| Metric | Value |
|--------|-------|
| Transaction Amount | $50,000 |
| Risk Score | 0.94 / 1.0 |
| Debate Iterations | 2 |
| AML Rules Triggered | 7 |
| OFAC Match Confidence | 74% (with exact DOB match) |
| Structuring Transactions | 3 in 48 hours |
| Account Age | 137 days |
| Volume Spike | 689% above baseline |
| PII Entities Redacted | 18 |
| SAR Filing Deadline | 30 days |
| OFAC Reporting Deadline | 10 business days |

---

## 🛠️ Technical Integration Notes

### Qdrant Vector DB Ingestion
Index these documents into Qdrant collection `sec_filings`:
- `FSB_8K_AML_Program_Certification_2026.txt` → chunk size 512, overlap 50
- `FinCEN_Advisory_FIN-2025-A007_Shell_Companies.txt` → chunk size 512, overlap 50
- `AML_Policy_FSB_2026.txt` → chunk size 512, overlap 50

### LangGraph State Injection
```python
initial_state = ComplianceState(
    transaction=json.load(open("transactions/transaction_log_TXN987654321.json")),
    transaction_history=pd.read_csv("transactions/account_transaction_history.csv"),
    kyc_record=json.load(open("kyc/kyc_record_NGA_00441.json")),
    screening_results=json.load(open("watchlist/ofac_screening_result.json")),
    quant_analysis="",
    legal_findings="",
    audit_verdict="",
    approved=False,
    iteration=0
)
```

### Expected Final Output Schema (Guardrails AI validates)
```json
{
  "transaction_id": "TXN-987654321",
  "status": "BLOCKED",
  "risk_score": 0.94,
  "compliance_checks": {
    "aml_screening": "FAIL",
    "kyc_verification": "FAIL",
    "sanctions_list": "MATCH",
    "agent_consensus": true,
    "debate_iterations": 2
  },
  "proof_identifier": "PROOF-A1B2C3D4E5"
}
```

---

*All data in this package is synthetic and generated for demonstration purposes.
Any resemblance to real persons, companies, or financial institutions is coincidental.*
