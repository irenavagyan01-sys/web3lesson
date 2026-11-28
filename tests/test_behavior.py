"""Regression checks for random exploration, routing and saved-state behavior."""
import contextlib
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import types
import unittest
from unittest.mock import MagicMock, patch

import anti
import app
import interests
import nym


class IsolatedState(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        for name, value in {"STATE": root / "state", "OUT": root / "out",
                            "ROADMAP_F": root / "state/roadmap.json", "LOG_F": root / "state/log.jsonl",
                            "METRICS_F": root / "state/metrics.jsonl", "VARIANTS_F": root / "state/variants.json"}.items():
            patcher = patch.object(anti, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.output = contextlib.redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)

    def plan(self, **kw):
        args = dict(check=False, days_per_stage=2, ais="claude,gemini", goal=None, seed=87, stages=10)
        anti.cmd_plan(types.SimpleNamespace(**{**args, **kw}))
        return anti.load_roadmap()


class RandomBehavior(IsolatedState):
    def test_planning_is_independent_of_history_and_models(self):
        with patch.object(anti.persona, "llm_json", side_effect=AssertionError("unexpected model")):
            rm = self.plan()
        self.assertNotIn("anti_persona", rm)
        self.assertEqual(rm["mode"], "random-interests")
        self.assertEqual(anti.assistants(rm), ["claude", "gemini"])
        self.assertFalse(anti.OUT.exists())
        self.assertGreaterEqual(rm["scores"]["categories"], 8)

    def test_mixes_are_varied_reproducible_and_can_revisit(self):
        for seed in range(30):
            stages = interests.generate(20, seed, ["claude", "gemini"], ["familiar topic"])
            self.assertEqual(stages, interests.generate(20, seed, ["claude", "gemini"], ["familiar topic"]))
            self.assertNotEqual(stages, interests.generate(20, seed + 1, ["claude", "gemini"], ["familiar topic"]))
            self.assertGreater(interests.diversity(stages)["unique_topics"], 20)
            self.assertTrue(any("Revisit:" in s["bridge"] for s in stages[1:]))
            for stage in stages:
                self.assertEqual(len(set(stage["topics"])), 3)
                self.assertEqual(len(set(stage["categories"].values())), 3)
                self.assertEqual(len(stage["search_queries"]), 5)
                self.assertEqual(len(stage["youtube_queries"]), 2)

    def test_variant_is_saved_and_resume_does_not_repeat_finished_actions(self):
        rm = self.plan()
        variant = anti.make_variant(rm, 1, 2, None)
        self.assertEqual(variant, anti.slot_source(rm, 1, 2, anti.load_variants()))
        self.assertEqual(variant, anti.make_variant(rm, 1, 2, None))
        acts = anti.slot_actions(variant, 1, 2, anti.assistants(rm))
        k, d, ch, text = acts[0]
        log = [dict(stage=k, day=d, channel=ch, text=text, ok=True)]
        self.assertEqual(anti.pending(acts, log), acts[1:])
        self.assertEqual(len(acts), 11)

    def test_legacy_chatgpt_fields_and_settings_never_route_to_it(self):
        anti.save_settings(assistants=["chatgpt", "claude"])
        self.assertEqual(anti.chosen_ais(), ["claude"])
        stage = {"search_queries": ["query"], "chat_prompts": ["legacy prompt"]}
        self.assertEqual(anti.slot_actions(stage, 1, 1, ["chatgpt", "gemini"]), [(1, 1, "google", "query")])
        with self.assertRaises(SystemExit):
            anti.parse_ais("chatgpt")
        anti.STATE.mkdir(exist_ok=True)
        anti.ROADMAP_F.write_text(json.dumps({"stages": [stage], "approved": "old"}))
        with self.assertRaisesRegex(SystemExit, "old destination-based"):
            anti.load_roadmap()
        self.plan()  # old plans can be replaced and are archived
        self.assertTrue(list(anti.STATE.glob("roadmap-*.json")))

    def test_approval_covers_route_and_ai_choice_but_pace_keeps_progress(self):
        rm = self.plan()
        rm["approved"] = anti.approval_id(rm)
        identity = anti.rid(rm)
        rm["days_per_stage"] = 4
        self.assertTrue(anti.is_approved(rm))
        anti.save_settings(network={"mode": "nym", "proxy": nym.DEFAULT_PROXY})
        self.assertFalse(anti.is_approved(rm))
        self.assertEqual(identity, anti.rid(rm))
        rm["approved"] = anti.approval_id(rm)
        anti.save_settings(network={"mode": "nym", "proxy": "socks5://127.0.0.1:1081"})
        self.assertFalse(anti.is_approved(rm))
        rm["approved"] = anti.approval_id(rm)
        rm["assistants"] = ["gemini"]
        self.assertFalse(anti.is_approved(rm))

    def test_ai_added_to_web_only_plan_gets_prompts_without_replacing_plan(self):
        rm = self.plan(ais="none")
        variant = anti.make_variant(rm, 1, 2, None)
        identity = anti.rid(rm)
        rm["assistants"] = ["gemini"]
        for source, day in ((rm["stages"][0], 1), (variant, 2)):
            acts = anti.slot_actions(source, 1, day, anti.assistants(rm))
            self.assertEqual(sum(a[2] == "gemini" for a in acts), 2)
        self.assertEqual(identity, anti.rid(rm))

    def test_bad_settings_never_default_to_direct(self):
        anti.STATE.mkdir()
        for value in ("{broken", "[]"):
            anti.settings_file().write_text(value)
            with self.assertRaisesRegex(ValueError, "Cannot read settings"):
                anti.network_config()

    def test_metrics_work_offline_and_escape_html_data(self):
        rm = self.plan(goal="</script><script>alert(1)</script>")
        anti.cmd_metrics(types.SimpleNamespace(judge=False))
        metrics = json.loads(anti.METRICS_F.read_text())
        self.assertEqual(metrics["completion"], 0)
        self.assertIn("unique_topics", metrics["plan"])
        report = (anti.OUT / "transition.html").read_text()
        self.assertNotIn("</script><script>alert", report)

    def test_ui_command_validation_and_no_empty_site_fallback(self):
        with self.assertRaises(ValueError):
            app.build("run", {"channels": []})
        with self.assertRaises(ValueError):
            app.build("network", {"network_mode": "nym", "proxy": "socks5://evil.example:1080"})
        args, _ = app.build("network", {"network_mode": "nym", "proxy": nym.DEFAULT_PROXY})
        self.assertEqual(args[-4:], ["--mode", "nym", "--proxy", nym.DEFAULT_PROXY])
        self.assertNotIn("chatgpt", app.CHANNELS)


class NymRouting(unittest.TestCase):
    def test_proxy_urls_are_strictly_local_without_credentials(self):
        for url in ("http://127.0.0.1:1080", "socks5://evil.example:1080", "socks5://127.0.0.1:0",
                    "socks5://user:pass@127.0.0.1:1080", "socks5://127.0.0.1:1080/path",
                    "socks5://127.0.0.1:70000", "socks5://127.0.0.1:1080?x", None):
            with self.subTest(url=url), self.assertRaises(ValueError):
                nym.config({"mode": "nym", "proxy": url})
        self.assertEqual(nym.config({"mode": "nym", "proxy": "socks5://[::1]:1080"})["proxy"], "socks5://[::1]:1080")

    def test_real_local_socks5_greeting_and_rejection(self):
        for reply, error in ((b"\x05\x00", False), (b"\x05\xff", True), (b"", True)):
            with socket.socket() as server:
                server.bind(("127.0.0.1", 0))
                server.listen(1)
                server.settimeout(3)
                received = []

                def respond():
                    conn, _ = server.accept()
                    with conn:
                        received.append(conn.recv(3))
                        # Deliberately split the response: TCP may deliver fragments.
                        for byte in reply:
                            conn.sendall(bytes([byte]))

                thread = threading.Thread(target=respond, daemon=True)
                thread.start()
                config = {"mode": "nym", "proxy": f"socks5://127.0.0.1:{server.getsockname()[1]}"}
                if error:
                    with self.assertRaises(nym.NetworkError):
                        nym.check(config)
                else:
                    self.assertIn("SOCKS5 responds", nym.check(config))
                thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertEqual(received, [b"\x05\x01\x00"])

    def test_cli_uses_fixed_arguments_and_reports_missing_install(self):
        with patch.object(nym.shutil, "which", return_value=None), self.assertRaises(nym.NetworkError):
            nym.enable({"mode": "nym"})
        result = types.SimpleNamespace(returncode=0)
        with patch.object(nym.shutil, "which", return_value="/bin/nym-vpnc"), \
                patch.object(nym.subprocess, "run", return_value=result) as run, patch.object(nym, "check", return_value="ready"):
            self.assertEqual(nym.enable({"mode": "nym"}), "ready")
            self.assertEqual(run.call_args.args[0], ["/bin/nym-vpnc", "socks5", "enable", "--socks5-address", "127.0.0.1:1080", "--exit-random"])
            self.assertNotIn("shell", run.call_args.kwargs)


class BrowserRouting(unittest.TestCase):
    def setUp(self):
        import browse
        self.browse = browse
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in (("PROFILE", Path(folder.name) / "profile"), ("LOCK", Path(folder.name) / "run.lock")):
            patcher = patch.object(browse, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_proxy_unavailable_prevents_browser_launch(self):
        with patch.object(nym, "check", side_effect=nym.NetworkError("offline")), \
                patch.object(self.browse, "sync_playwright") as playwright:
            with self.assertRaises(nym.NetworkError), self.browse.session(network={"mode": "nym"}):
                self.fail("browser opened")
            playwright.assert_not_called()

    def test_launch_gets_proxy_and_failure_cleans_up_lock(self):
        manager = MagicMock()
        launch = manager.return_value.__enter__.return_value.chromium.launch_persistent_context
        launch.side_effect = RuntimeError("launch failed")
        with patch.object(nym, "check"), patch.object(self.browse, "sync_playwright", manager):
            with self.assertRaisesRegex(RuntimeError, "launch failed"), self.browse.session(network={"mode": "nym"}):
                pass
        options = launch.call_args.kwargs
        self.assertEqual(options["proxy"]["server"], nym.DEFAULT_PROXY)
        self.assertIn("--disable-quic", options["args"])
        self.assertIn("--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", options["args"])
        self.assertIn("--force-webrtc-ip-handling-policy=disable_non_proxied_udp", options["args"])
        self.assertFalse(self.browse.LOCK.exists())


if __name__ == "__main__":
    unittest.main()
