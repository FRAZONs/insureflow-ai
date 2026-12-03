#!/usr/bin/env python3
"""InsureFlow AI validation harness.

One repeatable command that checks the whole project (or one service) and
reports real results. Every check ends as PASS, FAIL or SKIP; SKIP always carries
a reason and is never counted as a pass. Exit code is 1 if any check FAILs.

Usage:
    python scripts/validate.py                       # everything
    python scripts/validate.py --service identity-service
    python scripts/validate.py --only lint
    python scripts/validate.py --list
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"

REQUIRED_DOCS = [
    "README.md",
    "CLAUDE.md",
    "skill.md",
    "REQUIREMENTS.md",
    "ARCHITECTURE.md",
    "DEVELOPMENT.md",
    "TESTING.md",
    "CHANGELOG.md",
    ".env.example",
    "docs/MILESTONES.md",
]

REQUIRED_AGENTS = [
    "architecture-agent",
    "backend-agent",
    "frontend-agent",
    "testing-agent",
    "security-agent",
    "devops-agent",
]

REQUIRED_SERVICE_FILES = ["app", "tests", "Dockerfile", "requirements.txt", "README.md"]

# Patterns for credentials that must never appear in the repository.
SECRET_PATTERNS = {
    "private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"),
    "Anthropic API key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "OpenAI-style API key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "Snyk/UUID-style token assignment": re.compile(
        r"(?i)\bSNYK_TOKEN\s*[=:]\s*['\"]?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    ),
}

SENSITIVE_ENV_KEY = re.compile(r"(PASSWORD|SECRET|API_KEY|TOKEN|PRIVATE_KEY)")
PLACEHOLDER_VALUES = {"", "change-me"}

PYTHON_DIRS = ["scripts", "services", "libs", "ai-agent"]


@dataclass
class Result:
    name: str
    status: str
    detail: str = ""
    duration: float = 0.0
    output: str = ""


@dataclass
class Check:
    name: str
    group: str
    func: Callable[[], tuple[str, str, str]]
    services: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- helpers


def run(cmd: list[str], cwd: Path = ROOT, timeout: int = 900, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run a command, returning (exit_code, combined_output)."""
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv lists built by this script, never shell
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s: {' '.join(cmd)}"
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def python_module_available(module: str) -> bool:
    code, _ = run([sys.executable, "-c", f"import {module}"])
    return code == 0


def parse_frontmatter(text: str) -> dict[str, str] | None:
    """Parse a minimal YAML frontmatter block (flat `key: value` pairs only)."""
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    data: dict[str, str] = {}
    for line in parts[1].strip().splitlines():
        if ":" in line and not line.startswith((" ", "\t", "#")):
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def repo_files() -> list[Path]:
    """Tracked plus untracked-but-not-ignored files."""
    code, out = run(["git", "ls-files", "--cached", "--others", "--exclude-standard"])
    if code != 0:
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]
    return [ROOT / line for line in out.splitlines() if line and (ROOT / line).is_file()]


def find_secrets(text: str) -> list[str]:
    return [label for label, pattern in SECRET_PATTERNS.items() if pattern.search(text)]


def non_placeholder_env_secrets(text: str) -> list[str]:
    """Return keys in an env template whose sensitive value is not a placeholder."""
    offenders = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if SENSITIVE_ENV_KEY.search(key) and value.strip().strip("'\"") not in PLACEHOLDER_VALUES:
            offenders.append(key.strip())
    return offenders


def discover_services() -> list[Path]:
    services_dir = ROOT / "services"
    if not services_dir.is_dir():
        return []
    return sorted(p for p in services_dir.iterdir() if p.is_dir() and p.name.endswith("-service"))


def existing_python_dirs() -> list[str]:
    return [d for d in PYTHON_DIRS if any((ROOT / d).rglob("*.py"))]


# --------------------------------------------------------------------------- project checks


def check_docs() -> tuple[str, str, str]:
    missing = [d for d in REQUIRED_DOCS if not (ROOT / d).is_file()]
    if missing:
        return FAIL, f"missing: {', '.join(missing)}", ""
    return PASS, f"{len(REQUIRED_DOCS)} required documents present", ""


