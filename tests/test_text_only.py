"""The text-only install has no voice packages, so the server must start without them."""

import subprocess
import sys


def test_server_starts_without_voice_packages():
    code = (
        "import sys\n"
        "for m in ('numpy', 'pipecat', 'fastembed', 'scipy', 'onnxruntime'): sys.modules[m] = None\n"
        "from baitline.config import Settings\n"
        "from baitline.api.app import create_app\n"
        "create_app(Settings(_env_file=None, database_url='sqlite+aiosqlite:///:memory:'))\n"
        "print('ok')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.stdout.strip() == "ok", r.stderr[-800:]
