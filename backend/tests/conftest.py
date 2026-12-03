"""Keep test credentials separate from the private application database."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

_test_state = TemporaryDirectory(prefix="voting-test-state-")
os.environ["VOTING_CREDENTIAL_DB"] = str(Path(_test_state.name) / "credentials.sqlite3")
