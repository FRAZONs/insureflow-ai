from .admin import audit_blp, stats_blp
from .agent import blp as agent_blp
from .claim_reviews import blp as claim_reviews_blp
from .kyc_reviews import blp as kyc_reviews_blp
from .policy_terms import blp as policy_terms_blp

BLUEPRINTS = [agent_blp, audit_blp, stats_blp, claim_reviews_blp, kyc_reviews_blp, policy_terms_blp]