def check_claude_config() -> tuple[str, str, str]:
    problems: list[str] = []
    for agent in REQUIRED_AGENTS:
        path = ROOT / ".claude" / "agents" / f"{agent}.md"
        if not path.is_file():
            problems.append(f"agent missing: {agent}")
            continue
        fm = parse_frontmatter(path.read_text(encoding="utf-8"))
        if not fm or fm.get("name") != agent or not fm.get("description"):
            problems.append(f"agent frontmatter invalid: {agent}")
        copilot_path = ROOT / ".github" / "agents" / f"{agent}.agent.md"
        if not copilot_path.is_file():
            problems.append(f"Copilot agent missing: {agent}")
            continue
        copilot_fm = parse_frontmatter(copilot_path.read_text(encoding="utf-8"))
        if (
            not copilot_fm
            or copilot_fm.get("name") != agent
            or not copilot_fm.get("description")
            or not copilot_fm.get("tools")
        ):
            problems.append(f"Copilot agent frontmatter invalid: {agent}")
    skills = list((ROOT / ".claude" / "skills").glob("*/SKILL.md"))
    if not skills:
        problems.append("no skills in .claude/skills/*/SKILL.md")
    for skill in skills:
        fm = parse_frontmatter(skill.read_text(encoding="utf-8"))
        if not fm or not fm.get("name") or not fm.get("description"):
            problems.append(f"skill frontmatter invalid: {skill.parent.name}")
    commands = list((ROOT / ".claude" / "commands").glob("*.md"))
    if not commands:
        problems.append("no commands in .claude/commands")
    claude_md = ROOT / "CLAUDE.md"
    if claude_md.is_file() and "@skill.md" not in claude_md.read_text(encoding="utf-8"):
        problems.append("CLAUDE.md does not import @skill.md")
    orchestrator = ROOT / ".github" / "agents" / "insureflow-orchestrator.agent.md"
    if not orchestrator.is_file():
        problems.append("Copilot orchestrator missing")
    else:
        fm = parse_frontmatter(orchestrator.read_text(encoding="utf-8"))
        if not fm or fm.get("name") != "insureflow-orchestrator" or not fm.get("agents"):
            problems.append("Copilot orchestrator frontmatter invalid")
    if problems:
        return FAIL, "; ".join(problems), ""
    return (
        PASS,
        f"{len(REQUIRED_AGENTS)} Claude + Copilot role agents, {len(skills)} skill(s), {len(commands)} commands",
        "",
    )


def check_secrets() -> tuple[str, str, str]:
    findings: list[str] = []
    code, tracked_env = run(["git", "ls-files", ".env", "*.pem", "*.key"])
    if code == 0 and tracked_env.strip():
        findings.append(f"secret files tracked by git: {tracked_env.split()}")
    gitignore = ROOT / ".gitignore"
    if not gitignore.is_file() or ".env" not in gitignore.read_text(encoding="utf-8"):
        findings.append(".gitignore does not exclude .env")
    scanned = 0
    for path in repo_files():
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".ico", ".woff", ".woff2"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        rel = path.relative_to(ROOT).as_posix()
        for label in find_secrets(text):
            findings.append(f"{rel}: {label}")
        if path.name == ".env.example":
            for key in non_placeholder_env_secrets(text):
                findings.append(f"{rel}: {key} has a non-placeholder value")
    note = ""
    if shutil.which("gitleaks"):
        gl_code, gl_out = run(["gitleaks", "detect", "--no-banner", "--source", str(ROOT), "--redact"])
        if gl_code != 0:
            findings.append("gitleaks reported leaks")
        note = "; gitleaks: " + ("clean" if gl_code == 0 else "LEAKS")
        output = gl_out
    else:
        note = "; gitleaks not installed locally (runs in CI)"
        output = ""
    if findings:
        return FAIL, "; ".join(findings) + note, output
    return PASS, f"built-in scanner: {scanned} files clean{note}", output


def check_lint() -> tuple[str, str, str]:
    dirs = existing_python_dirs()
    if not dirs:
        return SKIP, "no Python sources yet", ""
    if not python_module_available("ruff"):
        return FAIL, "ruff not installed: pip install -r requirements-dev.txt", ""
    code1, out1 = run([sys.executable, "-m", "ruff", "check", *dirs])
    code2, out2 = run([sys.executable, "-m", "ruff", "format", "--check", *dirs])
    output = f"$ ruff check\n{out1}\n$ ruff format --check\n{out2}"
    if code1 or code2:
        return FAIL, f"ruff check exit {code1}, ruff format exit {code2}", output
    return PASS, f"ruff check + format clean on {', '.join(dirs)}", output


