import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_all
generate_all.main(["languages"])
