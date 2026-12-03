"""Reads config.yaml (and secrets.yaml if it exists). Every other file calls load_config()."""
import os
import yaml

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config(path=None):
    path = path or os.path.join(BASE_DIR, "config.yaml")
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    # secrets (Telegram token) live in a separate file that is never pushed to GitHub
    secrets_path = os.path.join(BASE_DIR, "secrets.yaml")
    if os.path.exists(secrets_path):
        with open(secrets_path, "r", encoding="utf-8") as f:
            cfg.update(yaml.safe_load(f) or {})

    # a news_times list with only comments loads as None, so make it an empty list
    cfg["news_times"] = cfg.get("news_times") or []
    return cfg
