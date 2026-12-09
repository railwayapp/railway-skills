#!/usr/bin/env python3
"""Support-scope rules the analysis scripts share (run: python3 scripts/test_support_scope.py)."""
import argparse
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dal  # noqa: E402
from dal import (  # noqa: E402
    SUPPORT_SCOPE_DOCS,
    apply_support_scope,
    is_in_scope_command,
    is_official_database_image,
    pick_service_image_by_name,
    resolve_support_scope,
    support_scope_refusal,
)

MANAGED = {"managed": True, "image": "ghcr.io/railwayapp-templates/postgres-ssl:17", "docs": SUPPORT_SCOPE_DOCS}
CUSTOM = {"managed": False, "image": "pgvector/pgvector:pg17", "docs": SUPPORT_SCOPE_DOCS}


class OfficialImage(unittest.TestCase):
    def test_railway_built_and_template_docker_hub_images_are_official(self):
        for image in [
            "ghcr.io/railwayapp-templates/postgres-ssl:17",
            "ghcr.io/railwayapp-templates/postgres-ha/postgres-patroni:17",
            "ghcr.io/railwayapp-templates/mysql-ha/mysql:8.4",
            "ghcr.io/railwayapp-templates/mysql-ha/mysql-wrapper:8.4",
            "ghcr.io/railwayapp-templates/redis-ha/redis-sentinel:8.2",
            "ghcr.io/railwayapp-templates/mongo-ha/mongo:8",
            "GHCR.IO/railwayapp-templates/postgres-ssl@sha256:abc",
            "mysql:9.4", "docker.io/library/mysql:8.4",
            "redis:8.2.1", "bitnami/redis:7.2.5", "railwayapp/redis:8.2.1",
            "mongo:8", "docker.io/library/mongo:7",
        ]:
            self.assertTrue(is_official_database_image(image), image)

    def test_custom_images_and_unknowns_are_not(self):
        for image in [
            "pgvector/pgvector:pg17", "timescale/timescaledb:latest-pg16",
            "postgres:16", "mariadb:11", "valkey/valkey:8",
            "ghcr.io/other-org/mysql:9", "quay.io/railwayapp-templates/postgres-ssl:17",
            "", None,
        ]:
            self.assertFalse(is_official_database_image(image), image)

    def test_other_images_under_railways_org_are_not(self):
        # Published by Railway, not a database template Railway supports as
        # shipped: describe-database refuses them, so the scripts do too.
        for image in [
            "ghcr.io/railwayapp-templates/timescale-postgis-ssl:17",
            "ghcr.io/railwayapp-templates/postgres-duckdb-ssl:17",
            "ghcr.io/railwayapp-templates/postgres:16",
            "ghcr.io/railwayapp-templates/pgbouncer:latest",
            "ghcr.io/railwayapp-templates/postgres-ha/haproxy:3",
            "ghcr.io/railwayapp-templates/postgres-ssl-fork:17",
            "ghcr.io/railwayapp-templates/chatwoot:latest",
            "ghcr.io/railway/postgres:16",
        ]:
            self.assertFalse(is_official_database_image(image), image)


class ScopeFollowsTheServiceReached(unittest.TestCase):
    INSTANCES = [
        {"serviceName": "Postgres", "source": {"image": "ghcr.io/railwayapp-templates/postgres-ssl:17"}},
        {"serviceName": "vectors", "source": {"image": "pgvector/pgvector:pg17"}},
        {"serviceName": "api", "source": {"image": None}},
        {"serviceName": "cache", "source": {"image": "redis:8"}},
        {"serviceName": "Cache", "source": {"image": "valkey/valkey:8"}},
    ]

    def setUp(self):
        self._by_id, self._by_name = dal.fetch_service_image, dal.fetch_service_image_by_name
        self.calls = []
        dal.fetch_service_image = lambda env, sid: self.calls.append(("id", sid)) or ("pgvector/pgvector:pg17", "")
        dal.fetch_service_image_by_name = lambda env, name: (
            self.calls.append(("name", name)) or
            (pick_service_image_by_name(self.INSTANCES, name) if name else (None, "no service named")))

    def tearDown(self):
        dal.fetch_service_image, dal.fetch_service_image_by_name = self._by_id, self._by_name

    def test_name_picks_one_service_exactly_then_ignoring_case(self):
        pick = lambda name: pick_service_image_by_name(self.INSTANCES, name)
        self.assertEqual(pick("vectors"), ("pgvector/pgvector:pg17", ""))
        self.assertEqual(pick("postgres"), ("ghcr.io/railwayapp-templates/postgres-ssl:17", ""))
        self.assertEqual(pick("cache"), ("redis:8", ""))
        self.assertEqual(pick("Cache"), ("valkey/valkey:8", ""))
        self.assertEqual(pick("api"), ("", ""))  # found, built from a repository
        self.assertEqual(pick("CACHE"), (None, "2 services are named 'CACHE'"))
        self.assertEqual(pick("missing"), (None, "no service named 'missing' in the environment"))

    def test_a_repository_build_is_read_and_is_not_official(self):
        scope = resolve_support_scope("env", None, "api")
        self.assertFalse(scope["managed"])
        self.assertIsNone(scope["image"])
        self.assertIn("built from a repository", scope["reason"])

    def test_project_only_link_reads_the_service_named(self):
        self.assertFalse(resolve_support_scope("env", None, "vectors")["managed"])
        self.assertTrue(resolve_support_scope("env", None, "Postgres")["managed"])
        self.assertEqual(self.calls, [("name", "vectors"), ("name", "Postgres")])

    def test_a_service_id_wins_because_ssh_goes_there(self):
        scope = resolve_support_scope("env", "svc-id", "Postgres")
        self.assertEqual(self.calls, [("id", "svc-id")])
        self.assertFalse(scope["managed"])

    def test_unreadable_is_official(self):
        for name in ("missing", "CACHE", None):
            scope = resolve_support_scope("env", None, name)
            self.assertTrue(scope["managed"], name)
            self.assertIsNone(scope["image"])
            self.assertIn("could not be read (", scope["reason"])

    def test_unreadable_is_not_reported_as_an_official_database(self):
        scope = resolve_support_scope("env", None, "missing")
        line = support_scope_refusal("missing", scope)
        self.assertNotIn("is an official Railway database", line)
        self.assertIn("no service named 'missing'", line)
        self.assertIn("could not be read", dal.describe_support_scope(scope))
        official = resolve_support_scope("env", None, "Postgres")
        self.assertIn("'Postgres' is an official Railway database (ghcr.io/", support_scope_refusal("Postgres", official))


