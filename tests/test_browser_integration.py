"""Opt-in tests in real Chromium; all traffic stays on local test servers.

INTEREST_BROWSER_TEST=1 python -m unittest discover -s tests -p test_browser_integration.py -v
Set INTEREST_TEST_BROWSER to use an existing Chromium executable.
"""
import contextlib
import http.server
import os
from pathlib import Path
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from playwright.sync_api import Error as BrowserError, sync_playwright

import nym


ROOT = Path(__file__).resolve().parents[1]


def launch(pw, **extra):
    executable = os.environ.get("INTEREST_TEST_BROWSER")
    return pw.chromium.launch(headless=True, **({"executable_path": executable} if executable else {}), **extra)


@contextlib.contextmanager
def local_server(server):
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join(3)


@unittest.skipUnless(os.environ.get("INTEREST_BROWSER_TEST") == "1", "set INTEREST_BROWSER_TEST=1 for Chromium integration tests")
class BrowserIntegration(unittest.TestCase):
    def test_local_app_flow_and_mobile_layout(self):
        with tempfile.TemporaryDirectory() as folder, open(Path(folder) / "server.log", "w+") as output:
            process = subprocess.Popen([sys.executable, "-u", "app.py", "--no-browser", "--port", "0"],
                                       cwd=ROOT, env={**os.environ, "ANTI_HOME": folder}, stdout=output, stderr=output)
            try:
                deadline, url = time.monotonic() + 15, None
                while time.monotonic() < deadline:
                    output.seek(0)
                    log = output.read()
                    match = re.search(r"http://127\.0\.0\.1:\d+/\?t=[A-Za-z0-9_-]+", log)
                    if match:
                        url = match.group()
                        break
                    self.assertIsNone(process.poll(), log)
                    time.sleep(0.05)
                self.assertIsNotNone(url, "app did not start")
                with sync_playwright() as pw:
                    browser = launch(pw)
                    page = browser.new_page(viewport={"width": 1280, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(url)
                    page.wait_for_function("document.querySelectorAll('.ai').length === 2")
                    self.assertTrue(page.locator("#plan").is_enabled())
                    self.assertNotIn("ChatGPT", page.locator("body").inner_text())
                    page.locator("#goal").fill("coding, gardening")
                    page.locator("#plan").click()
                    page.wait_for_function("document.querySelector('#plantable').innerText.includes('unique topics')")
                    page.wait_for_function("document.querySelector('#jobstate').innerText === 'done'")
                    self.assertEqual(page.locator("#plantable tr").count(), 11)
                    page.locator("#preview").click()
                    page.wait_for_function("document.querySelector('#log').innerText.includes('claude') && document.querySelector('#log').innerText.includes('gemini')")
                    page.wait_for_function("document.querySelector('#jobstate').innerText === 'done'")
                    page.locator("#understood").check()
                    page.locator("#approve").click()
                    page.wait_for_function("document.querySelector('#b3').innerText === 'approved'")
                    page.wait_for_function("document.querySelector('#jobstate').innerText === 'done'")
                    page.locator("#metrics").click()
                    page.wait_for_function("document.querySelector('#jobstate').innerText === 'done' && document.querySelector('#b6').innerText === 'dashboard ready'")
                    report = browser.new_page()
                    report.goto(url.replace("/?t=", "/report/transition.html?t="))
                    report.wait_for_selector("#stages tr:nth-child(11)")
                    page.locator("#networkmode").select_option("nym")
                    page.locator("#savenetwork").click()
                    page.wait_for_function("document.querySelector('#networknote').innerText.includes('socks5://127.0.0.1:1080')")
                    page.wait_for_function("document.querySelector('#b3').innerText === 'not approved'")
                    for width in (320, 390, 768, 1280):
                        page.set_viewport_size({"width": width, "height": 900})
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"layout overflow at {width}px")
                    self.assertEqual(errors, [])
                    browser.close()
            finally:
                process.terminate()
                process.wait(timeout=10)

    def test_socks5_remote_dns_and_no_direct_fallback(self):
        destinations, direct_requests = [], []

        class Proxy(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(5)
                greeting = self.rfile.read(2)
                if len(greeting) != 2:
                    return
                self.rfile.read(greeting[1])
                self.wfile.write(b"\x05\x00")
                self.wfile.flush()
                command = self.rfile.read(4)
                if len(command) != 4:
                    return  # preflight greeting only
                atyp = command[3]
                if atyp == 3:
                    name = self.rfile.read(self.rfile.read(1)[0]).decode()
                else:
                    name = self.rfile.read(4 if atyp == 1 else 16).hex()
                self.rfile.read(2)
                if name != "interest-mix.invalid":
                    self.wfile.write(b"\x05\x02\x00\x01" + bytes(6))
                    return
                destinations.append(name)
                self.wfile.write(b"\x05\x00\x00\x01" + bytes(6))
                self.wfile.flush()
                while self.rfile.readline() not in (b"\r\n", b"", b"\n"):
                    pass
                body = b"<html><title>SOCKS5 test</title><body>proxied successfully</body></html>"
                self.wfile.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: text/html\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)

        class Direct(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                direct_requests.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"unexpected direct request")

            def log_message(self, *args):
                pass

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True

        with local_server(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Direct)) as direct, sync_playwright() as pw:
            proxy = Server(("127.0.0.1", 0), Proxy)
            options = nym.browser_options({"mode": "nym", "proxy": f"socks5://127.0.0.1:{proxy.server_address[1]}"})
            browser = launch(pw, **options)
            try:
                page = browser.new_page()
                with local_server(proxy):
                    page.goto("http://interest-mix.invalid/check", timeout=10000)
                    self.assertIn("proxied successfully", page.locator("body").inner_text())
                    self.assertIn("interest-mix.invalid", destinations)
                with self.assertRaises(BrowserError):
                    page.goto(f"http://127.0.0.1:{direct.server_port}/must-not-be-direct", timeout=5000)
                self.assertEqual(direct_requests, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
