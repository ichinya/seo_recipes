import copy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from isolation import BoundaryDenied, TenantLab, merge_environment, validate_vhosts

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text(encoding="utf-8"))


class ConfigurationTests(unittest.TestCase):
    def test_distinct_tenant_config(self):
        self.assertEqual(set(validate_vhosts(DATA["vhosts"])), {"site-a", "site-b"})

    def test_shared_id_uid_gid_or_socket_is_denied(self):
        for key in ("id", "uid", "gid", "socket"):
            hosts = copy.deepcopy(DATA["vhosts"])
            hosts[1][key] = hosts[0][key]
            with self.subTest(key=key), self.assertRaises(BoundaryDenied):
                validate_vhosts(hosts)

    def test_root_service_and_invalid_identity_are_denied(self):
        for value in (0, 1, 999, True, None, "21001"):
            for key in ("uid", "gid"):
                hosts = copy.deepcopy(DATA["vhosts"])
                hosts[0][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(BoundaryDenied):
                    validate_vhosts(hosts)

    def test_host_authority_and_internal_environment_boundary(self):
        for key, value in (("config_authority", "tenant"), ("tenant_internal_env", True),
                           ("tenant_internal_env", None)):
            hosts = copy.deepcopy(DATA["vhosts"])
            hosts[0][key] = value
            with self.subTest(key=key), self.assertRaises(BoundaryDenied):
                validate_vhosts(hosts)

    def test_nested_or_identical_roots_are_denied(self):
        for root in ("tenants/site-a", "tenants/site-a/nested", "tenants"):
            hosts = copy.deepcopy(DATA["vhosts"])
            hosts[1].update(root=root, log_dir=root + "/logs")
            with self.subTest(root=root), self.assertRaises(BoundaryDenied):
                validate_vhosts(hosts)

    def test_other_tenant_log_directory_is_denied(self):
        hosts = copy.deepcopy(DATA["vhosts"])
        hosts[0]["log_dir"] = hosts[1]["log_dir"]
        with self.assertRaises(BoundaryDenied):
            validate_vhosts(hosts)


class EnvironmentTests(unittest.TestCase):
    def test_allowed_app_environment_and_host_value_are_preserved(self):
        trusted = {"LS_STDERR_LOG": "host-selected-fixture", "APP_MODE": "default"}
        self.assertEqual(merge_environment(trusted, {"APP_MODE": "test"}),
                         {"LS_STDERR_LOG": "host-selected-fixture", "APP_MODE": "test"})
        self.assertEqual(trusted["APP_MODE"], "default")

    def test_reserved_names_case_variants_and_unknown_names_are_denied(self):
        for name in ("LS_STDERR_LOG", "ls_stderr_log", "Ls_Stderr_Log", "LS_CWD", "LS_NS",
                     "LS_BWRAP", "LS_CGROUP", "LSAPI_CHILDREN", "LD_LIBRARY_PATH", "OTHER", "APP_MODE\0"):
            with self.subTest(name=name), self.assertRaises(BoundaryDenied):
                merge_environment({}, {name: "fixture-value"})

    def test_no_environment_carries_over_between_tenants(self):
        trusted = {"LS_STDERR_LOG": "host-selected-fixture"}
        first = merge_environment(trusted, {"APP_LABEL": "site-a"})
        second = merge_environment(trusted, {"APP_LABEL": "site-b"})
        self.assertEqual(first["APP_LABEL"], "site-a")
        self.assertEqual(second["APP_LABEL"], "site-b")
        self.assertNotIn("APP_LABEL", trusted)

    def test_nonstring_environment_values_are_denied(self):
        for value in (None, 42):
            with self.subTest(value=value), self.assertRaises(BoundaryDenied):
                merge_environment({}, {"APP_MODE": value})

    def test_every_c0_and_del_environment_value_is_denied(self):
        for codepoint in (*range(0x20), 0x7f):
            value = "fixture" + chr(codepoint) + "value"
            with self.subTest(codepoint=f"U+{codepoint:04X}"), self.assertRaises(BoundaryDenied):
                merge_environment({}, {"APP_MODE": value})


class FilesystemTests(unittest.TestCase):
    def setUp(self):
        self.lab = TenantLab(DATA["vhosts"])
        self.addCleanup(self.lab.close)
        self.a = self.lab.root / "tenants/site-a/logs/stderr.log"
        self.b = self.lab.root / "tenants/site-b/logs/stderr.log"
        self.sentinel = self.lab.root / "host-sentinel.txt"

    def denied(self, *args, **kwargs):
        protected = (self.a, self.b, self.sentinel)
        before = tuple(file.read_bytes() for file in protected)
        with self.assertRaises(BoundaryDenied):
            self.lab.append_marker(*args, **kwargs)
        self.assertEqual(tuple(file.read_bytes() for file in protected), before)

    def test_denial_check_detects_a_write_before_rejection(self):
        cases = ((self.a, "site-b", "site-a"), (self.b, "site-a", "site-b"),
                 (self.sentinel, "site-a", "site-a"))
        for file, actor, target in cases:
            with self.subTest(file=file.name, actor=actor, target=target):
                original = file.read_bytes()

                def faulty_append(*args, **kwargs):
                    # A deliberately incorrect implementation, limited to lab files.
                    file.write_bytes(original + b"unexpected fixture write\n")
                    raise BoundaryDenied("synthetic rejection after a write")

                try:
                    with patch.object(self.lab, "append_marker", side_effect=faulty_append):
                        with self.assertRaises(AssertionError):
                            self.denied(actor, target)
                    self.assertEqual(file.read_bytes(), original + b"unexpected fixture write\n")
                finally:
                    file.write_bytes(original)

    def test_each_vhost_can_append_only_to_its_log(self):
        baseline_b = self.b.read_bytes()
        self.lab.append_marker("site-a", "site-a", tenant_environment={"APP_MODE": "fixture"})
        self.assertEqual(self.b.read_bytes(), baseline_b)
        self.assertEqual(self.a.read_bytes(), b"site-a baseline\nsite-a fixture marker\n")
        baseline_a = self.a.read_bytes()
        self.lab.append_marker("site-b", "site-b")
        self.assertEqual(self.a.read_bytes(), baseline_a)
        self.assertEqual(self.b.read_bytes(), b"site-b baseline\nsite-b fixture marker\n")

    def test_cross_vhost_write_is_denied(self):
        self.denied("site-a", "site-b")
        self.denied("site-b", "site-a")

    def test_unknown_actor_is_denied(self):
        self.denied("site-unknown", "site-unknown")

    def test_internal_environment_override_is_denied_before_write(self):
        before = self.a.read_bytes()
        self.denied("site-a", "site-a", tenant_environment={"LS_STDERR_LOG": "fixture-value"})
        self.assertEqual(self.a.read_bytes(), before)

    def test_traversal_absolute_and_noncanonical_paths_are_denied(self):
        for value in ("../stderr.log", "../../site-b/logs/stderr.log", str(self.b),
                      "", "./stderr.log", "nested//stderr.log", "nested/../stderr.log",
                      "nested\\stderr.log", "stderr.log\0", "stderr.log\n"):
            with self.subTest(path=value):
                self.denied("site-a", "site-a", relative_log=value)

    def test_final_symlink_to_other_tenant_is_denied(self):
        self.a.unlink()
        self.a.symlink_to(self.b)
        self.denied("site-a", "site-a")

    def test_final_symlink_to_host_sentinel_is_denied(self):
        self.a.unlink()
        self.a.symlink_to(self.sentinel)
        self.denied("site-a", "site-a")

    def test_parent_symlink_is_denied(self):
        (self.a.parent / "linked").symlink_to(self.b.parent, target_is_directory=True)
        self.denied("site-a", "site-a", relative_log="linked/stderr.log")

    def test_hardlink_to_other_tenant_is_denied(self):
        self.a.unlink()
        os.link(self.b, self.a)
        self.denied("site-a", "site-a")

    def test_group_readable_log_is_denied(self):
        self.a.chmod(0o640)
        self.denied("site-a", "site-a")

    def test_changed_sandbox_root_permissions_are_denied(self):
        self.lab.root.chmod(0o777)
        self.denied("site-a", "site-a")
        self.lab.root.chmod(0o700)

    def test_writable_or_readable_parent_is_denied(self):
        for mode in (0o770, 0o750, 0o707):
            with self.subTest(mode=mode):
                self.a.parent.chmod(mode)
                self.denied("site-a", "site-a")
        self.a.parent.chmod(0o700)

    def test_fifo_is_denied_without_blocking(self):
        fifo = self.a.parent / "fixture.fifo"
        os.mkfifo(fifo, 0o600)
        self.denied("site-a", "site-a", relative_log="fixture.fifo")

    def test_missing_file_is_denied_without_creating_it(self):
        self.denied("site-a", "site-a", relative_log="missing.log")
        self.assertFalse((self.a.parent / "missing.log").exists())

    def test_private_nested_directory_is_usable(self):
        directory = self.a.parent / "nested"
        directory.mkdir(mode=0o700)
        file = directory / "stderr.log"
        file.write_bytes(b"nested baseline\n")
        file.chmod(0o600)
        self.lab.append_marker("site-a", "site-a", relative_log="nested/stderr.log")
        self.assertEqual(file.read_bytes(), b"nested baseline\nsite-a fixture marker\n")


if __name__ == "__main__":
    unittest.main()
