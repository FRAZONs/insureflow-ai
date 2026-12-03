---
doc_key: kyc-guidelines
title: KYC identity document checks for administrators
doc_type: UNDERWRITING_GUIDE
category: GENERAL
version: 2026.1
effective_from: 2026-04-01
access_scope: STAFF
approved_by: synthetic-demo-content
---
# About this guide

Synthetic demonstration content for the InsureFlow AI demo platform. Internal staff guidance for checking KYC
identity documents: visible to AGENT and ADMIN users only, never to customers. The administrator makes every KYC
decision; the AI KYC check only advises.

# Which documents prove identity

One of these is required: Aadhaar card, PAN card, passport or driving licence. An address proof alone does not
prove identity. A customer may upload more than one; one clear, matching identity document is enough.

# Aadhaar identity document checks

- The number has 12 digits, does not start with 0 or 1, and its last digit is a Verhoeff check digit. InsureFlow
  checks this at upload and stores only the last 4 digits.
- The name and date of birth (or year of birth on older cards) must match the profile.
- Masked Aadhaar copies (only the last 4 digits visible) are acceptable and preferred.

# PAN card verification

- Format: 5 letters, 4 digits, 1 letter. The 4th letter is the holder type: P for an individual. A PAN for a
  company (C) or firm (F) cannot be used for a personal policy.
- The name must match; the father's name on the card is not compared.

# Passport and driving licence verification

- Check the expiry date. An expired passport or licence is not accepted; ask for a current one.
- A driving licence number has the state code, RTO code, year of issue and a 7-digit serial number.

# Comparing names, dates and addresses

- Ignore case, initials, spacing and the order of first and last names.
- A different date of birth is a mismatch, not a typo, unless the customer corrects the profile.
- The address on an address proof should match the city and pincode on the profile.

# When to ask for another document

Ask the customer for a new upload when the document is blurred, cropped, expired, or a photo of a screen. Do not
reject for poor quality alone.

# When to reject

Reject only for a clear contradiction: the document belongs to someone else (a different name and date of birth),
the number does not match the number entered, or the document shows signs of editing. Record the reason.

# What must never influence the decision

Gender, religion, caste, community, appearance in the photograph, marital status and where in the country the
customer lives are never reasons to verify or reject.