def check_harness_selftest() -> tuple[str, str, str]:
    tests = ROOT / "scripts" / "tests"
    if not tests.is_dir():
        return SKIP, "no scripts/tests directory", ""
    if not python_module_available("pytest"):
        return FAIL, "pytest not installed: pip install -r requirements-dev.txt", ""
    code, out = run([sys.executable, "-m", "pytest", "-q", "--no-header", str(tests)])
    summary = out.strip().splitlines()[-1] if out.strip() else "no output"
    return (PASS if code == 0 else FAIL), summary, out


def check_ai_agent() -> tuple[str, str, str]:
    agent = ROOT / "ai-agent"
    if not (agent / "tests").is_dir():
        return SKIP, "ai-agent has no tests/ directory yet", ""
    if not python_module_available("pytest"):
        return FAIL, "pytest not installed: pip install -r requirements-dev.txt", ""
    code, out = run([sys.executable, "-m", "pytest", "-q", "--no-header", "--cov", "--cov-report=term"], cwd=agent)
    lines = out.strip().splitlines()
    summary = lines[-1] if lines else "no output"
    return (PASS if code == 0 else FAIL), summary, out


def check_compose() -> tuple[str, str, str]:
    if not (ROOT / "docker-compose.yml").is_file():
        return SKIP, "docker-compose.yml not created yet (M1)", ""
    if not shutil.which("docker"):
        return SKIP, "docker not installed", ""
    # CI and fresh clones have no .env (git-ignored): check against the .env.example placeholders and a dummy
    # JWT key, so the check validates the files themselves, not the presence of local secrets.
    env, env_args, source = None, [], ".env"
    if not (ROOT / ".env").is_file():
        env = {**os.environ, "JWT_PRIVATE_KEY": "validate-placeholder", "GRAFANA_ADMIN_PASSWORD": "change-me"}
        env_args, source = ["--env-file", ".env.example"], ".env.example"
    stacks = [["docker-compose.yml"], ["docker-compose.yml", "docker-compose.prod.yml"]]
    stacks.append(["docker-compose.yml", "docker-compose.monitoring.yml"])
    outputs = []
    for files in stacks:
        if not all((ROOT / f).is_file() for f in files):
            continue
        cmd = ["docker", "compose", *env_args, *(a for f in files for a in ("-f", f)), "config", "--quiet"]
        code, out = run(cmd, env=env)
        outputs.append(f"$ {' '.join(cmd)}\n{out}")
        if code:
            return FAIL, f"docker compose config failed for {' + '.join(files)}", "\n".join(outputs)
    return PASS, f"docker compose config: base, prod and monitoring stacks ({source})", "\n".join(outputs)


def check_frontend() -> tuple[str, str, str]:
    pkg = ROOT / "frontend" / "package.json"
    if not pkg.is_file():
        return SKIP, "frontend not scaffolded yet (M7)", ""
    npm = shutil.which("npm")
    if not npm:
        return SKIP, "npm not installed", ""
    outputs = []
    for script in ("lint", "test", "build"):
        code, out = run([npm, "run", script, "--if-present"], cwd=ROOT / "frontend")
        outputs.append(f"$ npm run {script}\n{out}")
        if code:
            return FAIL, f"npm run {script} failed (exit {code})", "\n".join(outputs)
    return PASS, "lint, test, build", "\n".join(outputs)


def check_k8s() -> tuple[str, str, str]:
    overlays = sorted((ROOT / "k8s" / "overlays").glob("*/kustomization.yaml"))
    if not overlays:
        return SKIP, "k8s manifests not created yet (M9)", ""
    if not shutil.which("kubectl"):
        return SKIP, "kubectl not installed", ""
    outputs = []
    for overlay in overlays:
        code, out = run(["kubectl", "kustomize", str(overlay.parent)])
        outputs.append(f"$ kubectl kustomize {overlay.parent.name}: exit {code}")
        if code:
            return FAIL, f"overlay {overlay.parent.name} failed to render", out
    return PASS, f"{len(overlays)} overlays render", "\n".join(outputs)


def component_check(component: Path, kind: str) -> tuple[str, str, str]:
    """Run scripts/service_checks.py (migration round-trip or OpenAPI drift) inside a component directory."""
    code, out = run([sys.executable, str(ROOT / "scripts" / "service_checks.py"), kind], cwd=component)
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    summary = next((ln for ln in lines if not ln.startswith(("-", "+", "@", " "))), "no output")
    return (PASS if code == 0 else FAIL), summary[:160], out


