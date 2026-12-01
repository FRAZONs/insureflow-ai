---
description: Scaffold one InsureFlow microservice from the standard template
argument-hint: "<name> (e.g. identity, customer, policy, quote, claims, billing)"
---

Scaffold `services/$ARGUMENTS-service/` for the InsureFlow project.

1. Load the `insureflow` skill and read skill.md §3, §7.1, §9 and the service's section in ARCHITECTURE.md §3.
2. Confirm the service is one of the six approved services. If it is not, stop. A new service needs an ADR.
3. Delegate to **backend-agent**: create the §7.1 folder template with the `create_app` factory, config with fail-fast env validation, health endpoints, the error handlers from `insureflow_common`, an empty migrations setup, `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` and a README skeleton.
4. Delegate to **devops-agent** (after backend-agent finishes): Dockerfile, compose entry with its own `DATABASE_URL` only, gateway route, DB/role in `database/init/`.
5. Delegate to **testing-agent**: health-endpoint tests and an app-factory test.
6. Run `python scripts/validate.py --service $ARGUMENTS-service` and report the real output.
