"""Make the integration importable as ``custom_components.luchtmeetnet``."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
