import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = Path(os.environ.get("JOBAGENT_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("JOBAGENT_DB", DATA_DIR / "jobs.db"))
MODEL = os.environ.get("JOBAGENT_MODEL", "claude-opus-5-5")

try:  # optional .env support
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def companies() -> list[dict]:
    seen, out = set(), []
    for c in load_yaml("companies.yaml")["companies"]:
        key = (c["ats"], c["slug"])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def roles() -> dict:
    return load_yaml("roles.yaml")


def has_claude() -> bool:
    """True when Claude credentials are configured (API key or `ant auth login`)."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()
