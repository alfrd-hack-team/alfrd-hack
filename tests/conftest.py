import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "person1_rules"))

PACK = Path(os.environ.get("PACK", ROOT / "keane-keith-pack-full"))
