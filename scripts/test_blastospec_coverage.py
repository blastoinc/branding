"""Tests for blastospec_coverage.py. Run: python3 scripts/test_blastospec_coverage.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
import blastospec_coverage as coverage

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "blastospec_coverage.py"


def found(source):
    return {(method + " " + path).strip() for method, path in coverage.blasto_routes(source)}


class BlastoRoutes(unittest.TestCase):
    def test_absolute_routes(self):
        cases = {
            '@GET("/reports")': "GET /reports",
            '@post("/api/reports")': "POST /api/reports",
            'if (action === "PUT /api/reports") {}': "PUT /api/reports",
            'if (action === "GET /device") {}': "GET /device",
            'if (path == "/api/reports") {}': "/api/reports",
            'if (path === "/reports") {}': "/reports",
            'if (url.pathname === "/reports") {}': "/reports",
            'return `/icons/${name}.svg` === path;': "/icons/${name}.svg",
            'const paths = ["/api/reports"];': "/api/reports",
        }
        for source, route in cases.items():
            with self.subTest(source):
                self.assertIn(route, found(source))

    def test_match_arms(self):
        source = 'match (path) { "/api/a" => one(), "/b" | "/c" => two(), _ => none() }'
        self.assertEqual(found(source), {"/api/a", "/b", "/c"})

    def test_parenthesized_absolute_path_is_the_same_as_a_bare_one(self):
        checks = [
            "if (path === TEXT) {}", "if (TEXT === path) {}", "if (path == TEXT) {}", "if (TEXT == path) {}",
            "if (url.pathname === TEXT) {}", "if (TEXT === url.pathname) {}", "if ((path === TEXT)) {}", "if (!(TEXT === path)) {}",
            "if (ready && TEXT === path || done) {}", "list.push(path === TEXT);", "list.push(TEXT === path);",
            "const hit = () => TEXT === path;", "function hit() { return TEXT === path; }", "function hit() { return path === TEXT; }",
            "match (path) { TEXT => one(), _ => none() }", "match (path) { _ => none(), TEXT => one() }",
        ]
        for check in checks:
            for text in ['"/reports"', '("/reports")', "('/reports')", '( "/reports" )', '(("/reports"))', '( ( "/reports" ) )',
                         '(\n"/reports"\n)', '(/* first */ "/reports")']:
                with self.subTest(check, text=text):
                    self.assertEqual(found(check.replace("TEXT", text)), {"/reports"})
        for arm in ['("/b") | "/c"', '"/b" | ("/c")', '("/b") | ("/c")', '(("/b")) | ( "/c" )']:
            with self.subTest(arm):
                self.assertEqual(found(f'match (path) {{ ("/a") => one(), {arm} => two(), _ => none() }}'), {"/a", "/b", "/c"})
        # No space is needed after a keyword, and what is not a route without parentheses is not one with them.
        self.assertEqual(found('function hit() { return("/reports") === path; }'), {"/reports"})
        for check in ['path === ("/")', '("/") === path', 'path !== ("/reports")', 'name === ("/reports")', '("/reports") === name']:
            with self.subTest(check):
                self.assertEqual(found(f"if ({check}) {{}}"), set())

    def test_absolute_path_in_a_call_or_expression_is_not_compared(self):
        for check in ['clean("/reports") === path', 'clean ("/reports") === path', 'clean(("/reports")) === path',
                      'pick<string>("/reports") === path', 'list[0]("/reports") === path', '(base + "/reports") === path',
                      'path === ("/reports" + id)', 'path === (("/reports") + id)']:
            with self.subTest(check):
                self.assertEqual(found(f"if ({check}) {{}}"), set())
        # The default of a parameter is not the pattern of a match arm.
        self.assertEqual(found('const open = (target = "/reports") => go(target);'), set())

    def test_prefixes(self):
        source = '''
            if (path.startsWith("/api/v1/files/")) {}
            if (action.startsWith("POST /api/totp/")) {}
            const file = action.stripPrefix("GET packages/");
            if (value.startsWith("https://") || value.startsWith("bearer ")) {}
        '''
        self.assertEqual(found(source), {"/api/v1/files/*", "POST /api/totp/*", "GET packages/*"})

    def test_relative_tables(self):
        self.assertEqual(found('if (key === "POST audit/:id/undo") {}'), {"POST audit/:id/undo"})
        self.assertEqual(found('if (rest === "invites/redeem" || rest === "") {}'), {"invites/redeem"})
        self.assertEqual(found('const row = record(rest.stripPrefix("billing/"), "products deals", "none");'), {"billing/products", "billing/deals"})
        self.assertEqual(found('const part = record(rest, "tenants", "extend status");'), {"tenants", "tenants/{}/extend", "tenants/{}/status"})
        self.assertEqual(found('const row = record(rest.stripPrefix("billing/"), "products deals", "refund");'),
                         {"billing/products", "billing/deals", "billing/products|deals/{}/refund"})

    def test_comments_and_assertions_are_not_routes(self):
        source = '''
            /// Answers "GET /api/comment".
            /* path === "/api/block" */
            const link = "https://example.test"; if (path === "/api/real") {}
test(command("route.resolve", ["GET", "/api/absent; still a string"]) ===
    "missing /api/absent");
test(route("GET /api/absent") === "missing");
if (path === "/api/after") {}
        '''
        self.assertEqual(found(source), {"/api/real", "/api/after"})

    def test_indented_top_level_assertions_are_not_routes(self):
        for indent in ["", "    ", "\t", " \t "]:
            with self.subTest(indent):
                source = indent + 'test(route("GET /api/absent") === "missing");\n' + indent + 'if (path === "/api/after") {}'
                self.assertEqual(found(source), {"/api/after"})
                source = 'function one() { return "}"; }\n' + indent + 'test(route("GET /api/absent; {") ===\n  "missing");'
                self.assertEqual(found(source), set())
        # A call in a block is not a top-level assertion, and neither is the text of a string.
        self.assertEqual(found('function one() {\n    test(path === "/api/real");\n}'), {"/api/real"})
        self.assertEqual(found('const help = `\n  test(`; if (path === "/api/real") {}'), {"/api/real"})

    def test_prefix_variables_are_not_routes(self):
        cases = {
            'const base = "/api/a/"; const rest = path.stripPrefix(base); if (rest === "one") {}': {"/api/a/*", "one"},
            'const base: string = "/api/a/"; if (path.startsWith(base)) { const rest = path.stripPrefix(base); }': {"/api/a/*"},
            'const base = "GET /api/a/"; if (action.startsWith(base)) {}': {"GET /api/a/*"},
            'const base = `/api/a/${id}/`; if (path.startsWith(base)) {}': {"/api/a/${id}/*"},
            'const base = "/api/a/"; const rest = path.stripPrefix(base); if (path === base + "one") {}': {"/api/a/*"},
            # The variable names an endpoint as well.
            'const base = "/api/a"; if (path === base || path.startsWith(base)) {}': {"/api/a", "/api/a*"},
            'const base = "/api/a"; if (base === path || path.startsWith(base)) {}': {"/api/a", "/api/a*"},
            'const base = "/api/a"; if ([base, other].includes(path) || path.startsWith(base)) {}': {"/api/a", "/api/a*"},
            # Another variable of the same name is not the prefix.
            '''function one() { const base = "/api/a/"; return path.stripPrefix(base); }
               function two() { const base = "/api/b"; return path === base; }''': {"/api/a/*", "/api/b"},
            'const base = "/api/a/"; const other = "/api/b"; const rest = path.stripPrefix(base);': {"/api/a/*", "/api/b"},
        }
        for source, routes in cases.items():
            with self.subTest(source):
                self.assertEqual(found(source), routes)

    def test_code_routes_skips_commented_out_routes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "routes.blasto").write_text('''
// path === "/api/retired"
// if (action === "GET /api/retired-action") {}
/* if (url.pathname === "/api/retired-block") {}
   "POST /api/retired-table" */
if (path === "/api/live") {} // path === "/api/retired-trailing"
if (action === "GET /api/items/:id") {}
''', encoding="utf-8")
            self.assertEqual(coverage.code_routes(root), {"/api/live": "routes.blasto", "GET /api/items/{}": "routes.blasto"})

    def test_code_routes_normalizes_interpolated_prefixes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "routes.blasto").write_text('''
if (path.startsWith(`/api/items/${id}/`)) {}
if (path.startsWith("/api/orders/$order.id/lines/")) {}
if (action.startsWith(`POST /api/users/${user.id}/keys/`)) {}
if (path.startsWith("/api/files/")) {}
''', encoding="utf-8")
            self.assertEqual(set(coverage.code_routes(root)), {
                "/api/items/{}/*", "/api/orders/{}/lines/*", "POST /api/users/{}/keys/*", "/api/files/*"})


class Enforcement(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.write("CLAUDE.md", "Read spec/service.blastospec.")
        self.write("AGENTS.md", "Read spec/service.blastospec.")
        self.write(coverage.SETTINGS_FILE, (REPO / coverage.SETTINGS_FILE).read_text(encoding="utf-8"))
        self.spec("/api/listed")

    def write(self, name, text):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def spec(self, *paths):
        self.write("spec/service.blastospec", json.dumps({"endpoints": [{"method": "GET", "path": p} for p in paths]}))

    def check(self, **variables):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLASTOSPEC_") and k != "GITHUB_ACTIONS"}
        done = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root)], env={**env, **variables}, capture_output=True, text=True)
        return done.returncode, done.stdout

    def test_repository_requires_coverage_and_spec(self):
        level = json.loads((REPO / coverage.SETTINGS_FILE).read_text(encoding="utf-8"))
        self.assertEqual((level["coverage_check"], level["require_spec"]), ("required", "required"))

    def test_listed_route_passes(self):
        self.write("blasto/routes.blasto", 'if (action === "GET /api/listed") {}')
        # The workflow passes unset repository variables as empty strings.
        self.assertEqual(self.check(BLASTOSPEC_COVERAGE_CHECK="", BLASTOSPEC_REQUIRE_SPEC="")[0], 0)

    def test_unlisted_routes_fail(self):
        for source in ['if (action === "GET /api/extra") {}', 'if (action === "GET /extra") {}', 'if (path.startsWith("/api/extra/")) {}',
                       'const part = record(rest, "extra", "none");']:
            with self.subTest(source):
                self.write("blasto/routes.blasto", source)
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn("extra", output)
                self.assertIn("(blasto/routes.blasto) is not listed", output)

    def test_unlisted_command_fails(self):
        self.write("blasto/help.blasto", "const help = `\n  blasto extra\n`;")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("CLI command 'blasto extra'", output)

    def test_commented_out_routes_and_commands_pass(self):
        self.write("blasto/routes.blasto", '// path === "/api/retired"\n/*\n  blasto retired\n*/\nif (path === "/api/listed") {}')
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.assertNotIn("retired", output)

    def test_relative_route_needs_an_entry_under_a_mount(self):
        self.write("blasto/routes.blasto", 'if (path.startsWith("/api/admin/trust/")) {}')
        self.write("blasto/trust.blasto", 'if (key === "GET usage") {}')
        # The same path on a consumed service is not an entry for this one.
        self.spec("/api/admin/trust/audit", "/api/trust/usage")
        self.assertEqual(self.check()[0], 1)
        self.spec("/api/admin/trust/usage")
        self.assertEqual(self.check()[0], 0)

    def test_methodless_relative_route_needs_an_entry_under_a_mount(self):
        self.write("blasto/routes.blasto", 'if (path.startsWith("/api/admin/trust/")) {}')
        self.write("blasto/trust.blasto", 'if (rest === "invites/redeem") {}')
        # The audit entry covers the prefix. The same suffix under another path does not cover the route.
        self.spec("/api/admin/trust/audit", "/api/other/invites/redeem")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("invites/redeem (blasto/trust.blasto) is not listed", output)
        self.spec("/api/admin/trust/audit", "/api/admin/trust/invites/redeem")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_record_routes_need_entries_under_a_mount(self):
        self.write("blasto/routes.blasto", '''
            const rest = path.stripPrefix("/api/admin/");
            const part = record(rest, "tenants", "extend");
            const row = record(rest.stripPrefix("billing/"), "deals", "none");
        ''')
        tenants, extend, deals = "/api/admin/tenants", "/api/admin/tenants/{id}/extend", "/api/admin/billing/deals"
        self.spec(tenants, extend, deals)
        code, output = self.check()
        self.assertEqual(code, 0, output)
        for paths, route in [((tenants, "/api/other/tenants/{id}/extend", deals), "tenants/{}/extend"),
                             ((tenants, extend, "/api/other/billing/deals"), "billing/deals"),
                             ((tenants, extend, "/api/admin/deals"), "billing/deals"),
                             (("/api/other/tenants", extend, deals), "tenants")]:
            with self.subTest(paths):
                self.spec(*paths)
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn(f"error: {route} (blasto/routes.blasto) is not listed", output)

    def test_record_action_needs_an_entry_under_its_own_group(self):
        mount = 'const rest = path.stripPrefix("/api/admin/");\n'
        self.write("blasto/routes.blasto", mount + 'const row = record(rest.stripPrefix("billing/"), "deals", "refund");')
        deals = "/api/admin/billing/deals"
        # The same action under another group, or without the inner prefix, does not cover it.
        for other in ["/api/admin/tenants/{id}/refund", "/api/admin/deals/{id}/refund"]:
            with self.subTest(other):
                self.spec(deals, other)
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn("error: billing/deals/{}/refund (blasto/routes.blasto) is not listed", output)
        self.spec(deals, deals + "/{id}/refund")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_record_action_needs_an_entry_under_one_of_its_groups(self):
        self.write("blasto/routes.blasto", '''
            const rest = path.stripPrefix("/api/admin/");
            const part = record(rest, "tenants licenses", "extend");
        ''')
        groups = ["/api/admin/tenants", "/api/admin/licenses"]
        self.spec(*groups, "/api/admin/licenses/{id}/extend")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec(*groups, "/api/admin/codes/{id}/extend")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: tenants|licenses/{}/extend (blasto/routes.blasto) is not listed", output)

    def test_interpolated_prefix_matches_a_documented_parameter(self):
        self.write("blasto/routes.blasto", "if (path.startsWith(`/api/items/${id}/`)) {}")
        self.spec("/api/items/{id}/download")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        # The trailing slash stays, so the item itself is not an entry under the prefix.
        self.spec("/api/items/{id}")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("/api/items/{}/* (blasto/routes.blasto) is not listed", output)

    def test_method_qualified_prefix_is_a_mount(self):
        self.write("blasto/routes.blasto", 'if (action.startsWith("GET /api/admin/trust/")) {}')
        self.write("blasto/trust.blasto", 'if (key === "GET usage") {}')
        self.spec("/api/admin/trust/usage")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec("/api/admin/trust/audit", "/api/trust/usage")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("GET usage (blasto/trust.blasto) is not listed", output)

    def test_method_route_that_starts_with_a_parameter_follows_its_mount(self):
        self.write("blasto/routes.blasto", 'if (path.startsWith("/api/audit/")) {}')
        self.write("blasto/audit.blasto", 'if (key === "POST :id/undo") {}')
        self.spec("/api/audit/{id}/undo")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec("/api/audit/other/{id}/undo")
        self.assertEqual(self.check()[0], 1)

    def test_relative_route_needs_an_entry_under_its_own_mount(self):
        self.write("blasto/routes.blasto", '''
            const rest = path.stripPrefix("/api/admin/trust/");
            if (rest === "invites/redeem") {}
            if (path.startsWith("/api/billing/")) {}
        ''')
        # The billing entry has the same suffix, but the route is stripped from the trust prefix.
        self.spec("/api/admin/trust/audit", "/api/billing/invites/redeem")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: invites/redeem (blasto/routes.blasto) is not listed in the BlastoSpec under /api/admin/trust/.", output)
        self.spec("/api/admin/trust/audit", "/api/billing/invites/redeem", "/api/admin/trust/invites/redeem")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def mounted(self, *sources):
        """The relative routes of sources a.blasto, b.blasto and so on, next to a file with two other mounts."""
        self.write("blasto/mounts.blasto", 'if (path.startsWith("/api/x/") || path.startsWith("/api/y/")) {}')
        for name, source in zip("abc", sources):
            self.write(f"blasto/{name}.blasto", source)
        return set(coverage.relative_routes(self.root, {"/api/x/", "/api/y/"}))

    def test_relative_route_follows_the_variable_it_is_compared_with(self):
        a, b = "/api/a/", "/api/b/"
        cases = {
            # Each function and block has its own rest.
            '''function one(path: string) { const rest = path.stripPrefix("/api/a/"); return rest === "one"; }
               function two(path: string) { const rest = path.stripPrefix("/api/b/"); return rest === "two"; }''': {("one", a), ("two", b)},
            '''if (first) { const rest = path.stripPrefix("/api/a/"); if (rest === "one") {} }
               else { const rest = path.stripPrefix("/api/b/"); if (rest === "two") {} }''': {("one", a), ("two", b)},
            # Either prefix can be the one that was removed, so both routes exist.
            'const rest = v1 ? path.stripPrefix("/api/a/") : path.stripPrefix("/api/b/"); if (rest === "one") {}': {("one", a), ("one", b)},
            'let rest = path.stripPrefix("/api/a/"); if (v1) { rest = path.stripPrefix("/api/b/"); } if (rest === "one") {}':
                {("one", a), ("one", b)},
            'let rest = path.stripPrefix("/api/a/"); rest = path.stripPrefix("/api/b/"); if (rest === "one") {}': {("one", b)},
            # A prefix in a variable, and a prefix that is removed in two steps.
            'const base = "/api/a/"; const rest = path.stripPrefix(base); if (rest === "one") {}': {("one", a)},
            'const below = path.stripPrefix("/api/a/"); const rest = below.stripPrefix("in/"); if (rest === "one") {}': {("one", a + "in/")},
            'const rest = path.stripPrefix(`/api/a/${id}/`); if (rest === "one") {}': {("one", a + "{}/")},
            'const rest = path.stripPrefix("/api/a/"); const row = record(rest.stripPrefix("in/"), "deals", "none");': {("in/deals", a)},
            # Method tables, compared one by one, in a list or in a match.
            'const key = method + " " + path.stripPrefix("/api/a/"); if (key === "GET one") {}': {("GET one", a)},
            'const rest = path.stripPrefix("/api/a/"); const known = ["GET one", "GET two"].includes(`${method} ${rest}`);':
                {("GET one", a), ("GET two", a)},
            'const key = method + " " + path.stripPrefix("/api/a/"); match (key) { "GET one" => one(), _ => none() }': {("GET one", a)},
        }
        for source, routes in cases.items():
            with self.subTest(source):
                self.assertEqual(self.mounted(source), routes)

    def test_relative_route_ignores_assignments_in_other_branches(self):
        a, b = "/api/a/", "/api/b/"
        start = 'let rest = path.stripPrefix("/api/a/"); '
        other = 'rest = path.stripPrefix("/api/b/");'
        check = 'if (rest === "one") {}'
        cases = {
            "if (v1) { OTHER } else { CHECK }": {a},
            "if (v1) { OTHER } else if (v2) { CHECK }": {a},
            'if (v1) { OTHER } else if (rest === "one") {}': {a},
            "if (v1) { OTHER } else if (v2) { log(); } else { CHECK }": {a},
            "if (v1) { log(); } else if (v2) { OTHER } else { CHECK }": {a},
            "if (v1) { if (v2) { OTHER } } else { if (v3) { CHECK } }": {a},
            "if (v1) OTHER else { CHECK }": {a},
            'match (kind) { "x" => { OTHER }, _ => { CHECK } }': {a},
            # These can run one after the other.
            "if (v1) { OTHER } CHECK": {a, b},
            "if (v1) { OTHER } else { log(); } CHECK": {a, b},
            "if (v1) { OTHER } if (v2) { log(); } else { CHECK }": {a, b},
            "if (v1) { if (v2) { OTHER } else { log(); } CHECK }": {a, b},
            "if (v1) { log(); } else { if (v2) { OTHER } CHECK }": {a, b},
            'match (kind) { "x" => { if (v1) { OTHER } CHECK }, _ => none() }': {a, b},
            # An earlier pass through a loop can have taken the other branch, unless each pass starts over.
            "for (const item of items) { if (v1) { OTHER } else { CHECK } }": {a, b},
            "while (more()) { if (v1) { OTHER } else { CHECK } }": {a, b},
            "items.forEach((item) => { if (v1) { OTHER } else { CHECK } });": {a, b},
            'for (const item of items) { rest = path.stripPrefix("/api/a/"); if (v1) { OTHER } else { CHECK } }': {a},
        }
        for source, mounts in cases.items():
            with self.subTest(source):
                source = start + source.replace("OTHER", other).replace("CHECK", check)
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})

    def test_relative_route_keeps_the_mount_from_before_an_unbraced_condition(self):
        a, b, c = "/api/a/", "/api/b/", "/api/c/"
        start = 'let rest = path.stripPrefix("/api/a/"); '
        other = 'rest = path.stripPrefix("/api/b/")'
        check = 'if (rest === "one") {}'
        cases = {
            "if (v1) OTHER; CHECK": {a, b},
            "if (v1)\n  OTHER;\nCHECK": {a, b},
            "if (known(v1) && (v2 || v3)) OTHER; CHECK": {a, b},
            "if (items.some((item) => { return item.v1; })) OTHER; CHECK": {a, b},
            "if (v1) if (v2) OTHER; CHECK": {a, b},
            "if (v1) log(); else OTHER; CHECK": {a, b},
            "if (v1) { log(); } else OTHER; CHECK": {a, b},
            "if (v1) log(); else if (v2) OTHER; CHECK": {a, b},
            'if (v1) OTHER; else rest = path.stripPrefix("/api/c/"); CHECK': {a, b, c},
            "for (const item of items) OTHER; CHECK": {a, b},
            "for (let i = 0; i < 3; i += 1) OTHER; CHECK": {a, b},
            "while (more()) OTHER; CHECK": {a, b},
            "v1 && (OTHER); CHECK": {a, b},
            "v1 ? (OTHER) : log(); CHECK": {a, b},
            "items.forEach((item) => (OTHER)); CHECK": {a, b},
            # The other branch still does not see it.
            "if (v1) OTHER; else CHECK": {a},
            # These always run, so the earlier mount is gone.
            "if (v1) log(); OTHER; CHECK": {b},
            "if (v1) { log(); } OTHER; CHECK": {b},
            "if (v1) OTHER; OTHER; CHECK": {b},
            "if (v1) { OTHER; CHECK }": {b},
            "if ((OTHER) !== path) log(); CHECK": {b},
            "const kind = v1 ? 1 : 2; OTHER; CHECK": {b},
            "kind = v1 ? 1 : 2, OTHER; CHECK": {b},
            "do OTHER; while (more()); CHECK": {b},
        }
        for source, mounts in cases.items():
            with self.subTest(source):
                source = start + source.replace("OTHER", other).replace("CHECK", check)
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})
        # The earlier mount can also come from the callers of the function.
        self.assertEqual(self.mounted('''function trust(rest: string) { if (v1) rest = path.stripPrefix("/api/b/"); return rest === "one"; }
            trust(path.stripPrefix("/api/a/"));'''), {("one", a), ("one", b)})

    def test_unbraced_condition_needs_an_entry_under_both_mounts(self):
        self.write("blasto/routes.blasto", '''
            let rest = path.stripPrefix("/api/a/");
            if (v1) rest = path.stripPrefix("/api/b/");
            if (rest === "one") {}
        ''')
        self.spec("/api/a/one", "/api/b/one")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        for listed, missing in [("a", "b"), ("b", "a")]:
            with self.subTest(missing):
                self.spec(f"/api/{listed}/one", f"/api/{missing}/audit")
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn(f"error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/{missing}/.", output)

    def test_relative_comparison_in_any_form_needs_an_entry(self):
        start = 'const NAME = path.stripPrefix("/api/a/"); '
        cases = [
            start.replace("NAME", "rest") + 'if ("one" === rest) {}',
            start.replace("NAME", "tail") + 'if (tail === "one") {}',
            start.replace("NAME", "tail") + 'if ("one" === tail) {}',
            start.replace("NAME", "tail") + "if (tail == 'one') {}",
            start.replace("NAME", "tail") + 'if (tail !== "one") {}',
            start.replace("NAME", "tail") + 'if ((tail.trim()) === "one") {}',
            start.replace("NAME", "tail") + 'if (["one"].includes(tail)) {}',
            start.replace("NAME", "tail") + 'match (tail) { "one" => send("hello"), _ => none() }',
            start.replace("NAME", "tail") + 'const below = tail; if (below === "one") {}',
            'if (path.stripPrefix("/api/a/") === "one") {}',
            'if ("one" === path.stripPrefix("/api/a/")) {}',
            'const base = "/api/a/"; const tail = path.stripPrefix(base); if ("one" === tail) {}',
            'function trust(tail: string) { return tail === "one"; } trust(path.stripPrefix("/api/a/"));',
        ]
        for source in cases:
            with self.subTest(source):
                self.write("blasto/routes.blasto", source)
                self.spec("/api/a/audit")
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec", output)
                self.spec("/api/a/one")
                code, output = self.check()
                self.assertEqual(code, 0, output)

    def test_renamed_variable_follows_its_own_mounts(self):
        a, b = "/api/a/", "/api/b/"
        cases = {
            'const tail = v1 ? path.stripPrefix("/api/a/") : path.stripPrefix("/api/b/"); if (tail === "one") {}': {("one", a), ("one", b)},
            'const tail = match (kind) { "x" => path.stripPrefix("/api/a/"), _ => path.stripPrefix("/api/b/") }; if ("one" === tail) {}':
                {("one", a), ("one", b)},
            'const left = path.stripPrefix("/api/a/"); const right = path.stripPrefix("/api/b/"); if (left === "one" || "two" === right) {}':
                {("one", a), ("two", b)},
            # The prefix was removed, but the code does not show it.
            'const tail = path.stripPrefix(prefixOf(kind)); if (tail === "one") {}': {("one", "")},
        }
        for source, routes in cases.items():
            with self.subTest(source):
                self.assertEqual(self.mounted(source), routes)

    def test_other_comparisons_are_not_relative_routes(self):
        start = 'const tail = path.stripPrefix("/api/a/"); '
        for source in [
            'if (method === "get" || user.role === "admin" || "admin" === user.tail) {}',
            'const flag = argument.stripPrefix("--"); if (flag === "help") {}',
            'const word = command.stripPrefix("/").stripPrefix("blasto-"); if (word === "bug") {}',
            # Only a part of the remainder, or a value that is made from it.
            'const parts = tail.split("/"); const last = parts[1]; if (last === "extend" || parts[0] === "items") {}',
            'if (tail.split("/")[0] === "items") {}',
            'const kind = classify(tail); if (kind === "known") {}',
            'const kind = tail === "" ? "good" : "bad"; if ("good" === kind) {}',
            'match (tail) { "" => send("hello"), _ => none() }',
            # Another variable of the same name.
            'items.some((tail) => tail === "kind"); for (const tail of kinds) { if (tail === "kind") {} }',
        ]:
            with self.subTest(source):
                self.assertEqual(self.mounted(start + source), set())

    def test_relative_route_follows_assignments_from_an_earlier_pass(self):
        a, b, c = "/api/a/", "/api/b/", "/api/c/"
        start = 'let rest = path.stripPrefix("/api/a/"); '
        other = 'rest = path.stripPrefix("/api/b/")'
        third = 'rest = path.stripPrefix("/api/c/")'
        check = 'if (rest === "one") {}'
        cases = {
            "while (more()) { CHECK OTHER; }": {a, b},
            "for (const item of items) { CHECK OTHER; }": {a, b},
            "for (let i = 0; i < 3; i += 1) { CHECK OTHER; }": {a, b},
            "do { CHECK OTHER; } while (more());": {a, b},
            "items.forEach((item) => { CHECK OTHER; });": {a, b},
            "items.forEach(item => { CHECK OTHER; });": {a, b},
            "while (more()) { CHECK if (v1) { OTHER; } }": {a, b},
            "while (more()) { while (some()) { CHECK } OTHER; }": {a, b},
            "while (more()) CHECK else OTHER;": {a, b},
            # The conditions of a loop are repeated as well.
            'while (rest !== "one") { OTHER; }': {a, b},
            "for (; more(); OTHER) { CHECK }": {a, b},
            'do { CHECK } while ((OTHER) !== "");': {a, b},
            # An assignment that is always replaced before the next pass does not reach the comparison.
            "while (more()) { CHECK OTHER; THIRD; }": {a, c},
            "while (more()) { CHECK if (v1) { OTHER; continue; } THIRD; }": {a, b, c},
            "for (; more(); OTHER) { CHECK THIRD; }": {a, b},
            'while (more()) { rest = path.stripPrefix("/api/a/"); CHECK OTHER; }': {a},
            'while (more()) { let rest = path.stripPrefix("/api/a/"); CHECK OTHER; }': {a},
            # These are not repeated, or are assignments to another variable.
            "CHECK OTHER;": {a},
            "while (more()) { CHECK } OTHER;": {a},
            "while (more()) { CHECK { let OTHER; } }": {a},
        }
        for source, mounts in cases.items():
            with self.subTest(source):
                source = start + source.replace("OTHER", other).replace("THIRD", third).replace("CHECK", check)
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})
                # The name of the variable and the order of the comparison make no difference.
                source = source.replace("rest", "tail").replace('tail === "one"', '"one" === tail')
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})

    def test_loop_carried_mount_needs_an_entry(self):
        self.write("blasto/routes.blasto", '''
            let rest = path.stripPrefix("/api/a/");
            while (more()) { if (rest === "one") {} rest = path.stripPrefix("/api/b/"); }
        ''')
        self.spec("/api/a/one", "/api/b/audit")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/b/.", output)
        self.spec("/api/a/one", "/api/b/one")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_prefixes_removed_in_a_loop(self):
        start = 'let rest = path.stripPrefix("/api/a/"); while (more()) { if (rest === "one") {} '
        self.assertEqual(self.mounted(start + 'rest = rest.stripPrefix("in/"); }'), {("one", "/api/a/"), ("one", "/api/a/in/")})
        # These combine in millions of ways, so the mount is unclear. That is reported instead of listing them all.
        steps = " ".join(f'if (v{i}) {{ rest = rest.stripPrefix("p{i}/"); }}' for i in range(12))
        self.assertEqual(self.mounted(start + steps + " }"), {("one", "")})
        # The same goes for prefixes with a leading slash, which are added to the ones before them.
        start = start.replace("/api/a/", "/api")
        self.assertEqual(self.mounted(start + 'rest = rest.stripPrefix("/in"); }'), {("one", "/api"), ("one", "/api/in")})
        self.assertEqual(self.mounted(start + steps.replace('"p', '"/p').replace('/")', '")') + " }"), {("one", "")})

    def test_prefix_variable_needs_no_entry_of_its_own(self):

        self.write("blasto/routes.blasto", 'const base = "/api/a/"; const rest = path.stripPrefix(base); if (rest === "one") {}')
        self.spec("/api/a/one")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec("/api/a/two")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/a/.", output)

    def test_other_branch_needs_no_entry(self):
        self.write("blasto/routes.blasto", '''
            let rest = path.stripPrefix("/api/a/");
            if (v1) { rest = path.stripPrefix("/api/b/"); if (rest === "two") {} } else { if (rest === "one") {} }
        ''')
        self.spec("/api/a/one", "/api/b/two")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec("/api/a/two", "/api/b/one")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/a/.", output)
        self.assertIn("error: two (blasto/routes.blasto) is not listed in the BlastoSpec under /api/b/.", output)

    def test_indented_assertion_needs_no_entry(self):
        self.write("blasto/routes.blasto", '    test(route("GET /api/absent") === "missing");')
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_relative_route_follows_the_calls_of_its_function(self):
        table = 'export function trust(method: string, rest: string): string { return rest === "one" ? "one" : ""; }'
        call = 'trust(method, path.stripPrefix("/api/a/"));'
        self.assertEqual(self.mounted(table, call), {("one", "/api/a/")})
        self.assertEqual(self.mounted(table, call, 'trust("GET", path.stripPrefix("/api/b/"));'), {("one", "/api/a/"), ("one", "/api/b/")})
        # The method and the full path come from callers that show no prefix. The prefix of the route is still known.
        route = '''export function route(method: string, request: string): boolean {
            const path = pathOf(request);
            const rest = path.stripPrefix("/api/a/");
            return rest === "one" || ["GET two"].includes(method + " " + rest);
        }'''
        self.assertEqual(self.mounted(route, "route(verb, value);"), {("one", "/api/a/"), ("GET two", "/api/a/")})
        self.write("blasto/b.blasto", "")
        # One of the calls does not show its prefix.
        self.assertEqual(self.mounted(table, call, "trust(method, other);"), {("one", "/api/a/"), ("one", "")})

    def test_function_declaration_is_not_a_call(self):
        for gap in [" ", "  ", "\n", "\t", " /* the handler */ "]:
            with self.subTest(gap):
                self.write("blasto/routes.blasto", f'''
                    function{gap}handler(rest: string) {{ return rest === "one"; }}
                    handler(path.stripPrefix("/api/a/"));
                    if (path.startsWith("/api/b/")) {{}}
                ''')
                self.spec("/api/a/one", "/api/b/audit")
                code, output = self.check()
                self.assertEqual(code, 0, output)
                self.spec("/api/a/audit", "/api/b/one")
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/a/.", output)

    def test_uncalled_function_needs_no_entry(self):
        start = 'let rest = path.stripPrefix("/api/a/"); '
        for function in ['function other() { rest = path.stripPrefix("/api/b/"); }', 'const other = () => { rest = path.stripPrefix("/api/b/"); };',
                         'const other = function () { rest = path.stripPrefix("/api/b/"); };']:
            with self.subTest(function):
                self.write("blasto/routes.blasto", start + function + ' if (rest === "one") {}')
                self.spec("/api/a/one", "/api/b/audit")
                code, output = self.check()
                self.assertEqual(code, 0, output)
                # The comparison itself still needs its entry.
                self.spec("/api/a/audit", "/api/b/one")
                code, output = self.check()
                self.assertEqual(code, 1, output)
                self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/a/.", output)
                self.assertNotIn("under /api/b/", output)
                # With a call the assignment runs, so both routes exist.
                self.needs(start + function + ' other(); if (rest === "one") {}', "/api/a/one", "/api/b/one")

    def test_assignment_in_a_function_happens_where_it_is_called(self):
        a, b, c = "/api/a/", "/api/b/", "/api/c/"
        start = 'let rest = path.stripPrefix("/api/a/"); '
        other = 'rest = path.stripPrefix("/api/b/");'
        third = 'rest = path.stripPrefix("/api/c/");'
        check = 'if (rest === "one") {}'
        cases = {
            "function set() { OTHER } CHECK": {a},
            "function set() { OTHER } CHECK set();": {a},
            "function set() { OTHER set(); } CHECK": {a},
            "function set() { OTHER } function go() { set(); } CHECK": {a},
            "function set() { OTHER } if (v1) { set(); } else { CHECK }": {a},
            "function set() { OTHER } set(); THIRD CHECK": {c},
            "function set() { OTHER } api.set(); CHECK": {a},
            "function set() { OTHER } { const set = clear; set(); } CHECK": {a},
            "export function set() { OTHER } CHECK": {a},
            "let set; set = () => { OTHER }; CHECK": {a},
            "const set = async (item) => { OTHER }; CHECK": {a},
            "function set() { OTHER } set(); CHECK": {a, b},
            "set(); CHECK function set() { OTHER }": {a, b},
            "function set() { OTHER } THIRD set(); CHECK": {b, c},
            "function set() { OTHER } if (v1) { set(); } CHECK": {a, b},
            "function set() { OTHER } if (v1) set(); CHECK": {a, b},
            "function set() { OTHER } while (more()) { CHECK set(); }": {a, b},
            "function set() { OTHER } function go() { set(); } go(); CHECK": {a, b},
            "const set = async (item) => { OTHER }; await set(); CHECK": {a, b},
            "const set = item => { OTHER }; set(1); CHECK": {a, b},
            "let set; set = () => { OTHER }; set(); CHECK": {a, b},
            # The comparison can be in a function that runs after the call.
            "function set() { OTHER } function read() { CHECK } set(); read();": {a, b},
            "function set() { OTHER } function read() { CHECK } read(); set();": {a},
            "function set() { OTHER } export function read() { CHECK }": {a},
            "export function set() { OTHER } export function read() { CHECK }": {a, b},
            "function set() { OTHER } export function read() { CHECK } export function go() { set(); }": {a, b},
            "function set() { OTHER } export function read() { THIRD CHECK } export function go() { set(); }": {c},
            '@GET("/api/x") function set() { OTHER } export function read() { CHECK }': {a, b},
            'function set() { OTHER } on("x", () => { CHECK }); set();': {a, b},
            # Callbacks are called by what gets them, and so are functions without a name of their own.
            "function set() { OTHER } items.forEach(set); CHECK": {a, b},
            "const set = (item) => { OTHER }; items.forEach(set); CHECK": {a, b},
            "function set() { OTHER } items.forEach((item) => set()); CHECK": {a, b},
            "items.forEach(function (item) { OTHER }); CHECK": {a, b},
            "const list = items.map((item) => { OTHER }); CHECK": {a, b},
            "const kind = function () { OTHER }(); CHECK": {a, b},
            "const table = { set: () => { OTHER } }; table.set(); CHECK": {a, b},
            "const table = { set() { OTHER } }; table.set(); CHECK": {a, b},
            "class Table { set = () => { OTHER }; go() { this.set(); } } CHECK": {a, b},
        }
        for source, mounts in cases.items():
            with self.subTest(source):
                source = start + source.replace("OTHER", other).replace("THIRD", third).replace("CHECK", check)
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})
        # The function can come before the variable, and the call can be in another file.
        function = "function set() { " + other + " } "
        self.assertEqual(self.mounted(function + start + check), {("one", a)})
        self.assertEqual(self.mounted(function + start + "set(); " + check), {("one", a), ("one", b)})
        source = start + function + "export function read() { " + check + " }"
        self.assertEqual(self.mounted(source, "set();"), {("one", a), ("one", b)})
        self.assertEqual(self.mounted(source, "clear();"), {("one", a)})

    def test_relative_route_with_an_unclear_mount_fails(self):
        self.write("blasto/routes.blasto", 'if (path.startsWith("/api/admin/trust/") || path.startsWith("/api/billing/")) {}')
        self.write("blasto/trust.blasto", 'if (key === "GET usage") {}')
        self.spec("/api/admin/trust/audit", "/api/billing/usage")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: GET usage (blasto/trust.blasto) is not listed in the BlastoSpec. The prefix it is mounted under is unclear.", output)

    def needs(self, source, *routes, unneeded=()):
        """Check that the source passes with entries for exactly these routes, and fails without any one of them."""
        self.write("blasto/routes.blasto", source)
        self.spec(*routes)
        code, output = self.check()
        self.assertEqual(code, 0, output)
        for route in routes:
            # The other entries keep every prefix in use, so only the route itself is missing.
            self.spec(*(r for r in routes if r != route), route + "-other", *unneeded)
            code, output = self.check()
            self.assertEqual(code, 1, output)
            mount, _, name = route.rpartition("/")
            self.assertIn(f"error: {name} (blasto/routes.blasto) is not listed in the BlastoSpec under {mount}/.", output)

    def test_shadowed_variable_in_a_closed_block_needs_no_entry(self):
        source = '''let rest = path.stripPrefix("/api/a/");
            { let rest = "x"; rest = path.stripPrefix("/api/b/"); }
            if (rest === "one") {}'''
        self.write("blasto/routes.blasto", source)
        self.spec("/api/a/one", "/api/b/audit")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec("/api/a/audit", "/api/b/one")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/a/.", output)
        self.assertNotIn("under /api/b/", output)
        # Without the inner declaration it is the same variable, so both routes exist.
        self.needs(source.replace("{ let rest = \"x\";", "if (v1) {"), "/api/a/one", "/api/b/one")

    def test_assignment_belongs_to_the_variable_that_is_in_scope(self):
        a, b = "/api/a/", "/api/b/"
        start = 'let rest = path.stripPrefix("/api/a/"); '
        other = 'rest = path.stripPrefix("/api/b/");'
        check = 'if (rest === "one") {}'
        cases = {
            '{ let rest = "x"; OTHER } CHECK': {a},
            "{ let rest; OTHER } CHECK": {a},
            "{ let rest: string; OTHER } CHECK": {a},
            '{ let kind = "x", rest = "y"; OTHER } CHECK': {a},
            "{ let { rest } = parts; OTHER } CHECK": {a},
            '{ let rest = "x"; if (v1) { OTHER } } CHECK': {a},
            'if (v1) { let rest = "x"; OTHER } else { log(); } CHECK': {a},
            "for (let rest of items) { OTHER } CHECK": {a},
            'for (let rest = "x"; more(); next()) { OTHER } CHECK': {a},
            "items.forEach((rest) => { OTHER }); CHECK": {a},
            "function other(rest: string) { OTHER } CHECK": {a},
            'while (more()) { CHECK { let rest = "x"; OTHER } }': {a},
            # The comparison is with the inner variable.
            '{ let rest = "x"; OTHER CHECK }': {b},
            '{ let rest = "x"; if (v1) { OTHER } CHECK }': {b},
            # These assign to the outer variable.
            "{ OTHER } CHECK": {a, b},
            '{ OTHER let rest = "x"; } CHECK': {a, b},
            '{ { let rest = "x"; } OTHER } CHECK': {a, b},
            "{ let { rest: kind } = parts; OTHER } CHECK": {a, b},
            "{ let restored = 1; OTHER } CHECK": {a, b},
            "items.forEach((item) => { OTHER }); CHECK": {a, b},
            # The initial value of the inner variable still reads the outer one.
            '{ const rest = rest.stripPrefix("in/"); CHECK }': {a + "in/"},
        }
        for source, mounts in cases.items():
            with self.subTest(source):
                source = start + source.replace("OTHER", other).replace("CHECK", check)
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})
                source = source.replace("rest", "tail").replace('tail === "one"', '"one" === tail')
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})

    def test_prefixes_removed_in_steps_need_the_full_route(self):
        cases = [
            'const NAME = path.stripPrefix("/api").stripPrefix("/admin/"); if (NAME === "one") {}',
            'const below = path.stripPrefix("/api"); const NAME = below.stripPrefix("/admin/"); if ("one" === NAME) {}',
            'const NAME = path.stripPrefix("/api").stripPrefix("/admin").stripPrefix("/"); if (NAME === "one") {}',
            'const base = "/admin/"; const NAME = path.stripPrefix("/api").stripPrefix(base); if (NAME === "one") {}',
            'const below = path.stripPrefix("/api"); if (below.startsWith("/admin/")) { const NAME = below.stripPrefix("/admin/"); if (NAME === "one") {} }',
            'function admin(below: string) { const NAME = below.stripPrefix("/admin/"); return NAME === "one"; } admin(path.stripPrefix("/api"));',
        ]
        for source in cases:
            for name in ["rest", "tail"]:
                with self.subTest(source, name=name):
                    self.write("blasto/routes.blasto", source.replace("NAME", name))
                    self.spec("/api/admin/one")
                    code, output = self.check()
                    self.assertEqual(code, 0, output)
                    self.spec("/api/admin/audit", "/admin/one", "/api/one")
                    code, output = self.check()
                    self.assertEqual(code, 1, output)
                    self.assertIn("error: one (blasto/routes.blasto) is not listed in the BlastoSpec under /api/admin/.", output)
                    self.assertEqual(output.count("error:"), 1, output)

    def test_nested_prefix_guard_is_below_the_removed_prefix(self):
        self.assertEqual(found('const tail = path.stripPrefix("/api").stripPrefix("/admin/");'), {"/api*", "/api/admin/*"})
        self.assertEqual(found('const tail = path.stripPrefix("/api"); if (tail.startsWith("/admin/")) {}'), {"/api*", "/api/admin/*"})
        self.assertEqual(found('const key = method + " " + path.stripPrefix("/api"); if (key.startsWith("GET /admin/")) {}'),
                         {"/api*", "GET /api/admin/*"})
        # The guard is still a guard, so something below it has to be listed.
        self.write("blasto/routes.blasto", 'const tail = path.stripPrefix("/api"); if (tail.startsWith("/admin/")) {}')
        self.spec("/api/other", "/admin/one")
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn("error: /api/admin/* (blasto/routes.blasto) is not listed", output)
        # The function that checks for the prefix can be in another file than the call.
        self.write("blasto/routes.blasto", 'admin(path.stripPrefix("/api"));')
        self.write("blasto/admin.blasto", 'export function admin(tail: string) { return tail.startsWith("/admin/"); }')
        self.spec("/api/admin/one")
        code, output = self.check()
        self.assertEqual(code, 0, output)

    def test_methodless_prefix_check_needs_an_entry_below_it(self):
        start = 'const NAME = path.stripPrefix("/api/a/"); '
        cases = [
            start + 'if (NAME.startsWith("hidden/")) {}',
            start + 'if (!NAME.startsWith("hidden/")) {}',
            start + 'if (NAME.trim().startsWith("hidden/")) {}',
            start + 'const base = "hidden/"; if (NAME.startsWith(base)) {}',
            'if (path.stripPrefix("/api/a/").startsWith("hidden/")) {}',
            'function hit(NAME: string) { return NAME.startsWith("hidden/"); } hit(path.stripPrefix("/api/a/"));',
            # Removing a prefix leaves a value without it as it is, so a comparison of the two checks for the prefix.
            start + 'if (NAME.stripPrefix("hidden/") !== NAME) {}',
            start + 'if (NAME === (NAME.stripPrefix("hidden/"))) {}',
            start + 'const below = NAME.stripPrefix("hidden/"); if (below !== NAME) {}',
            start + 'const base = "hidden/"; if (NAME.stripPrefix(base) !== NAME) {}',
            start + 'if (NAME.stripPrefix("hidden/")) {}',
            start + 'if (v1 && (v2 || !NAME.stripPrefix("hidden/"))) {}',
        ]
        for source in cases:
            for name in ["rest", "tail"]:
                with self.subTest(source, name=name):
                    self.write("blasto/routes.blasto", source.replace("NAME", name))
                    self.spec("/api/a/audit", "/api/b/hidden/one", "/hidden/one")
                    code, output = self.check()
                    self.assertEqual(code, 1, output)
                    self.assertIn("error: hidden/* (blasto/routes.blasto) is not listed in the BlastoSpec under /api/a/.", output)
                    self.spec("/api/a/hidden/one")
                    code, output = self.check()
                    self.assertEqual(code, 0, output)

    def test_methodless_prefix_check_follows_its_mounts(self):
        a, b = "/api/a/", "/api/b/"
        cases = {
            'const tail = v1 ? path.stripPrefix("/api/a/") : path.stripPrefix("/api/b/"); if (tail.startsWith("in/")) {}': {("in/*", a), ("in/*", b)},
            'const tail = path.stripPrefix("/api/a/").stripPrefix("in/"); if (tail.startsWith("deep/")) {}': {("deep/*", a + "in/")},
            'const tail = path.stripPrefix("/api/a/"); if (tail.startsWith(`items/${id}/`)) {}': {("items/{}/*", a)},
            'const tail = path.stripPrefix("/api/a/"); if (tail === "one" || tail.startsWith("in/")) {}': {("one", a), ("in/*", a)},
            # The prefix was removed, but the code does not show it.
            'const tail = path.stripPrefix(prefixOf(kind)); if (tail.startsWith("in/")) {}': {("in/*", "")},
            # What is only removed is not a check. A comparison with the result has a route of its own.
            'const tail = path.stripPrefix("/api/a/"); send(tail.stripPrefix("in/"));': set(),
            'const tail = path.stripPrefix("/api/a/"); if (known(tail.stripPrefix("in/"))) {}': set(),
            'const tail = path.stripPrefix("/api/a/"); if (tail.stripPrefix("in/") === "one") {}': {("one", a + "in/")},
            # These are not checks of a whole remainder.
            'const tail = path.stripPrefix("/api/a/"); if (name.startsWith("in/") || user.tail.startsWith("in/")) {}': set(),
            'const tail = path.stripPrefix("/api/a/"); if (tail.split("/")[0].startsWith("in")) {}': set(),
            'const tail = path.stripPrefix("/api/a/"); if (tail.startsWith("-") || tail.startsWith("/")) {}': set(),
            'const flag = argument.stripPrefix("--"); if (flag.startsWith("no-")) {}': set(),
        }
        for source, routes in cases.items():
            with self.subTest(source):
                self.assertEqual(self.mounted(source), routes)

    def test_prefix_that_may_not_have_been_removed(self):
        api, admin, a, b = "/api/admin/", "/admin/", "/api/a/", "/api/b/"
        cases = {
            # The first prefix is only removed sometimes, so the second one can also be the root.
            'const below = v1 ? path.stripPrefix("/api") : path; const NAME = below.stripPrefix("/admin/"); CHECK': {api, admin},
            'let below = path; if (v1) { below = path.stripPrefix("/api"); } const NAME = below.stripPrefix("/admin/"); CHECK': {api, admin},
            'function go(below: string) { const NAME = below.stripPrefix("/admin/"); CHECK } go(path); go(path.stripPrefix("/api"));': {api, admin},
            # What remains after /api/a/ has no leading slash, so these are two roots of which one is removed.
            'const NAME = path.stripPrefix("/api/a/").stripPrefix("/api/b/"); CHECK': {a, b},
            # The start of the path is not shown, so the mount is unclear.
            'const NAME = path.stripPrefix(prefixOf(kind)).stripPrefix("/admin/"); CHECK': {""},
        }
        for source, mounts in cases.items():
            for name in ["rest", "tail"]:
                with self.subTest(source, name=name):
                    text = source.replace("CHECK", 'if (NAME === "one") {}').replace("NAME", name)
                    self.assertEqual(self.mounted(text), {("one", mount) for mount in mounts})

    def test_comment_between_tokens_does_not_hide_a_route(self):
        cases = [
            'const/* comment */tail = path.stripPrefix("/api/a/"); if (tail === "one") {}',
            'const/**/tail = path.stripPrefix("/api/a/"); if (tail === "one") {}',
            'const/* two\nlines */tail = path.stripPrefix("/api/a/"); if (tail === "one") {}',
            'const// comment\ntail = path.stripPrefix("/api/a/"); if (tail === "one") {}',
            'function/* comment */trust(tail: string) { return/* comment */tail === "one"; } trust(path.stripPrefix("/api/a/"));',
            # Comments in every other place.
            'const tail/* c */=/* c */path/* c */./* c */stripPrefix/* c */(/* c */"/api/a/"/* c */)/* c */; if (tail/* c */===/* c */"one") {}',
            'const tail = path.stripPrefix("/api/a/"); if (tail/* c */./* c */trim/* c */(/* c */)/* c */=== "one") {}',
            'const tail = path.stripPrefix("/api/a/"); if (["one"/* c */]/* c */./* c */includes/* c */(/* c */tail)) {}',
            'const tail = path // it\'s the path\n  .stripPrefix("/api/a/"); // done\nif (tail === "one") {}',
        ]
        for source in cases:
            with self.subTest(source):
                self.needs(source, "/api/a/one")
        self.write("blasto/routes.blasto", "")
        self.assertEqual(self.mounted('const rest = path.stripPrefix("/api/a/"); const row = record/* c */(rest, "deals", "none");'), {("deals", "/api/a/")})
        self.assertEqual(self.mounted('const tail = path.stripPrefix("/api/a/"); if (kindOf/* c */(tail) === "known" || tail/* c */[0] === "x") {}'), set())

    def test_code_and_shape_have_the_same_positions(self):
        text = 'const/* a\nb */tail = "x" + `y ${tail}`; // it\'s "text"\nlog("/* no comment */ // here");\n/* test(\n */ next . call (tail);\n'
        source = coverage.Source(text)
        self.assertEqual(len(source.code), len(source.shape))
        self.assertEqual(source.code.count("\n"), text.count("\n"))
        self.assertRegex(source.code, r"^const\s+tail = ")
        self.assertIn('log("/* no comment */ // here");', source.code)
        self.assertEqual([m.start() for m in coverage.re.finditer(r"[;(]", source.shape)],
                         [m.start() for m in coverage.re.finditer(r"[;(]", source.code)])

    def passes_only_under(self, source, route, mount, unused):
        """Check that the route needs an entry under its own mount, and that one under the other mount does not count."""
        path = route.rpartition(" ")[2]
        self.write("blasto/routes.blasto", source)
        self.spec(mount + path, unused + "audit")
        code, output = self.check()
        self.assertEqual(code, 0, output)
        self.spec(mount + "audit", unused + path)
        code, output = self.check()
        self.assertEqual(code, 1, output)
        self.assertIn(f"error: {route} (blasto/routes.blasto) is not listed in the BlastoSpec under {mount}.", output)
        self.assertEqual(output.count("error:"), 1, output)

    def test_value_ends_where_the_next_variable_is_declared(self):
        source = 'const rest = path.stripPrefix("/api/a/"), other = path.stripPrefix("/api/b/"); if (rest === "one") {}'
        cases = [
            (source, "/api/a/", "/api/b/"),
            (source.replace("rest", "tail"), "/api/a/", "/api/b/"),
            # The second variable has its own value.
            (source.replace("if (rest", "if (other"), "/api/b/", "/api/a/"),
        ]
        for source, mount, unused in cases:
            with self.subTest(source):
                self.passes_only_under(source, "one", mount, unused)

    def test_only_a_separating_comma_ends_a_value(self):
        a, b = "/api/a/", "/api/b/"
        first, second = 'path.stripPrefix("/api/a/")', 'path.stripPrefix("/api/b/")'
        cases = {
            "const rest = FIRST, other = SECOND; CHECK": {a},
            "const other = SECOND, rest = FIRST; CHECK": {a},
            "let rest: string = FIRST, other: string = SECOND; CHECK": {a},
            "let rest = FIRST; let kind = 1, other = SECOND; CHECK": {a},
            "let rest = FIRST; rest = SECOND, log(FIRST); CHECK": {b},
            "const rest = FIRST, hit = rest === \"one\", other = SECOND;": {a},
            # These commas are part of the value.
            'const rest = pick("x,y", [1, 2], { a: 1, b: 2 }, FIRST), other = SECOND; CHECK': {a},
            "const rest = pick(`x, ${kind}, y`, FIRST), other = SECOND; CHECK": {a},
            "const rest = [kind, FIRST][1], other = SECOND; CHECK": {a},
            "const rest = pick<string, Map<string, number>>(FIRST), other = SECOND; CHECK": {a},
            "const rest = pick(kind, FIRST, SECOND); CHECK": {a, b},
            'const rest = match (kind) { "x" => FIRST, _ => SECOND }, other = 1; CHECK': {a, b},
            "const rest: Map<string, string> = FIRST, other: [string, string] = SECOND; CHECK": {a},
            "const rest: [string, string] = FIRST, other = SECOND; CHECK": {a},
            # The statement goes on after the value, also when an else follows it.
            "let rest = FIRST; if (v1) rest = SECOND, log(); else if (rest === \"one\") {}": {a},
            "let rest = FIRST; if (v1) rest = SECOND, log(); CHECK": {a, b},
            "let rest = FIRST; for (let i = 0; i < 3; rest = SECOND, i += 1) { CHECK }": {a, b},
        }
        for source, mounts in cases.items():
            with self.subTest(source):
                source = source.replace("FIRST", first).replace("SECOND", second).replace("CHECK", 'if (rest === "one") {}')
                self.assertEqual(self.mounted(source), {("one", mount) for mount in mounts})
        # The type of a variable without a value ends there as well.
        source = f'let tail: string, other = {second}; tail = {first}; if (v1) {{ log(); }} if (tail === "one") {{}}'
        self.assertEqual(self.mounted(source), {("one", a)})
        source = f'let rest: string, other = {second}; if (v1) {{ rest = {first}; }} if (rest === "one") {{}}'
        self.assertEqual(self.mounted(source), {("one", a)})
        # So does the value of a prefix.
        source = 'const base = "/api/a/", kind = "x"; const tail = path.stripPrefix(base); if (tail === "one") {}'
        self.assertEqual(self.mounted(source), {("one", a)})

    def test_method_qualified_comparison_uses_the_whole_operand(self):
        start = 'if (path.startsWith("/api/b/")) {} const tail = path.stripPrefix("/api/a/"); const key = method + " " + tail; '
        operands = [
            "key", "key.trim()", "key.trim().toString()", "key?.trim()", "key!", "(key)", "((key))", "(key.trim())", "(key).trim()",
            'key.split("?")[0]', "clean(key)", "clean(method, key)",
            'method + " " + tail', 'method + " " + tail.trim()', '(method + " " + tail)', '(method + " " + tail).trim()',
            'method + (" " + tail)', 'method + " " + tail + ""', "`${method} ${tail}`", "`${method} ${tail}`.trim()", "(`${method} ${tail}`)",
            'method + " " + path.stripPrefix("/api/a/")',
        ]
        for operand in operands:
            for check in ['OPERAND === "GET one"', '"GET one" === OPERAND', 'OPERAND == ("GET one")', '("GET one") !== OPERAND',
                          'ready && OPERAND === "GET one" || done', 'ready && "GET one" === OPERAND || done', '["GET one"].includes(OPERAND)',
                          'list.push(OPERAND === "GET one")', 'list.push("GET one" === OPERAND)']:
                with self.subTest(operand, check=check):
                    source = start + "if (" + check.replace("OPERAND", operand) + ") {}"
                    self.assertEqual(self.mounted(source), {("GET one", "/api/a/")})

    def test_method_qualified_comparison_needs_the_entry_of_its_mount(self):
        start = 'if (path.startsWith("/api/b/")) {} const tail = path.stripPrefix("/api/a/"); const key = method + " " + tail; '
        for check in ['key.trim() === "GET one"', '"GET one" === key.trim()', '(key) === "GET one"', '"GET one" === (key)',
                      '"GET one" === method + " " + tail']:
            with self.subTest(check):
                self.passes_only_under(start + f"if ({check}) {{}}", "GET one", "/api/a/", "/api/b/")

    def test_method_qualified_prefix_uses_the_whole_operand(self):
        start = 'if (path.startsWith("/api/b/")) {} const tail = path.stripPrefix("/api/a/"); const key = method + " " + tail; '
        for operand in ["key", "key.trim()", "(key)", '(method + " " + tail)', "`${method} ${tail}`"]:
            with self.subTest(operand):
                self.assertEqual(self.mounted(start + f'if ({operand}.startsWith("GET files/")) {{}}'), {("GET files/*", "/api/a/")})

    def test_method_qualified_operand_ends_at_the_comparison(self):
        # What is next to the comparison does not belong to it.
        start = 'const left = path.stripPrefix("/api/a/"); const right = path.stripPrefix("/api/b/"); '
        for check in ['method + " " + left.trim() === "GET one" || "GET two" === method + " " + right.trim()',
                      '"GET one" === method + " " + left.trim() && method + " " + right.trim() !== "GET two"',
                      'pick(right, (method + " " + left) === "GET one", "GET two" === (method + " " + right), left)']:
            with self.subTest(check):
                self.assertEqual(self.mounted(start + f"if ({check}) {{}}"), {("GET one", "/api/a/"), ("GET two", "/api/b/")})
        # A mount that the code does not show is still unclear.
        self.assertEqual(self.mounted(start + 'if (key.trim() === "GET one") {}'), {("GET one", "")})

    def test_parenthesized_string_needs_the_entry_of_its_mount(self):
        for name in ["tail", "rest"]:
            start = f'if (path.startsWith("/api/b/")) {{}} const {name} = path.stripPrefix("/api/a/"); '
            for check in ['NAME === ("one")', '("one") === NAME', 'NAME === (("one"))', '(("one")) === NAME']:
                with self.subTest(check, name=name):
                    self.passes_only_under(start + "if (" + check.replace("NAME", name) + ") {}", "one", "/api/a/", "/api/b/")

    def test_parenthesized_string_is_the_same_as_a_bare_one(self):
        start = 'const NAME = path.stripPrefix("/api/a/"); '
        checks = [
            "if (NAME === TEXT) {}", "if (TEXT === NAME) {}", "if (NAME == TEXT) {}", "if (TEXT !== NAME) {}", "if ((NAME) === TEXT) {}",
            "if (TEXT === (NAME.trim())) {}", "if ((NAME === TEXT)) {}", "if ((TEXT === NAME)) {}", "if (!(TEXT === NAME)) {}",
            "if (ready && TEXT === NAME || done) {}", "list.push(NAME === TEXT);", "list.push(TEXT === NAME);",
            "const hit = () => TEXT === NAME;", "const hit = () => { return TEXT === NAME; };", "const hit = () => { return NAME === TEXT; };",
            "if ([TEXT].includes(NAME)) {}", 'if (["", TEXT, ""].includes(NAME)) {}',
            'match (NAME) { TEXT => send("hello"), _ => none() }', 'match (NAME) { "" | TEXT => send("hello"), _ => none() }',
        ]
        for name in ["tail", "rest"]:
            for check in checks:
                for text in ['"one"', '("one")', "('one')", '( "one" )', '(("one"))', '( ( "one" ) )', '(\n"one"\n)', '(/* first */ "one")']:
                    with self.subTest(check, name=name, text=text):
                        source = (start + check).replace("NAME", name).replace("TEXT", text)
                        self.assertEqual(self.mounted(source), {("one", "/api/a/")})
        # No space is needed after a keyword.
        source = 'function hit() { const tail = path.stripPrefix("/api/a/"); return("one") === tail; }'
        self.assertEqual(self.mounted(source), {("one", "/api/a/")})

    def test_parenthesized_method_qualified_string_is_the_same_as_a_bare_one(self):
        start = 'if (path.startsWith("/api/b/")) {} const tail = path.stripPrefix("/api/a/"); const key = method + " " + tail; '
        checks = ["[TEXT].includes(key)", '["GET /x", TEXT].includes(key)', '[TEXT, ("GET /x")].includes(key)', "[TEXT].includes((key))",
                  '[TEXT].includes(method + " " + tail)', "[TEXT].includes(`${method} ${tail}`)", "key.equals(TEXT)"]
        for check in checks:
            for text in ['"GET one"', '("GET one")', "('GET one')", '( "GET one" )', '(("GET one"))', '(\n"GET one"\n)']:
                with self.subTest(check, text=text):
                    self.assertEqual(self.mounted(start + "if (" + check.replace("TEXT", text) + ") {}"), {("GET one", "/api/a/")})
        # A list of what calls return does not hold the string itself.
        self.assertEqual(self.mounted(start + 'if ([clean("GET one")].includes(key)) {}'), {("GET one", "")})

    def test_parenthesized_method_qualified_string_needs_the_entry_of_its_mount(self):
        start = 'if (path.startsWith("/api/b/")) {} const tail = path.stripPrefix("/api/a/"); const key = method + " " + tail; '
        for check in ['["GET one"].includes(key)', '[("GET one")].includes(key)', '[(("GET one"))].includes(key)']:
            with self.subTest(check):
                self.passes_only_under(start + f"if ({check}) {{}}", "GET one", "/api/a/", "/api/b/")

    def test_parenthesized_absolute_path_needs_a_spec_entry(self):
        cases = {
            "routes.blasto": ['if (path === ("/reports")) {}', 'if (("/reports") === path) {}', 'match (path) { ("/reports") => one() }'],
            # Other languages only count API paths.
            "routes.js": ['if (path === ("/api/reports")) {}', "if (url.pathname === ( ('/api/reports') )) {}"],
        }
        for name, sources in cases.items():
            for source in sources:
                with self.subTest(source, name=name):
                    route = "/api/reports" if "/api/" in source else "/reports"
                    self.write(name, source)
                    self.spec("/api/other")
                    code, output = self.check()
                    self.assertEqual(code, 1, output)
                    self.assertIn(f"error: {route} ({name}) is not listed", output)
                    self.spec("/api/other", route)
                    code, output = self.check()
                    self.assertEqual(code, 0, output)
            (self.root / name).unlink()

    def test_string_in_a_call_is_not_compared(self):
        start = 'const tail = path.stripPrefix("/api/a/"); '
        for call in ['clean("one")', 'clean ("one")', 'clean(("one"))', 'text.match("one")', 'text.match ("one")', 'pick<string>("one")',
                     'clean?.("one")', 'clean!("one")', 'list[0]("one")', 'make()("one")', '("one").length', '(("one").length)']:
            with self.subTest(call):
                self.assertEqual(self.mounted(start + f"if ({call} === tail) {{}}"), set())

    def test_missing_spec_or_pointer_fails(self):
        self.write("AGENTS.md", "No pointer.")
        self.assertEqual(self.check()[0], 1)
        self.write("AGENTS.md", "Read spec/service.blastospec.")
        (self.root / "spec/service.blastospec").unlink()
        self.assertEqual(self.check()[0], 1)


if __name__ == "__main__":
    unittest.main()
