from .admin import audit_blp, stats_blp
from .agent import blp as agent_blp

BLUEPRINTS = [agent_blp, audit_blp, stats_blp]