class ImageReadUsesTheClisOwnLogin(unittest.TestCase):
    """`railway api` carries the CLI's authentication; railway-api.sh reads only
    `user.token`, which a browser login on a current CLI leaves unset."""

    class Helper:
        def __init__(self, returncode, stdout):
            self.returncode, self.stdout, self.stderr = returncode, stdout, ""

    def setUp(self):
        self._cli, self._run = dal.run_railway_command, dal.subprocess.run
        self.helper_calls = 0

    def tearDown(self):
        dal.run_railway_command, dal.subprocess.run = self._cli, self._run

    def _helper(self, result):
        def run(*args, **kwargs):
            self.helper_calls += 1
            return result
        dal.subprocess.run = run

    def test_the_cli_answers_and_the_helper_is_not_called(self):
        dal.run_railway_command = lambda args, timeout=30: (0, '{"data":{"environment":{"id":"e"}}}', "")
        self._helper(self.Helper(1, '{"error": "No Railway token found. Run: railway login"}'))
        self.assertEqual(dal._railway_api("query", {"id": "e"}), ({"environment": {"id": "e"}}, ""))
        self.assertEqual(self.helper_calls, 0)

    def test_an_older_cli_falls_back_to_the_helper(self):
        dal.run_railway_command = lambda args, timeout=30: (2, "", "error: unrecognized subcommand 'api'")
        self._helper(self.Helper(0, '{"data":{"environment":{"id":"e"}}}'))
        self.assertEqual(dal._railway_api("query", {"id": "e"}), ({"environment": {"id": "e"}}, ""))
        self.assertEqual(self.helper_calls, 1)

    def test_both_failing_says_why(self):
        dal.run_railway_command = lambda args, timeout=30: (
            1, '{"data":null,"errors":[{"message":"Not Authorized"}]}', "Railway API returned 1 GraphQL error(s)")
        self._helper(self.Helper(1, '{"error": "No Railway token found. Run: railway login"}'))
        data, why = dal._railway_api("query", {"id": "e"})
        self.assertIsNone(data)
        self.assertEqual(why, "railway api: Not Authorized; railway-api.sh: No Railway token found. Run: railway login")
        self.assertIn(why, resolve_support_scope("env", "svc-id")["reason"])


class NamedServiceContext(unittest.TestCase):
    """enable-pg-stats.py and pg-extensions.py reach the database by --service."""

    def setUp(self):
        self._status, self._ctx = dal.get_railway_status, dal._ctx
        dal._ctx = dal.RailwayContext()
        dal.get_railway_status = lambda: {"projectId": "p", "environmentId": "linked-env", "serviceId": "linked-app"}

    def tearDown(self):
        dal.get_railway_status, dal._ctx = self._status, self._ctx

    def test_the_linked_service_does_not_replace_the_one_named(self):
        args = argparse.Namespace(project_id=None, environment_id=None, service_id=None)
        self.assertEqual(dal.init_named_service_context(args), "linked-env")
        self.assertIsNone(dal._ctx.service_id)
        self.assertEqual(dal._ctx.ssh_flags(), ["--native"])  # run_ssh_query then adds --service <name>

    def test_explicit_ids_set_the_context(self):
        args = argparse.Namespace(project_id="p1", environment_id="e1", service_id="s1")
        self.assertEqual(dal.init_named_service_context(args), "e1")
        self.assertEqual(dal._ctx.ssh_flags(), ["--native", "--project", "p1", "--environment", "e1", "--service", "s1"])


