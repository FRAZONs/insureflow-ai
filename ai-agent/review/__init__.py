"""AI claim review (FR-AI-13, ADR-22): an advisory ACCEPT / REJECT / INSUFFICIENT_EVIDENCE recommendation.

The admin's decision in claims-service (``PUT /api/claims/{id}/status``) stays the only decision. Nothing here
can change a claim: the ai-agent service identity may only read the review bundle and document bytes.
"""

ACCEPT, REJECT, INSUFFICIENT = "ACCEPT", "REJECT", "INSUFFICIENT_EVIDENCE"
RECOMMENDATIONS = (ACCEPT, REJECT, INSUFFICIENT)
