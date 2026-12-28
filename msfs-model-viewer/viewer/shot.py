"""Draw one picture of a model from a view spec. Runs from any folder: python -X utf8 shot.py --help"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from view.cli import main  # noqa: E402

if __name__ == "__main__":
    first = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit(main(sys.argv[1:] if first in ("shot", "serve", "doctor", "notes") else ["shot", *sys.argv[1:]]))
