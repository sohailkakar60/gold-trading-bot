import os
from agents.config_loader import load_config


def fixed_cfg():
    """Always the same settings, whatever you changed in the real config.yaml."""
    return load_config(os.path.join(os.path.dirname(__file__), "test_config.yaml"))
