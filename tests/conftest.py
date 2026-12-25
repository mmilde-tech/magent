import atexit
import os
import shutil
import tempfile

# Keep test sessions/backups/logs out of the real mAgent folders (must run before `config` import).
if not os.environ.get("MAGENT_STATE_DIR"):
    _state = tempfile.mkdtemp(prefix="magent-test-state-")
    os.environ["MAGENT_STATE_DIR"] = _state
    atexit.register(shutil.rmtree, _state, True)

# Never read the developer's real ~/.config/magent/config.toml (or %LOCALAPPDATA%\mAgent\config.toml).
if not os.environ.get("MAGENT_CONFIG_FILE"):
    os.environ["MAGENT_CONFIG_FILE"] = os.path.join(os.environ["MAGENT_STATE_DIR"], "no-config.toml")