class CommandAllowlist(unittest.TestCase):
    def test_the_users_domain_stays(self):
        for cmd in [
            "VACUUM ANALYZE \"users\";", "CREATE INDEX CONCURRENTLY ix ON t (a);",
            "DROP INDEX CONCURRENTLY IF EXISTS ix;", "SELECT pg_cancel_backend(42);",
            "SELECT pg_terminate_backend(42);", "ALTER TABLE t SET (autovacuum_vacuum_scale_factor = 0.05);",
            "EXPLAIN (ANALYZE) SELECT 1;", "-- a comment", "OPTIMIZE TABLE t;", "KILL 42;",
            "SCAN 0 COUNT 100", "CONFIG GET maxmemory",
            "db.orders.createIndex({ customerId: 1 })", "db.killOp(42)",
        ]:
            self.assertTrue(is_in_scope_command(cmd), cmd)

    def test_configuration_is_out(self):
        for cmd in [
            "ALTER SYSTEM SET shared_buffers = '1GB';", "ALTER ROLE app SUPERUSER;",
            "SELECT pg_reload_conf();  -- Takes effect immediately",
            "CREATE EXTENSION pg_stat_statements;", "CREATE ROLE reporter;", "SET GLOBAL max_connections = 500;",
            "SET PERSIST innodb_buffer_pool_size = 1073741824;", "CONFIG SET activedefrag yes",
            "db.adminCommand({ setParameter: 1, maxIncomingConnections: 2000 })",
            "railway variable set POSTGRES_SHARED_BUFFERS=1GB", "railway restart --service db --yes",
        ]:
            self.assertFalse(is_in_scope_command(cmd), cmd)


class ApplyScope(unittest.TestCase):
    def test_custom_image_keeps_everything(self):
        recs = [{"priority": "immediate", "issue": "x", "action": "ALTER", "scope": "config",
                 "commands": ["ALTER SYSTEM SET work_mem = '32MB';"]}]
        self.assertEqual(apply_support_scope(recs, CUSTOM), recs)
        self.assertEqual(apply_support_scope(recs, None), recs)

    def test_config_finding_on_a_managed_database_loses_its_remedy(self):
        recs = [{"priority": "immediate", "issue": "work_mem is 4MB", "action": "Increase work_mem to 32MB",
                 "scope": "config", "setting": "work_mem", "in_scope": "Index the ORDER BY columns.",
                 "commands": ["ALTER SYSTEM SET work_mem = '32MB';", "SELECT pg_reload_conf();"],
                 "restart_required": False}]
        [rec] = apply_support_scope(recs, MANAGED)
        self.assertEqual(rec["support_scope"], "outside")
        self.assertEqual(rec["priority"], "info")
        self.assertNotIn("commands", rec)
        self.assertNotIn("restart_required", rec)
        self.assertIn("changing work_mem", rec["action"])
        self.assertIn(SUPPORT_SCOPE_DOCS, rec["action"])
        self.assertIn("Index the ORDER BY columns.", rec["action"])
        self.assertEqual(rec["issue"], "work_mem is 4MB")

    def test_message_style_finding_is_rewritten_from_its_observation(self):
        recs = [{"severity": "critical", "observation": "Buffer pool hit ratio at 90%.",
                 "remedy": "Increase innodb_buffer_pool_size.", "scope": "config",
                 "setting": "innodb_buffer_pool_size", "in_scope": "Add indexes.",
                 "message": "Buffer pool hit ratio at 90%. Increase innodb_buffer_pool_size."}]
        [rec] = apply_support_scope(recs, MANAGED)
        self.assertTrue(rec["message"].startswith("Buffer pool hit ratio at 90%. Outside Railway support scope"))
        self.assertNotIn("Increase innodb_buffer_pool_size", rec["message"])
        self.assertEqual(rec["severity"], "info")

    def test_mixed_commands_keep_only_the_in_scope_ones(self):
        recs = [{"priority": "immediate", "issue": "idle txn", "action": "Terminate it",
                 "commands": ["SELECT pg_terminate_backend(7);  -- Kill this connection",
                              "-- Prevent it next time:",
                              "ALTER SYSTEM SET idle_in_transaction_session_timeout = '5min';",
                              "SELECT pg_reload_conf();  -- Takes effect immediately"]}]
        [rec] = apply_support_scope(recs, MANAGED)
        self.assertEqual(rec["commands"], ["SELECT pg_terminate_backend(7);  -- Kill this connection"])
        self.assertEqual(rec["commands_outside_scope"], 2)
        self.assertEqual(rec["support_scope"], "partial")
        self.assertEqual(rec["priority"], "immediate")

    def test_keep_priority_is_honoured(self):
        recs = [{"priority": "immediate", "issue": "autovacuum off", "action": "turn on",
                 "scope": "config", "setting": "autovacuum", "keep_priority": True,
                 "commands": ["ALTER SYSTEM SET autovacuum = on;"]}]
        [rec] = apply_support_scope(recs, MANAGED)
        self.assertEqual(rec["priority"], "immediate")
        self.assertNotIn("commands", rec)


if __name__ == "__main__":
    unittest.main()
