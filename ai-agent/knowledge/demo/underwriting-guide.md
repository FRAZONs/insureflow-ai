---
doc_key: underwriting-guide
title: Underwriting guide for agents and administrators
doc_type: UNDERWRITING_GUIDE
category: GENERAL
version: 2026.1
effective_from: 2026-04-01
access_scope: STAFF
approved_by: synthetic-demo-content
---
# About this guide

Synthetic demonstration content for the InsureFlow AI demo platform. Internal staff guidance: visible to AGENT and ADMIN users only, never to customers.

# How the automatic decision works

Every quote gets one of three decisions from rule set v1.

**DECLINE** when any hard product limit is broken:

- age below the product's minimum or above its maximum entry age;
- sum insured below the product's minimum or above its maximum;
- a term the product does not offer.

**REFER** when the request is within limits but a risk trigger applies:

- sum insured above ₹50 lakh (the automatic approval limit);
- smoker older than 50.

**ELIGIBLE** otherwise.

Every decision lists all the reasons that applied, as stable codes, for example `SUM_INSURED_ABOVE_AUTO_LIMIT` or `SMOKER_OVER_50`.

# Product limits

| Product | Entry age | Sum insured | Terms (years) |
|---|---|---|---|
| Term Life Basic | 18–55 | ₹25 lakh – ₹1 crore | 10, 15, 20 |
| Term Life Plus | 18–60 | ₹50 lakh – ₹5 crore | 10, 15, 20, 25, 30 |
| Health Silver | 18–65 | ₹3 lakh – ₹10 lakh | 1, 2, 3 |
| Health Gold | 18–70 | ₹5 lakh – ₹50 lakh | 1, 2, 3 |
| Car Comprehensive | 18–75 | ₹1 lakh – ₹50 lakh | 1, 3 |
| Two-Wheeler Cover | 18–75 | ₹25,000 – ₹3 lakh | 1, 2, 3, 5 |
| Domestic Travel | 18–70 | ₹1 lakh – ₹10 lakh | 1 |
| International Travel | 18–70 | ₹25 lakh – ₹2 crore | 1 |

# Handling a referred application

1. Check that KYC is verified; a referred case is never issued without it.
2. **Sum insured above ₹50 lakh:** ask for proof of income. Cover above 15 times annual income is normally reduced to that level.
3. **Smoker older than 50:** ask for a recent medical report including lipid profile and ECG. Abnormal results lead to a reduced sum insured or a decline.
4. Record the reason for the decision in the application notes. Decisions are audited.

# Guidance for agents

- Agents can see only their assigned customers.
- Never promise acceptance of a referred application before the underwriting review.
- Never suggest that a customer leave out a medical condition or their smoking status. Non-disclosure can make a claim invalid later.
- Explain a DECLINE by the specific limit that was broken, and offer a product or sum insured that fits.
