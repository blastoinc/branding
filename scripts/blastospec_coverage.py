#!/usr/bin/env python3
"""BlastoSpec coverage check. Reads .blastospec files by default and still reads .json specs.

Usage: python3 scripts/blastospec_coverage.py [--root DIR] [--repos DIR] [--report FILE] [--json]
Each check is off, warn or required. Defaults are warn.
"""
import json
import os
import re
import sys
from pathlib import Path

CHECKS = ["coverage_check", "require_spec", "cross_repo", "scheduled_review", "pr_reminder"]
LEVELS = ["off", "warn", "required"]
SETTINGS_FILE = "blastospec.enforcement.json"
SKIP_DIRS = {".git", "node_modules", "vendor", "target", "build", "dist", "out", "coverage", ".dart_tool", ".build", "Pods", "spec", "docs", "test", "tests", "__pycache__", ".wrangler", "examples", "verification", ".github", "benchmarks"}
SOURCE_EXT = {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".py", ".dart", ".rs", ".swift", ".kt", ".blasto"}
METHODS = "GET|POST|PUT|PATCH|DELETE|WS|HEAD|OPTIONS"
QUOTE = "[\"'\x60]"
INTERP = r"\$(?:\w+|\{(?:[^{}]|\{[^}]*\})*\})"
STRING = r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\x60(?:\\.|[^\x60\\])*\x60'


