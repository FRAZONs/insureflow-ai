"""seed the product catalogue (two or more products per line, FR-POL-01)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01

Amounts are integer paise (Rs 1 = 100 paise). IDs are deterministic (uuid5 of the code)
so every environment gets the same product ids.
"""

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_NS = uuid.UUID("6f1c5c1e-4a43-4b8e-9d3e-0b6a2f1c9a10")
LAKH = 100_000 * 100  # Rs 1,00,000 in paise
CRORE = 100 * LAKH

PRODUCTS = [
    {
        "code": "LIFE_TERM_BASIC",
        "name": "Term Life Basic",
        "line": "LIFE",
        "description": "Pure term cover that pays the sum insured to the nominee on death during the term.",
        "min_sum_insured_amount": 25 * LAKH,
        "max_sum_insured_amount": 1 * CRORE,
        "term_options_years": [10, 15, 20],
        "min_entry_age": 18,
        "max_entry_age": 55,
        "features": ["Death benefit to nominee", "Level premium for the whole term", "Tax benefit u/s 80C (simulated)"],
        "exclusions": ["Suicide within the first 12 months", "Death due to participation in criminal acts"],
    },
    {
        "code": "LIFE_TERM_PLUS",
        "name": "Term Life Plus",
        "line": "LIFE",
        "description": "High-cover term plan with accidental death and critical illness riders built in.",
        "min_sum_insured_amount": 50 * LAKH,
        "max_sum_insured_amount": 5 * CRORE,
        "term_options_years": [10, 15, 20, 25, 30],
        "min_entry_age": 18,
        "max_entry_age": 60,
        "features": [
            "Death benefit to nominee",
            "Accidental death benefit (2x sum insured)",
            "Critical illness cover for 36 conditions",
            "Premium waiver on permanent disability",
        ],
        "exclusions": [
            "Suicide within the first 12 months",
            "Pre-existing critical illness not disclosed",
            "Hazardous sports unless declared",
        ],
    },
    {
        "code": "HEALTH_SILVER",
        "name": "Health Silver",
        "line": "HEALTH",
        "description": "Individual hospitalisation cover for essential medical needs.",
        "min_sum_insured_amount": 3 * LAKH,
        "max_sum_insured_amount": 10 * LAKH,
        "term_options_years": [1, 2, 3],
        "min_entry_age": 18,
        "max_entry_age": 65,
        "features": [
            "In-patient hospitalisation",
            "Pre- and post-hospitalisation (30/60 days)",
            "Day-care procedures",
            "Cashless at network hospitals",
        ],
        "exclusions": [
            "Pre-existing diseases for the first 36 months",
            "Cosmetic and dental treatment",
            "First 30 days except accidents",
        ],
    },
    {
        "code": "HEALTH_GOLD",
        "name": "Health Gold",
        "line": "HEALTH",
        "description": "Comprehensive health cover with higher limits, no room-rent cap and restore benefit.",
        "min_sum_insured_amount": 5 * LAKH,
        "max_sum_insured_amount": 50 * LAKH,
        "term_options_years": [1, 2, 3],
        "min_entry_age": 18,
        "max_entry_age": 70,
        "features": [
            "No room-rent limit",
            "100% sum insured restore once a year",
            "Pre- and post-hospitalisation (60/180 days)",
            "Annual health check-up",
            "No-claim bonus up to 50%",
        ],
        "exclusions": ["Pre-existing diseases for the first 24 months", "Cosmetic treatment", "Experimental treatment"],
    },
    {
        "code": "MOTOR_CAR_COMPREHENSIVE",
        "name": "Car Comprehensive",
        "line": "MOTOR",
        "description": "Own-damage and third-party cover for private cars (sum insured = insured declared value).",
        "min_sum_insured_amount": 1 * LAKH,
        "max_sum_insured_amount": 50 * LAKH,
        "term_options_years": [1, 3],
        "min_entry_age": 18,
        "max_entry_age": 75,
        "features": [
            "Own damage from accident, fire, theft and natural calamities",
            "Third-party liability",
            "Personal accident cover for owner-driver",
            "24x7 roadside assistance",
        ],
        "exclusions": ["Driving without a valid licence", "Driving under the influence", "Mechanical breakdown"],
    },
    {
        "code": "MOTOR_TWO_WHEELER",
        "name": "Two-Wheeler Cover",
        "line": "MOTOR",
        "description": "Comprehensive cover for motorcycles and scooters.",
        "min_sum_insured_amount": 25_000 * 100,
        "max_sum_insured_amount": 3 * LAKH,
        "term_options_years": [1, 2, 3, 5],
        "min_entry_age": 18,
        "max_entry_age": 75,
        "features": ["Own damage and theft", "Third-party liability", "Personal accident cover for owner-rider"],
        "exclusions": ["Racing or speed testing", "Driving under the influence", "Wear and tear"],
    },
    {
        "code": "TRAVEL_DOMESTIC",
        "name": "Domestic Travel",
        "line": "TRAVEL",
        "description": "Annual multi-trip cover for travel within India.",
        "min_sum_insured_amount": 1 * LAKH,
        "max_sum_insured_amount": 10 * LAKH,
        "term_options_years": [1],
        "min_entry_age": 18,
        "max_entry_age": 70,
        "features": ["Emergency hospitalisation", "Trip cancellation", "Loss of checked-in baggage"],
        "exclusions": ["Pre-existing conditions", "Adventure sports", "Travel against medical advice"],
    },
    {
        "code": "TRAVEL_INTERNATIONAL",
        "name": "International Travel",
        "line": "TRAVEL",
        "description": "Annual multi-trip cover for overseas travel including medical evacuation.",
        "min_sum_insured_amount": 25 * LAKH,
        "max_sum_insured_amount": 2 * CRORE,
        "term_options_years": [1],
        "min_entry_age": 18,
        "max_entry_age": 70,
        "features": [
            "Overseas medical expenses",
            "Emergency medical evacuation",
            "Passport loss assistance",
            "Trip delay and cancellation",
        ],
        "exclusions": ["Pre-existing conditions", "Travel to sanctioned countries", "War and terrorism"],
    },
]


def upgrade():
    products = sa.table(
        "products",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("line", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("min_sum_insured_amount", sa.BigInteger()),
        sa.column("max_sum_insured_amount", sa.BigInteger()),
        sa.column("currency", sa.String()),
        sa.column("term_options_years", postgresql.JSONB()),
        sa.column("min_entry_age", sa.Integer()),
        sa.column("max_entry_age", sa.Integer()),
        sa.column("features", postgresql.JSONB()),
        sa.column("exclusions", postgresql.JSONB()),
        sa.column("is_active", sa.Boolean()),
    )
    op.bulk_insert(
        products,
        [{"id": uuid.uuid5(_NS, p["code"]), "currency": "INR", "is_active": True, **p} for p in PRODUCTS],
    )


def downgrade():
    codes = sa.bindparam("codes", [p["code"] for p in PRODUCTS], expanding=True)
    op.get_bind().execute(sa.text("DELETE FROM products WHERE code IN :codes").bindparams(codes))
