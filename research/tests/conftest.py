import json
import subprocess
import sys
from pathlib import Path

import pytest

RESEARCH = Path(__file__).resolve().parents[1]
REPO = RESEARCH.parent
sys.path.insert(0, str(RESEARCH))

TSX_LOADER = REPO / "apps" / "react-client" / "node_modules" / "tsx" / "dist" / "loader.mjs"


@pytest.fixture(scope="session")
def market():
    from pfiq.market import load_market
    return load_market()


@pytest.fixture(scope="session")
def ts_oracle():
    """Call the production TypeScript feature code with a JSON request."""
    if not TSX_LOADER.exists():
        pytest.skip("tsx not installed (run `bun install`)")

    def call(request: dict) -> dict:
        out = subprocess.run(
            ["node", "--import", str(TSX_LOADER), str(RESEARCH / "scripts" / "ts_feature_oracle.ts")],
            input=json.dumps(request), capture_output=True, text=True, cwd=REPO, check=True,
        )
        return json.loads(out.stdout)
    return call