def arg(name, fallback=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else fallback


def read(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def settings(root):
    result = {k: "warn" for k in CHECKS}
    problems = []
    text = read(root / SETTINGS_FILE)
    if text is not None:
        try:
            data = json.loads(text)
            for key in CHECKS:
                if key in data:
                    if data[key] in LEVELS:
                        result[key] = data[key]
                    else:
                        problems.append(f"{SETTINGS_FILE}: {key} must be off, warn or required")
        except ValueError:
            problems.append(f"{SETTINGS_FILE} is not valid JSON")
    # Repository variables on GitHub, Bitbucket and Origin override the file when set.
    for key in CHECKS:
        value = os.environ.get("BLASTOSPEC_" + key.upper(), "").strip().lower()
        if not value:
            continue
        if value in LEVELS:
            result[key] = value
        else:
            problems.append(f"BLASTOSPEC_{key.upper()} must be off, warn or required")
    return result, problems


def walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if Path(name).suffix in SOURCE_EXT and not re.search(r"\.(test|spec)\.[cm]?[jt]s$|_test\.dart$|^test[-_]", name):
                yield Path(dirpath) / name


def spec_files(root):
    spec = root / "spec"
    found = []
    if spec.is_dir():
        for p in sorted(spec.rglob("*")):
            if not p.is_file():
                continue
            if p.name.endswith(".blastospec"):
                found.append(p)
            elif p.name.endswith(".json") and not re.search(r"(results|proposal|candidate)[^/]*\.json$", p.name):
                found.append(p)
    names = set(found)
    # Prefer name.blastospec over name.json when both exist.
    return [p for p in found if not (p.name.endswith(".json") and p.with_suffix(".blastospec") in names)]


def params(p):
    """Drop the query and write every parameter segment as {}. Keeps a trailing slash."""
    p = p.split("?")[0]
    return re.sub(r"\$\{(?:[^{}]|\{[^}]*\})*\}|\$[A-Za-z_][\w.]*|:[A-Za-z_]\w*|\{[^}]*\}|<[^>]*>", "{}", p)


def norm(p):
    return params(p).rstrip("/") or "/"


def spec_paths(text):
    paths = {norm(m) for m in re.findall(r"/(?:api|v1)/[A-Za-z0-9_/:{}絵子$.-]*".replace("絵子", ""), text)}
    for m in re.finditer(r"\b(?:" + METHODS + r") (/\S+)", text):
        paths.add(norm(m.group(1).strip("\"',")))
    for m in re.finditer(r'"path"\s*:\s*"(/[^"\s]*)"', text):
        paths.add(norm(m.group(1)))
    return paths


def blasto_code(text):
    """Drop comments and top-level test(...) assertions, which also name routes that must not exist."""
    text = re.sub(STRING + r"|//[^\n]*|/\*.*?\*/", lambda m: "" if m.group(0).startswith("/") else m.group(0), text, flags=re.S)
    depth = 0

    def assertion(m):
        nonlocal depth
        # An indented test(...) in a block is an ordinary call, and its routes count.
        if m.group(0).startswith("test(") or (depth == 0 and m.group(0).lstrip(" \t").startswith("test(")):
            return ""
        shape = re.sub(STRING, "", m.group(0), flags=re.S)
        depth += shape.count("{") - shape.count("}")
        return m.group(0)

    return re.sub(STRING + r"|[{}]|^[ \t]*test\((?:" + STRING + r"|[^\"'\x60;])*;", assertion, text, flags=re.M | re.S)


class Source:
    """A .blasto source in which a value can be followed back to the prefix that was stripped from it."""

    def __init__(self, text):
        self.code = blasto_code(text)
        # The same text with strings blanked out, except for the names they interpolate.
        self.shape = re.sub(STRING, self.blank, self.code, flags=re.S)
        self.functions = []
        # Where the name of each declaration starts, which looks like a call otherwise.
        self.declared = set()
        for m in re.finditer(r"\bfunction\s+(\w+)\s*\(", self.shape):
            self.declared.add(m.start(1))
            params = self.arguments(m.end())
            names = [re.match(r"\s*(\w*)", self.shape[start:end]).group(1) for start, end in params]
            body = self.shape.find("{", params[-1][1]) + 1
            if body:
                self.functions.append((m.group(1), names, body, self.end(body)))
        # The bodies that can run more than once: functions, arrow functions and loops.
        self.repeated = [f[2:] for f in self.functions]
        for m in re.finditer(r"(?<!\w)\([^()]*\)\s*(?::[^={}]*)?=>\s*\{|\b(?:for|while|loop|do)\b", self.shape):
            body = m.end() if m.group(0).endswith("{") else self.end(m.end(), "{;") + 1
            if self.shape[body - 1:body] == "{":
                self.repeated.append((body, self.end(body)))

    @staticmethod
    def blank(m):
        out = [" "] * len(m.group(0))
        for part in re.finditer(INTERP, m.group(0)):
            out[part.start():part.end()] = re.sub(r"^\$\{?|\}$", lambda edge: " " * len(edge.group(0)), part.group(0))
        return "".join(out)

    def end(self, start, stops=""):
        """The position of the bracket that closes the code from start, or of a stop character before it."""
        depth = 0
        for i in range(start, len(self.shape)):
            c = self.shape[i]
            if depth == 0 and (c in stops or c in ")]}"):
                return i
            depth += (c in "([{") - (c in ")]}")
        return len(self.shape)

    def arguments(self, start):
        """The range of each argument after an opening parenthesis."""
        found = []
        while True:
            end = self.end(start, ",")
            found.append((start, end))
            if self.shape[end:end + 1] != ",":
                return found
            start = end + 1

    def visible(self, start, pos):
        """Whether the block that holds start is still open at pos."""
        depth = 0
        for c in self.shape[start:pos]:
            depth += (c == "{") - (c == "}")
            if depth < 0:
                return False
        return True

    def conditional(self, start):
        """Whether the assignment at start can be skipped although no block around it does so.

        It is then the unbraced body of an if, else or loop, or a part of an expression that does not always run.
        """
        head, depth = "", 0
        for c in reversed(self.shape[:start]):
            if depth == 0 and c in "{};":
                break
            # Of a closed pair of brackets only the closing one stays, so an open one holds the assignment.
            if depth == 0:
                head = c + head
            depth = max(depth + (c in ")]}") - (c in "([{"), 0)
        if re.search(r"\b(?:if|for|while)\s*\)|\belse\b", head):
            return True
        # What comes before a comma does not decide whether the part after it runs.
        return bool(re.search(r"&&|\|\||\?|=>", re.sub(r"[^(\[]*,", "", head)))

    def matches(self):
        """The (subject start, subject end, body start, body end) of every match."""
        for m in re.finditer(r"\bmatch\s*\(", self.shape):
            subject = self.end(m.end())
            arms = re.match(r"\)\s*\{", self.shape[subject:])
            if arms:
                yield m.end(), subject, subject + arms.end(), self.end(subject + arms.end())

    def else_end(self, start):
        """The end of what follows an else, including the rest of an else if chain."""
        while True:
            chained = re.match(r"\s*if\b", self.shape[start:])
            stop = self.end(start, "{;")
            if self.shape[stop:stop + 1] == "{":
                stop = self.end(stop + 1)
            more = chained and re.match(r"[;}]\s*else\b", self.shape[stop:])
            if not more:
                return stop
            start = stop + more.end()

    def exclusive(self, start, end, pos, since):
        """Whether the assignment at start:end is in another branch than pos, so that it cannot have run before pos.

        since is where the variable last got a value for certain. An earlier pass through a repeated body that
        starts after it can have taken the other branch.
        """
        if any(since < body <= start and pos < stop for body, stop in self.repeated):
            return False
        for _, _, body, stop in self.matches():
            if body <= start and pos < stop:
                arms = self.arguments(body)
                if [a <= start < b for a, b in arms] != [a <= pos < b for a, b in arms]:
                    return True
        # Go outwards through the blocks that have closed before pos.
        while end < pos:
            other = re.match(r"[;}]\s*else\b", self.shape[end:])
            if other and end + other.end() <= pos < self.else_end(end + other.end()):
                return True
            end = self.end(end + 1)
        return False

    def values(self, name, pos):
        """The ranges of the values that a variable can hold at pos, and the (function, index) it is a parameter of."""
        owner = max((f for f in self.functions if name in f[1] and f[2] <= pos < f[3]), key=lambda f: f[2], default=None)
        first = since = owner[2] if owner else 0
        found = []
        for m in re.finditer(r"(\b(?:const|let|var)\s+)?(?<![\w.])" + name + r"\b(?:\s*:[^=;(){}]*)?\s*=(?![=>])", self.shape[:pos]):
            value = (m.end(), self.end(m.end(), ";"))
            if m.start() < first or value[1] > pos or self.exclusive(m.start(), value[1], pos, since):
                continue
            visible = self.visible(m.start(), pos)
            if visible and not self.conditional(m.start()):
                found, owner, since = [value], None, m.start()
            elif visible or not m.group(1):
                # An assignment that is conditional or in a block that has closed may or may not have run.
                found.append(value)
        return found, (owner[0], owner[1].index(name)) if owner else None

    def compared(self, start, end):
        """The range of the value that the string at start:end is compared with."""
        before = re.search(r"(\w+)\s*[!=]==?\s*$", self.shape[:start]) or re.search(r"(\w+)\.\w+\(\s*$", self.shape[:start])
        after = re.match(r"\s*[!=]==?\s*(\w+)", self.shape[end:])
        if before:
            return before.span(1)
        if after:
            return end + after.start(1), end + after.end(1)
        close = self.end(end)
        listed_in = re.match(r"\]\s*\.includes\(", self.shape[close:])
        if listed_in:
            return close + listed_in.end(), self.end(close + listed_in.end())
        for subject, subject_end, body, body_end in self.matches():
            if body <= start < body_end:
                return subject, subject_end
        return None

    def equated(self, name, value):
        """Whether a variable is compared as a whole somewhere, while it can hold the value in that range."""
        for m in re.finditer(r"(?<![\w.])" + name + r"\b", self.shape):
            before, after = self.code[:m.start()], self.code[m.end():]
            whole = (re.search(r"[!=]==?\s*$", before) and not re.match(r"\s*[+.(\[]", after)
                     or re.match(r"\s*[!=]==?", after) and not re.search(r"\+\s*$", before)
                     or re.search(r"[\[,]\s*$", before) and re.match(r"\s*[,\]]", after)
                     and re.match(r"\]\s*\.includes\(", self.shape[self.end(m.end()):]))
            if whole and value in self.values(name, m.start())[0]:
                return True
        return False


def value_mounts(sources, source, span, seen=frozenset()):
    """The prefixes that were stripped from a path to get the value in a source range.

    Each of them serves the routes that the value is compared with. None stands for a prefix that the code does
    not show. The result is empty when the value does not come from a path.
    """
    found, unclear = set(), False
    for m in re.finditer(r"(?<![\w.])[A-Za-z_]\w*", source.shape[span[0]:span[1]]):
        at = span[0] + m.end()
        if source.shape[at:at + 1] == "(":
            at, mounts = source.end(at + 1) + 1, set()
        else:
            mounts = variable_mounts(sources, source, m.group(0), span[0] + m.start(), seen)
        removed = False
        while True:
            call = re.match(r"\s*\.(\w+)(\()?", source.shape[at:span[1]])
            if not call:
                break
            start = at + call.end()
            at = source.end(start) + 1 if call.group(2) else start
            if call.group(1) != "stripPrefix":
                continue
            removed = True
            prefix = stripped(source, start, at - 1)
            if prefix is None:
                mounts = {None}
            elif prefix.startswith("/"):
                mounts = mounts - {None} | {params(prefix)}
            else:
                mounts = {mount and mount + params(prefix) for mount in mounts}
        if mounts == {None} and not removed:
            # This can be another part of the value, such as the method in method + " " + rest.
            unclear = True
        else:
            found |= mounts
    return found or ({None} if unclear else set())


def stripped(source, start, end):
    """The path in a stripPrefix argument, which is a string or a variable that holds one."""
    text = source.code[start:end].strip()
    if re.fullmatch(r"\w+", text):
        values, _ = source.values(text, start)
        text = source.code[slice(*values[0])].strip() if len(values) == 1 else ""
    literal = re.fullmatch(QUOTE + "(?:(?:" + METHODS + r") )?([^\"'\x60]*)" + QUOTE, text)
    return literal.group(1) if literal else None


def variable_mounts(sources, source, name, pos, seen):
    values, parameter = source.values(name, pos)
    found = set()
    for value in values:
        if (source, value) not in seen:
            found |= value_mounts(sources, source, value, seen | {(source, value)})
    if parameter and (source, parameter) not in seen:
        function, index = parameter
        for other in sources:
            # Another file with a function of the same name calls its own.
            if other is not source and any(f[0] == function for f in other.functions):
                continue
            for m in re.finditer(r"(?<![\w.])" + function + r"\s*\(", other.shape):
                if m.start() in other.declared:
                    continue
                arguments = other.arguments(m.end())
                if index < len(arguments):
                    found |= value_mounts(sources, other, arguments[index], seen | {(source, parameter)}) or {None}
    return found


def blasto_routes(text):
    """Yield (method, path) for every route in a .blasto source.

    A path that ends with * is a prefix. A path without a leading slash belongs to a route
    table that is mounted elsewhere, such as "GET approvals" under /api/admin/trust/.
    """
    return [(method, p) for method, p, _ in blasto_table(Source(text))]


def blasto_table(source):
    """List (method, path, span) for every route. A relative path was compared with the value in that source range."""
    code = source.code
    found = []
    path = r"(/[^\"'\x60\s]*)"
    name = r"(?:\w+\.)*(?:pathname|path)\b"

    # Prefix guards are not routes themselves. Take them out before reading whole literals.
    def prefix(m, start, end):
        method, p = m.group(1) or "", m.group(2)
        if (method or p.startswith("/")) and p != "/":
            found.append((method, p + "*", source.compared(start, end)))
        # Keep the length, so that positions still match the source.
        return " " * len(m.group(0))

    call = r"\b(?:startsWith|stripPrefix)\(\s*"
    literal = QUOTE + "(?:(" + METHODS + r") )?([^\"'\x60\s]+)" + QUOTE
    code = re.sub(call + literal, lambda m: prefix(m, m.start(2) - len(m.group(1) and m.group(1) + " " or "") - 1, m.end()), code)
    # The prefix can also be in a variable. Its string stays a route when the variable is compared as a whole too.
    for m in re.finditer(call + r"(\w+)\s*\)", source.shape):
        if source.code[m.start():m.end()] != m.group(0):
            continue
        for start, end in source.values(m.group(1), m.start(1))[0]:
            held = re.fullmatch(r"\s*" + literal + r"\s*", source.code[start:end])
            if held:
                blank = prefix(held, *m.span(1))
                if not source.equated(m.group(1), (start, end)):
                    code = code[:start] + blank + code[end:]
    for m in re.finditer(QUOTE + "(" + METHODS + r") (/?[^\"'\x60\s]+|/)" + QUOTE, code):
        found.append((m.group(1), m.group(2), source.compared(m.start(), m.end())))
    for m in re.finditer(r"@(" + METHODS + r")\(\s*" + QUOTE + path + QUOTE, code, re.I):
        found.append((m.group(1).upper(), m.group(2), None))
    # An API path counts wherever it appears, so a new way to compare or match paths is not skipped.
    for m in re.finditer(QUOTE + r"(/(?:api|v1)/[^\"'\x60\s]*)" + QUOTE, code):
        found.append(("", m.group(1), None))
    # Other paths need a path comparison or a match arm. A lone "/" there checks for an empty path.
    for pattern in [name + r"\s*===?\s*" + QUOTE + path + QUOTE, QUOTE + path + QUOTE + r"\s*===?\s*" + name,
                    QUOTE + path + QUOTE + r"(?=\s*(?:\|[^=;{}]*)?=>)"]:
        found += [("", m.group(1), None) for m in re.finditer(pattern, code) if m.group(1) != "/"]
    # rest is what remains of a path after its prefix. record(rest, groups, actions) splits group/id/action.
    # record(rest.stripPrefix("billing/"), ...) removes one more prefix, which is part of the group's path.
    # An action keeps that prefix and the groups of its record, as in billing/products|deals/{}/refund.
    for m in re.finditer(r"\b(rest)\s*===?\s*" + QUOTE + r"([a-z][\w:/{}.-]*)" + QUOTE, code):
        found.append(("", m.group(2), m.span(1)))
    for m in re.finditer(r"\brecord\(([^,;]*),\s*\"([a-z -]+)\"\s*,\s*\"([a-z -]+)\"\s*\)", source.code):
        inner = "".join(re.findall(r"\bstripPrefix\(\s*" + QUOTE + r"([^\"'\x60\s]+)" + QUOTE, m.group(1)))
        groups = m.group(2).split()
        # The inner prefix is part of the route, so the mount is that of the variable it is removed from.
        base = re.match(r"\s*(\w*)", m.group(1))
        span = (m.start(1) + base.start(1), m.start(1) + base.end(1))
        found += [("", inner + group, span) for group in groups]
        found += [("", inner + "|".join(groups) + "/{}/" + action, span) for action in m.group(3).split() if action != "none"]
    return found


def listed(route, paths, mount=""):
    """Whether the spec covers a route, a prefix that ends with *, or a relative route under its mount."""
    several = re.fullmatch(r"(.*?)([a-z-]+(?:\|[a-z-]+)+)(/\{\}/[a-z-]+)", route)
    if several:
        # A record does not say which of its groups take an action, so one of them must list it.
        before, groups, after = several.groups()
        return any(listed(before + group + after, paths, mount) for group in groups.split("|"))
    p = route.rpartition(" ")[2]
    if not p.startswith("/"):
        return bool(mount) and listed(mount + p, paths)
    return any(q.startswith(p[:-1]) for q in paths) if p.endswith("*") else p in paths


def route_key(method, p):
    return (method + " " if method else "") + (params(p[:-1]) + "*" if p.endswith("*") else norm(p))


def relative_routes(root, mounts):
    """Map (route, mount) to a file for each relative .blasto route, once for every prefix it is served under.

    A route whose prefix the code does not show belongs to the only mount in the repository. With several to
    choose from its mount is empty. No spec entry covers it then, as an entry under another mount could hide a gap.
    """
    files = {str(file.relative_to(root)): Source(read(file) or "") for file in walk(root) if file.suffix == ".blasto"}
    only = next(iter(mounts)) if len(mounts) == 1 else ""
    routes = {}
    for rel, source in files.items():
        for method, p, span in blasto_table(source):
            if not p.startswith("/"):
                for mount in (span and value_mounts(list(files.values()), source, span)) or {None}:
                    routes.setdefault((route_key(method, p), mount or only), rel)
    return routes


def code_routes(root):
    """Map each route with a full path to a file."""
    routes = {}
    for file in walk(root):
        text = read(file) or ""
        rel = str(file.relative_to(root))
        dart = file.suffix == ".dart"
        if file.suffix == ".blasto":
            for method, p in blasto_routes(text):
                if p.startswith("/"):
                    routes.setdefault(route_key(method, p), rel)
            continue

        def add(method, p):
            full = p
            if dart and not re.match(r"^/(api|v1)/", full):
                full = "/api" + full
            if not re.match(r"^/(api|v1)/", full):
                return
            key = (method + " " if method else "") + norm(full)
            routes.setdefault(key, rel)

        for m in re.finditer(QUOTE + "(" + METHODS + r") (/(?:api|v1)/[^\"'\x60\s]*)", text):
            add(m.group(1), m.group(2))
        for m in re.finditer(r"(?:pathname|path|url\.pathname)\s*===?\s*[\"'](/(?:api|v1)/[^\"']*)[\"']", text):
            add("", m.group(1))
        if dart:
            pattern = r"(?:request|_call|_list)\(\s*(['\"])(/[A-Za-z](?:[^'\"$]|" + INTERP + r")*)\1([^)]*)"
            for m in re.finditer(pattern, text):
                explicit = re.search(r"method:\s*'([A-Z]+)'", m.group(3))
                add(explicit.group(1) if explicit else ("POST" if re.search(r"\bdata:", m.group(3)) else "GET"), m.group(2))
    return routes

def cli_commands(root):
    commands = set()
    for file in walk(root):
        if file.suffix not in {".rs", ".blasto"}:
            continue
        text = read(file) or ""
        if file.suffix == ".blasto":
            text = blasto_code(text)
        for m in re.finditer(r"^ {2}blasto ([a-z][a-z-]*(?: [a-z][a-z-]*)?)", text, re.M):
            if all(len(w) >= 2 for w in m.group(1).split(" ")):
                commands.add("blasto " + m.group(1))
    return commands


def screens(root):
    found = {}
    lib = root / "lib"
    if lib.is_dir():
        for f in sorted(lib.iterdir()):
            if re.search(r"(screen|page|view)s?\.dart$", f.name):
                found["lib/" + f.name] = f.stem.replace("_", " ")
    for pub in ["public", "website/public", "web"]:
        base = root / pub
        if base.is_dir():
            for f in sorted(base.rglob("*.html")):
                found[str(f.relative_to(root))] = f.name
    return found


def consumed(files):
    out = []
    for f in files:
        try:
            data = json.loads(read(f) or "")
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        for c in data.get("consumes") or []:
            if not isinstance(c, dict):
                continue
            for e in (c.get("required_endpoints") or []) + (c.get("optional_endpoints") or []):
                if isinstance(e, dict) and e.get("path"):
                    out.append((c.get("service"), e.get("method", ""), e["path"]))
    return out


def find_repo(repos_dir, name):
    if not repos_dir or not name:
        return None
    for candidate in [name, "blasto-" + name, re.sub(r"^blasto-", "", name)]:
        d = Path(repos_dir) / candidate
        if (d / "spec").is_dir():
            return d
    return None


def run(root, repos_dir):
    level, problems = settings(root)
    findings = {k: [] for k in CHECKS}
    notes = list(problems)
    specs = spec_files(root)
    text = "\n".join(read(f) or "" for f in specs)

    if level["require_spec"] != "off":
        if not specs:
            findings["require_spec"].append("No BlastoSpec file found under spec/ (.blastospec or .json).")
        for doc in ["CLAUDE.md", "AGENTS.md"]:
            doc_text = read(root / doc)
            if doc_text is None:
                findings["require_spec"].append(f"{doc} is missing.")
                continue
            pointed = any(str(f.relative_to(root)) in doc_text or f.name in doc_text for f in specs)
            if not pointed and specs and re.search(r"spec/[^\s)\x60]*\.(blastospec|json)", doc_text):
                pointed = True
            if not pointed:
                findings["require_spec"].append(f"{doc} does not point at the repo's BlastoSpec.")

    if (level["coverage_check"] != "off" or level["scheduled_review"] != "off") and specs:
        gaps = []
        paths = spec_paths(text)
        routes = code_routes(root)
        # A prefix can start with a method. Only its path is the mount.
        prefixes = {r.rpartition(" ")[2] for r in routes}
        mounts = {p[:-1] for p in prefixes if p.startswith("/") and p.endswith("/*")}
        for route, file in routes.items():
            if not listed(route, paths):
                gaps.append(f"{route} ({file}) is not listed in the BlastoSpec.")
        for (route, mount), file in sorted(relative_routes(root, mounts).items()):
            if not listed(route, paths, mount):
                where = f" under {mount}." if mount else ". The prefix it is mounted under is unclear."
                gaps.append(f"{route} ({file}) is not listed in the BlastoSpec{where}")
        lower = text.lower()
        for cmd in sorted(cli_commands(root)):
            if cmd not in lower:
                gaps.append(f"CLI command '{cmd}' is not listed in the BlastoSpec.")
        for file, label in screens(root).items():
            if Path(file).name not in text and label.lower() not in lower:
                gaps.append(f"Screen {file} is not listed in the BlastoSpec.")
        if level["coverage_check"] != "off":
            findings["coverage_check"] += gaps
        if level["scheduled_review"] != "off":
            findings["scheduled_review"] += ["Drift: " + g for g in gaps]

    if level["cross_repo"] != "off":
        calls = consumed(specs)
        if not repos_dir:
            if calls:
                notes.append("cross_repo skipped: pass --repos DIR (or BLASTOSPEC_REPOS_DIR) with sibling checkouts.")
        else:
            missing = set()
            for service, method, p in calls:
                other = find_repo(repos_dir, service)
                if not other:
                    missing.add(str(service))
                    continue
                other_text = "\n".join(read(f) or "" for f in spec_files(other))
                if norm(p) not in spec_paths(other_text):
                    findings["cross_repo"].append(f"{method} {p} is called from this repo but {other.name} does not list it.")
            for service in sorted(missing):
                notes.append(f"cross_repo: no checkout found for service {service}.")

    if level["pr_reminder"] != "off":
        templates = [".github/pull_request_template.md", ".github/PULL_REQUEST_TEMPLATE.md", "docs/pull_request_template.md", "pull_request_template.md"]
        hit = next((t for t in (read(root / t) for t in templates) if t is not None), None)
        if hit is None:
            findings["pr_reminder"].append("No pull request template asks whether the BlastoSpec was updated.")
        elif not re.search("blastospec", hit, re.I):
            findings["pr_reminder"].append("The pull request template does not ask whether the BlastoSpec was updated.")
    return level, findings, notes


def main():
    root = Path(arg("--root", ".")).resolve()
    repos_dir = arg("--repos", os.environ.get("BLASTOSPEC_REPOS_DIR", ""))
    level, findings, notes = run(root, repos_dir)
    lines, fail = [], False
    for key in CHECKS:
        items, lvl = findings[key], level[key]
        if lvl == "off":
            lines.append(f"{key}: off")
        elif not items:
            lines.append(f"{key}: ok ({lvl})")
        else:
            fail = fail or lvl == "required"
            lines.append(f"{key}: {len(items)} {'failure(s)' if lvl == 'required' else 'warning(s)'}")
            lines += [f"  {'error' if lvl == 'required' else 'warning'}: {i}" for i in items]
    lines += [f"note: {n}" for n in notes]
    output = "\n".join(lines)
    print(json.dumps({"level": level, "findings": findings, "notes": notes, "fail": fail}, indent=2) if "--json" in sys.argv else output)
    report = arg("--report")
    if report:
        Path(report).write_text("# BlastoSpec drift report\n\n\x60\x60\x60\n" + output + "\n\x60\x60\x60\n", encoding="utf-8")
    if os.environ.get("GITHUB_ACTIONS"):
        for key in CHECKS:
            for item in findings[key]:
                print(f"::{'error' if level[key] == 'required' else 'warning'} title=BlastoSpec {key}::{item}")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
