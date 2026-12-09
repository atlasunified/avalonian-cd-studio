"""Give the test process a disposable installation, including its catalog and caches."""
import shutil
import tempfile
from pathlib import Path

_workspace = tempfile.TemporaryDirectory(prefix='avalonian-check-')
APP_PATH = Path(_workspace.name) / 'app'
shutil.copytree(Path(__file__).resolve().parents[1] / 'app', APP_PATH,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
