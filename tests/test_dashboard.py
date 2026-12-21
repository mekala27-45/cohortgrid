"""Run the static dashboard in a temporary site using a local headless Chrome."""

import functools
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


HERE = Path(__file__).resolve().parent
CHROME = shutil.which("google-chrome") or shutil.which("chromium")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(CHROME, "Browser smoke test needs Chrome or Chromium")
class DashboardTests(unittest.TestCase):
    def test_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "site"
            shutil.copytree(HERE.parent / "docs", root)
            shutil.copy(HERE / "dashboard.html", root)
            handler = functools.partial(QuietHandler, directory=str(root))
            with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    result = subprocess.run(
                        [
                            CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                            f"--user-data-dir={tmp}/profile", "--dump-dom",
                            f"http://127.0.0.1:{server.server_port}/dashboard.html",
                        ],
                        capture_output=True, encoding="utf-8", timeout=45,
                    )
                finally:
                    server.shutdown()
                    thread.join()
            self.assertEqual(result.returncode, 0, result.stderr[-1000:])
            self.assertIn('data-result="pass"', result.stdout, result.stdout[-900:])
