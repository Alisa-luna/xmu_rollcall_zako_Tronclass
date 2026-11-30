"""Offline regression tests: no network, browser, or real credentials."""
import ast
import getpass
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chd_auth_security import CAS_HOST, COURSE_HOST, require_origin, read_credentials, prompt_credentials, save_credentials, safe_page_url


class AuthSecurityTests(unittest.TestCase):
    def test_trusted_origins(self):
        for url, host in [
            ("https://ids.chd.edu.cn/authserver/login", CAS_HOST),
            ("https://IDS.CHD.EDU.CN:443/authserver/login", CAS_HOST),
            ("https://course-online.chd.edu.cn/user/courses", COURSE_HOST),
        ]:
            require_origin(url, host)

    def test_reject_untrusted_origins(self):
        for url in [
            "http://ids.chd.edu.cn", "https://ids.chd.edu.cn.evil.example",
            "https://evil.example/ids.chd.edu.cn", "https://ids.chd.edu.cn@evil.example",
            "https://evil.example@ids.chd.edu.cn", "https://ids.chd.edu.cn:444",
            "https://ids.chd.edu.cn:bad", "https://[broken", "about:blank",
            "https://course-online.chd.edu.cn", "https://ids.chd.edu.cn.",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                require_origin(url, CAS_HOST)

    def test_environment_precedence_and_no_mixing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"USERNAME": "legacy", "PASSWORD": "old"}))
            self.assertEqual(read_credentials(path, lambda _: None, {
                "CHAOXING_USERNAME": "user", "CHAOXING_PASSWORD": " secret "
            }), ("user", " secret "))
            self.assertEqual(read_credentials(path, lambda _: None, {
                "CHAOXING_USERNAME": "user"
            }), ("", ""))

    def test_legacy_read_only_and_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            original = '{"USERNAME": "legacy", "PASSWORD": "old"}'
            path.write_text(original)
            messages = []
            self.assertEqual(read_credentials(path, messages.append, {}), ("legacy", "old"))
            self.assertTrue(messages)
            self.assertNotIn("old", " ".join(messages))
            self.assertEqual(path.read_text(), original)

    def test_invalid_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for content in ["{", "[]", '{"USERNAME": 123, "PASSWORD": []}']:
                path.write_text(content)
                self.assertEqual(read_credentials(path, lambda _: None, {}), ("", ""))

    def test_hidden_password_and_no_echo_fallback(self):
        with patch("builtins.input", return_value="user"), patch(
            "chd_auth_security.getpass.getpass", return_value=" secret "
        ):
            self.assertEqual(prompt_credentials(), ("user", " secret "))
        import warnings
        def unsupported(_):
            warnings.warn("no secure terminal", getpass.GetPassWarning)
            self.fail("must not reach echo fallback")
        with patch("builtins.input", return_value="user"), patch(
            "chd_auth_security.getpass.getpass", side_effect=unsupported
        ), self.assertRaises(getpass.GetPassWarning):
            prompt_credentials()

    def test_save_and_read_keyring(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"USERNAME": "legacy", "PASSWORD": "old", "other": 1}')
            backend = Mock()
            backend.get_password.return_value = "new secret"
            with patch("chd_auth_security.secure_keyring", return_value=backend):
                save_credentials(path, "user", "new secret")
                self.assertEqual(read_credentials(path, lambda _: None, {}), ("user", "new secret"))
            backend.set_password.assert_called_once_with("zako_CHD", "user", "new secret")
            self.assertEqual(json.loads(path.read_text()), {"USERNAME": "user", "other": 1})

    def test_keyring_failure_does_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            with patch("chd_auth_security.secure_keyring", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    save_credentials(path, "user", "secret")
            self.assertFalse(path.exists())

    def test_safe_page_url(self):
        self.assertEqual(safe_page_url("https://ids.chd.edu.cn/login?ticket=secret"), "https://ids.chd.edu.cn")
        self.assertEqual(safe_page_url("https://evil.example/?secret"), "[非预期页面]")

    def test_login_integration_source(self):
        source = Path(__file__).with_name("zako_CHD.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        login = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == "login_and_get_cookie")
        code = ast.get_source_segment(source, login)
        self.assertNotIn("--ignore-certificate-errors", code)
        self.assertNotIn("--no-sandbox", code)
        self.assertIn("options.accept_insecure_certs = False", code)
        self.assertIn("require_origin(driver.current_url, CAS_HOST)\n            password_field.send_keys(password)", code)
        self.assertIn("require_origin(driver.current_url, COURSE_HOST)\n        cookies = driver.get_cookies()", code)
        self.assertNotIn("json.dump(", code)


if __name__ == "__main__":
    unittest.main()
