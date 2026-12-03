from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config(path=None):
    path = Path(path) if path else ROOT / "config.yaml"
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for key in ("data_csv", "model_path", "meta_path", "macro_csv"):
        if key in cfg:
            cfg[key] = str(ROOT / cfg[key])
    return cfg
