from .admin import audit_blp, stats_blp
from .agent import blp as agent_blp
from .claim_reviews import blp as claim_reviews_blp

BLUEPRINTS = [agent_blp, audit_blp, stats_blp, claim_reviews_blp]