def check_ai_agent_migrations() -> tuple[str, str, str]:
    agent = ROOT / "ai-agent"
    if not (agent / "migrations").is_dir():
        return SKIP, "ai-agent has no migrations/ directory", ""
    return component_check(agent, "migrations")


def check_ai_agent_openapi() -> tuple[str, str, str]:
    agent = ROOT / "ai-agent"
    if not (agent / "agent.py").is_file():
        return SKIP, "ai-agent not created yet", ""
    return component_check(agent, "openapi")


# --------------------------------------------------------------------------- service checks


def service_checks(service: Path) -> list[Check]:
    name = service.name

    def structure() -> tuple[str, str, str]:
        missing = [f for f in REQUIRED_SERVICE_FILES if not (service / f).exists()]
        if missing:
            return FAIL, f"missing: {', '.join(missing)}", ""
        return PASS, "standard layout present", ""

    def tests() -> tuple[str, str, str]:
        if not (service / "tests").is_dir():
            return FAIL, "no tests/ directory", ""
        if not python_module_available("pytest"):
            return FAIL, "pytest not installed: pip install -r requirements-dev.txt", ""
        code, out = run(
            [sys.executable, "-m", "pytest", "-q", "--no-header", "--cov=app", "--cov-report=term"],
            cwd=service,
        )
        lines = out.strip().splitlines()
        summary = lines[-1] if lines else "no output"
        return (PASS if code == 0 else FAIL), summary, out

    def migrations() -> tuple[str, str, str]:
        if not (service / "migrations").is_dir():
            return SKIP, "no migrations/ directory", ""
        return component_check(service, "migrations")

    def openapi() -> tuple[str, str, str]:
        return component_check(service, "openapi")

    return [
        Check(f"{name}:structure", "service", structure, [name]),
        Check(f"{name}:tests", "service", tests, [name]),
        Check(f"{name}:migrations", "service", migrations, [name]),
        Check(f"{name}:openapi", "service", openapi, [name]),
    ]


# --------------------------------------------------------------------------- runner


def build_checks() -> list[Check]:
    checks = [
        Check("docs", "project", check_docs),
        Check("claude-config", "project", check_claude_config),
        Check("secrets", "project", check_secrets),
        Check("lint", "project", check_lint),
        Check("harness-selftest", "project", check_harness_selftest),
        Check("ai-agent", "project", check_ai_agent),
        Check("ai-agent:migrations", "project", check_ai_agent_migrations),
        Check("ai-agent:openapi", "project", check_ai_agent_openapi),
        Check("compose", "project", check_compose),
        Check("frontend", "project", check_frontend),
        Check("k8s", "project", check_k8s),
    ]
    for service in discover_services():
        checks.extend(service_checks(service))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="InsureFlow AI validation harness")
    parser.add_argument("--service", help="only run checks for this service (e.g. identity-service)")
    parser.add_argument("--only", help="only run checks whose name contains this text")
    parser.add_argument("--list", action="store_true", help="list checks without running them")
    parser.add_argument("--verbose", "-v", action="store_true", help="print command output for every check")
    args = parser.parse_args(argv)

    checks = build_checks()
    if args.service:
        if not (ROOT / "services" / args.service).is_dir():
            print(f"error: services/{args.service} does not exist", file=sys.stderr)
            return 2
        checks = [c for c in checks if args.service in c.services]
    if args.only:
        checks = [c for c in checks if args.only in c.name]

    services = discover_services()
    print(f"InsureFlow validation harness: {len(services)} service(s) discovered, {len(checks)} check(s) selected")
    if args.list:
        for c in checks:
            print(f"  [{c.group}] {c.name}")
        return 0

    results: list[Result] = []
    for c in checks:
        start = time.perf_counter()
        try:
            status, detail, output = c.func()
        except Exception as exc:  # noqa: BLE001 - a crashing check is a failing check
            status, detail, output = FAIL, f"check crashed: {exc!r}", ""
        results.append(Result(c.name, status, detail, time.perf_counter() - start, output))

    width = max((len(r.name) for r in results), default=10)
    print()
    for r in results:
        print(f"  {r.status:<4}  {r.name:<{width}}  {r.duration:6.2f}s  {r.detail}")
        if r.output and (args.verbose or r.status == FAIL):
            for line in r.output.splitlines()[-40:]:
                print(f"        | {line}")

    counts = {s: sum(1 for r in results if r.status == s) for s in (PASS, FAIL, SKIP)}
    print(f"\nSummary: {counts[PASS]} passed, {counts[FAIL]} failed, {counts[SKIP]} skipped")
    return 1 if counts[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
