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
MOST_MOUNTS = 2000
# A name before one of these brackets is a call or an index, except for these words.
NOT_CALLED = ("as|async|await|case|catch|const|do|else|for|function|if|in|is|let|loop|match|new|of|return|switch|throw|typeof|var|void|"
              "while|yield")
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
    # A comment can be all that separates two words, so it leaves spaces and its newlines behind.
    text = re.sub(STRING + r"|//[^\n]*|/\*.*?\*/",
                  lambda m: re.sub(r"[^\n]", " ", m.group(0)) if m.group(0).startswith("/") else m.group(0), text, flags=re.S)
    # Space inside a call such as rest . trim () means nothing. Without it the code has one form to look for.
    text = re.sub(STRING + r"|(?<!\s)\s*(\??\.)\s*(?=[A-Za-z_])", lambda m: m.group(1) or m.group(0), text, flags=re.S)
    text = re.sub(STRING + r"|\b(?!(?:" + NOT_CALLED + r")\b)([A-Za-z_]\w*)\s+(?=[(\[])", lambda m: m.group(1) or m.group(0), text, flags=re.S)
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


class TooManyMounts(Exception):
    """The prefixes that a loop removes combine in more ways than can be listed."""


class Repeated:
    """A part of a source that can run more than once: its body, and for a loop also the conditions."""

    def __init__(self, start, stop, done, leave, names="", update=None):
        self.start, self.stop = start, stop
        # Where the body ends, which is before the condition of a do loop, and the keyword that ends a pass early.
        self.done, self.leave = done, leave
        # The variables that are new in each pass, without their types and defaults.
        self.names = set(re.findall(r"\w+", re.sub(r"[:=][^,]*", "", names)))
        self.update = update

    def binds(self, name):
        return name in self.names

    def updates(self, pos):
        """Whether pos is in the last clause of a for."""
        return bool(self.update) and self.update[0] <= pos < self.update[1]


class Body:
    """The body of a function. Without a name the code does not show when it runs, such as for a callback."""

    def __init__(self, start, stop, name=None, at=0, outside=False, member=False):
        self.start, self.stop = start, stop
        # The name that it is called by, and where that name is given to it.
        self.name, self.at = name, at
        # Whether code that is not shown can call it, and whether it can be called as a member, as in this.name().
        self.outside, self.member = outside, member


class Source:
    """A .blasto source in which a value can be followed back to the prefix that was stripped from it."""

    def __init__(self, text):
        self.code = blasto_code(text)
        # The same text with strings blanked out, except for the names they interpolate.
        self.shape = re.sub(STRING, self.blank, self.code, flags=re.S)
        # Where each string starts, by where it ends.
        self.strings = {m.end(): m.start() for m in re.finditer(STRING, self.code, flags=re.S)}
        # The commas between type arguments, as in pick<string, number>(value). They separate nothing else.
        self.typed = {i for m in re.finditer(r"\w<[^<>()=;]*(?:<[^<>()=;]*>[^<>()=;]*)*>(?=\()", self.shape)
                      for i in range(*m.span()) if self.shape[i] == ","}
        self.functions = []
        # The body of every function by where it starts, and the names that other files call.
        self.bodies = {}
        # The functions that hold a position, and what a name means there. Both are looked up many times.
        self.holders, self.bindings = {}, {}
        self.outside = set()
        for m in re.finditer(r"(\w*)\s*\(", self.shape):
            body = re.compile(r"\)\s*(?::[^={};()]*)?\{").match(self.shape, self.end(m.end()))
            if body and m.group(1) not in ("if", "for", "while", "match", "switch", "catch", "loop"):
                self.bodies[body.end()] = Body(body.end(), self.end(body.end()))
        # Where the name of each declaration starts, which looks like a call otherwise.
        self.declared = set()
        for m in re.finditer(r"\bfunction\s+(\w+)\s*\(", self.shape):
            self.declared.add(m.start(1))
            params = self.arguments(m.end())
            names = [re.match(r"\s*(\w*)", self.shape[start:end]).group(1) for start, end in params]
            body = self.shape.find("{", params[-1][1]) + 1
            if body:
                self.functions.append((m.group(1), names, body, self.end(body)))
                # A declaration without a body ends before the next bracket, which belongs to other code.
                if ";" not in self.shape[params[-1][1]:body]:
                    self.name_body(m.start(), body, self.end(body), m.start(1))
        for m in re.finditer(r"\bfunction\s*\(", self.shape):
            body = re.compile(r"\)[^={};()]*\{").match(self.shape, self.end(m.end()))
            if body:
                self.name_body(m.start(), body.end(), self.end(body.end()))
        self.known = {}
        # What remembered functions found here. A source is always looked at together with the same other sources.
        self.mounts = {}
        self.scopes = self.find_scopes()
        # The parts that can run more than once: functions, arrow functions and loops, with the conditions of a loop.
        self.repeated = [Repeated(body, stop, stop, "return") for _, _, body, stop in self.functions]
        for m in re.finditer(r"(?:(?<!\w)\(([^()]*)\)\s*(?::[^={}]*)?|(?<=[(=])\s*(\w+)\s*)=>\s*(\{)?", self.shape):
            stop = self.end(m.end(), "" if m.group(3) else ",;")
            self.repeated.append(Repeated(m.end(), stop, stop, "return", m.group(1) or m.group(2) or ""))
            self.declare(self.repeated[-1])
            # The pattern of a match arm can be a string in parentheses.
            if not re.compile(r"\(\s*" + QUOTE).match(self.code, m.start()):
                self.name_body(m.start(), m.end(), stop)
        tails = set()
        for m in re.finditer(r"\b(for|while|loop|do)\b(?:\s+await\b)?\s*(\()?", self.shape):
            if m.start() not in tails:
                self.repeated.append(self.loop(m, tails))
                if not m.group(2):
                    # for item in items has its own item. With parentheses only a const or let declares one.
                    self.declare(self.repeated[-1])

    def name_body(self, start, body, stop, at=None):
        """Add the function whose text starts at start, with the name that it is called by when the code shows one.

        at is where the name of a declaration is. The name of a function in an expression is only known inside it.
        """
        before = (";" + self.shape[:start])[-300:]
        self.bodies[body] = Body(body, stop)
        if at is not None and not re.search(r"(?:[=(,:\[?&|!>+]|\b(?:return|new|typeof|void|await|yield|throw))\s*(?:async\s+)?$", before):
            name = re.compile(r"\w+").match(self.shape, at).group(0)
            # Something else calls an exported function, one with a decorator such as @GET("/reports"), and main.
            outside = re.search(r"(?:\b(?:export|default|pub|public)|@[\w.]+\s*(?:\([^()]*\))?)\s*(?:async\s+)?$", before)
            self.bodies[body] = Body(body, stop, name, at, bool(outside) or name == "main")
            return
        held = re.search(r"(?:(\bexport\s+)?\b(const|let|var)\s+|[;{}]\s*)(\w+)\s*(?::(?:[^;={}(),]|\([^()]*\)|=>)*)?=\s*(?:async\s+)?$", before)
        # The value can also be what the function returns, as in const kind = function () { ... }().
        if held and not re.compile(r"\}\s*\(").match(self.shape, stop):
            at = start - len(before) + held.start(3)
            self.bodies[body] = Body(body, stop, held.group(3), at, bool(held.group(1)), not held.group(2))

    def declare(self, part):
        """Add the variables that are new in each pass through a repeated part."""
        for name in part.names:
            self.scopes.setdefault(name, []).append((part.start, part.stop, 0, 0))

    def find_scopes(self):
        """Map each name to the (start, stop, hidden from, hidden to) of its declarations and function parameters.

        A name means that variable from start to stop. The initial value is hidden from it, because
        let rest = rest.stripPrefix("in/") still reads the variable that was declared before.
        """
        scopes = {}
        for _, names, body, stop in self.functions:
            for name in names:
                scopes.setdefault(name, []).append((body, stop, 0, 0))
        brackets = []
        for m in re.finditer(r"[(\[{)\]}]|\b(?:const|let|var)\b", self.shape):
            if m.group(0) in "([{":
                brackets.append(m.start())
            elif m.group(0) in ")]}":
                brackets = brackets[:-1]
            else:
                stop = self.end(m.end())
                if brackets and self.shape[brackets[-1]] == "(":
                    # A variable in the head of a loop or condition also exists in its body.
                    stop = self.else_end(stop + 1)
                start, at = m.start(), m.end()
                while True:
                    end = self.end(at, ",;")
                    target = re.compile(r"\s*(?:(\w+)|[{\[])").match(self.shape, at, end)
                    if target:
                        after = target.end() if target.group(1) else self.end(target.end())
                        # In { a: b = c } only b is declared.
                        names = [target.group(1)] if target.group(1) else re.findall(
                            r"\b(\w+)\b(?!\s*:)", re.sub(r"=[^,]*", "", self.shape[target.end():after]))
                        for name in names:
                            scopes.setdefault(name, []).append((start, stop, after, end))
                    if self.shape[end:end + 1] != ",":
                        break
                    start = at = end + 1
        return scopes

    def binding(self, name, pos):
        """Where the variable that a name means at pos is declared, or 0 when the code does not declare it."""
        if (name, pos) not in self.bindings:
            self.bindings[name, pos] = max((start for start, stop, hidden, shown in self.scopes.get(name, ())
                                            if start <= pos < stop and not hidden <= pos < shown), default=0)
        return self.bindings[name, pos]

    def loop(self, m, tails):
        """The repeated part of the loop whose keyword and opening parenthesis are in m."""
        keyword, start, body, names, update = m.group(1), m.end(), m.end(), "", None
        if keyword in ("for", "while"):
            head = self.end(start) if m.group(2) else self.end(start, "{;")
            body = head + 1 if m.group(2) else head
            clauses = [start]
            while m.group(2) and self.end(clauses[-1], ";") < head:
                clauses.append(self.end(clauses[-1], ";") + 1)
            if len(clauses) == 3:
                # The first clause runs once. The last one runs after the body.
                start, update = clauses[1], (clauses[2], head)
            elif keyword == "for":
                start, names = body, re.split(r"\b(?:of|in)\b", self.shape[start:head])[0]
        elif m.group(2):
            start = body = m.end() - 1
        stop = done = self.else_end(body)
        tail = re.match(r"[;}]?\s*(while)\s*\(", self.shape[done:]) if keyword == "do" else None
        if tail:
            tails.add(done + tail.start(1))
            stop = self.end(done + tail.end())
        return Repeated(start, stop, done, "continue", names, update)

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
            if depth == 0 and (c in stops and i not in self.typed or c in ")]}"):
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

        It is then the last clause of a for, which has not run in the first pass, or it is skippable.
        """
        return any(r.updates(start) for r in self.repeated) or self.skippable(start)

    def skippable(self, start):
        """Whether the assignment is the unbraced body of an if, else or loop, or a part of an expression that does not always run."""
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
        if any(since < r.start <= start and pos < r.stop for r in self.repeated):
            return False
        for _, _, body, stop in self.matches():
            if body <= start and pos < stop:
                arms = self.arguments(body)
                if [a <= start < b for a, b in arms] != [a <= pos < b for a, b in arms]:
                    return True
        # Go outwards through the blocks that have closed before pos, from the end of the whole statement.
        end = self.end(end, ";")
        while end < pos:
            other = re.match(r"[;}]\s*else\b", self.shape[end:])
            if other and end + other.end() <= pos < self.else_end(end + other.end()):
                return True
            end = self.end(end + 1)
        return False

    def assignments(self, name):
        """The (start, end of the value, start of the value) of every assignment to a variable of that name."""
        if name not in self.known:
            # A comma ends the type and the value, as the next variable of the declaration follows it. Brackets can hold others.
            kind = r"(?:[^=;(){}<>\[\],]|<(?:[^=;(){}<>]|<[^=;(){}<>]*>)*>|\[[^=;(){}\[\]]*\])*"
            pattern = r"(?:\b(?:const|let|var)\s+)?(?<![\w.])" + name + r"\b(?:\s*:" + kind + r")?\s*=(?![=>])"
            self.known[name] = [(m.start(), self.end(m.end(), ",;"), m.end()) for m in re.finditer(pattern, self.shape)]
        return self.known[name]

    def around(self, pos, other, named=False):
        """The innermost function that holds pos but not other, or None. With named only those that are called by a name."""
        if pos not in self.holders:
            self.holders[pos] = sorted((b for b in self.bodies.values() if b.start <= pos < b.stop), key=lambda b: -b.start)
        return next((b for b in self.holders[pos] if not b.start <= other < b.stop and (b.name or not named)), None)

    def calls(self, body):
        """The (start, end) of every call of a named function. One at the end of the code stands for a call at an unknown time."""
        if body not in self.known:
            found, later = [], body.outside or body.name in self.outside
            own = self.binding(body.name, body.at)
            for m in re.finditer((r"\b" if body.member else r"(?<![\w.])") + body.name + r"\b", self.shape):
                at = m.start()
                if (at in self.declared or body.start <= at < body.stop or re.compile(r"\s*=(?![=>])").match(self.shape, m.end())
                        or re.search(r"\b(?:const|let|var)\s+$", self.shape[max(0, at - 20):at])):
                    continue
                other = self.binding(body.name, at)
                if other not in (0, own) and not any(start == other and body.at < stop and start <= body.at
                                                     for start, stop, _, _ in self.scopes[body.name]):
                    # It is another variable of that name.
                    continue
                call = re.compile(r"\s*(?:\?\.|!)?\s*(?:<[^<>()]*>)?\(").match(self.shape, m.end())
                found.append((at, self.end(call.end()) + 1 if call else m.end()))
                # What gets the function, as in items.forEach(name), can call it there and later.
                later = later or not call
            self.known[body] = found + [(len(self.shape), len(self.shape))] * bool(later)
        return self.known[body]

    def runs(self, body, pos, seen=frozenset()):
        """The calls that run a named function, each in code that is not itself in a named function without pos."""
        found = set()
        for call in self.calls(body):
            caller = self.around(call[0], pos, True)
            if not caller:
                found.add(call)
            elif caller not in seen:
                found |= self.runs(caller, pos, seen | {caller})
        return found

    def follows(self, body, call, since, seen=frozenset()):
        """Whether a function can run after a call that is not in it. since is as in exclusive."""
        if not body.name:
            return True
        # Without a call the code does not show when it runs.
        for pos, _ in self.calls(body) or [(len(self.shape), 0)]:
            if any(since < r.start <= call[0] < r.stop and r.start <= pos < r.stop for r in self.repeated):
                return True
            caller = self.around(pos, call[0])
            if not caller:
                if call[1] <= pos and not self.exclusive(*call, pos, since):
                    return True
            elif caller not in seen and self.follows(caller, call, since, seen | {caller}):
                return True
        return False

    def assigns(self, name, start, body, declared):
        """Whether the assignment at start in a function is to the variable that is declared there."""
        own = self.binding(name, start)
        if own == declared or own >= body.start or declared < body.start:
            return own == declared
        if any(first == own and stop <= declared for first, stop, _, _ in self.scopes.get(name, ())):
            return False
        # A function can also come before the declaration, when the block of the declaration holds it.
        depth = lowest = 0
        for c in self.shape[body.start:declared]:
            depth += (c in "([{") - (c in ")]}")
            lowest = min(lowest, depth)
        return depth == lowest

    def effects(self, name, pos):
        """The (start, end, range of the value, certain) of every assignment to the variable that a name means at pos.

        An assignment in a function without pos happens where the function is called, so not at all without a call.
        It is not certain then, as the function can leave it out.
        """
        declared, found = self.binding(name, pos), []
        for start, end, value in self.assignments(name):
            if declared < start and self.binding(name, start) != declared:
                continue
            body = self.around(start, pos, True)
            if not body:
                if self.binding(name, start) == declared:
                    found.append((start, end, (value, end), True))
            elif self.assigns(name, start, body, declared):
                found += [(*call, (value, end), False) for call in self.runs(body, pos)]
        return sorted(found)

    def values(self, name, pos):
        """The ranges of the values that a variable can hold at pos, and the (function, index) it is a parameter of."""
        if (name, pos) not in self.known:
            self.known[name, pos] = self.find_values(name, pos)
        return self.known[name, pos]

    def find_values(self, name, pos):
        owner = max((f for f in self.functions if name in f[1] and f[2] <= pos < f[3]), key=lambda f: f[2], default=None)
        declared = self.binding(name, pos)
        if owner and declared != owner[2]:
            # The function has another variable of that name, which hides the parameter.
            owner = None
        first = since = declared
        # An arrow function or a loop can have its own variable of that name. The code does not show its value.
        bound = max((r.start for r in self.repeated if r.binds(name) and r.start <= pos < r.stop), default=0)
        if bound > first:
            owner, first, since = None, bound, bound
        found = []
        for start, end, value, certain in self.effects(name, pos):
            if start < first:
                continue
            body = None if certain else self.around(pos, start)
            if body:
                # The function with pos can run after the call wherever it is, unless it assigns a value itself.
                reached = since < body.start and self.follows(body, (start, end), since)
            else:
                reached = end <= pos and not self.exclusive(start, end, pos, since)
            if not reached:
                continue
            if certain and self.visible(start, pos) and not self.conditional(start):
                found, owner, since = [value], None, start
            elif value not in found:
                # An assignment that is conditional or in a block that has closed may or may not have run.
                found.append(value)
        # A variable that is declared in a repeated part starts over in each pass, as since is not before the part then.
        for part in self.repeated:
            if since < part.start <= pos < part.stop:
                found += [value for value in self.carried(name, pos, part) if value not in found]
        return found, (owner[0], owner[1].index(name)) if owner else None

    def carried(self, name, pos, part):
        """The ranges of the values that an earlier pass through a repeated part can leave in a variable at pos."""
        found = []
        # The last clause of a for comes before its body, but runs after it.
        for start, end, value, certain in sorted(self.effects(name, pos), key=lambda a: (part.updates(a[0]), a[0])):
            updates = part.updates(start)
            if not part.start <= start < part.stop or (end <= pos and not updates):
                continue
            always = start >= part.done or updates or self.visible(start, part.done)
            if certain and always and not self.skippable(start):
                # It replaces the earlier ones, except those after which the rest of the pass can be left out.
                leave = r"\b" + part.leave + r"\b"
                found = [] if updates else [f for f in found if re.search(leave, self.shape[f[1]:start])]
            found.append(value)
        return found

    def enclosed(self, start, end):
        """The range of the string at start:end together with the parentheses that hold only this string, as in (("one"))."""
        while True:
            before, close = self.code[:start].rstrip(), re.compile(r"\s*\)").match(self.code, end)
            if before[-1:] != "(" or not close:
                return start, end
            before = before[:-1]
            # The parentheses of a call hold an argument, as in name("one"), pick<string>("one") or list[0]("one").
            called = before[-1:] in (")", "]") or re.search(r"[\w.!]$|(?<!=)>$", before.rstrip()[-2:])
            if called and not re.search(r"(?<![\w.])(?:" + NOT_CALLED + r")$", before.rstrip()[-12:]):
                return start, end
            start, end = len(before), close.end()

    def compared(self, start, end):
        """The range of the value that the string at start:end is compared with."""
        first, last = self.enclosed(start, end)
        before = self.code[:first].rstrip()
        equals, after = re.search(r"[!=]==?$", before[-3:]), re.compile(r"\s*[!=]==?").match(self.code, last)
        if equals:
            return self.joined_before(len(before) - len(equals.group(0)))
        if after:
            return self.joined_after(after.end())
        called = re.search(r"\??\.\w+\(\s*$", self.code[:first])
        if called:
            subject = self.operand_before(called.start())
            # The method can also be called on a string, such as `${method} ${tail}`.
            first = subject[0] if subject else called.start()
            return self.strings.get(first, first), called.start()
        close = self.end(last)
        listed_in = re.match(r"\]\s*\.includes\(", self.shape[close:])
        if listed_in:
            return close + listed_in.end(), self.end(close + listed_in.end())
        for subject, subject_end, body, body_end in self.matches():
            if body <= start < body_end:
                return subject, subject_end
        return None

    def operand_before(self, end):
        """The range of the variable, call or parentheses that ends at end."""
        start = len(self.shape[:end].rstrip())
        end = start
        while start:
            c = self.shape[start - 1]
            if c in ")]":
                depth = 0
                while start:
                    start -= 1
                    depth += (self.shape[start] in ")]}") - (self.shape[start] in "([{")
                    if depth == 0:
                        break
                # Brackets right after a name are its arguments or index.
                if not re.match(r"[\w)\]]", self.shape[start - 1:start]):
                    return start, end
            elif c == "!":
                start -= 1
            else:
                while re.match(r"\w", self.shape[start - 1:start]):
                    start -= 1
                access = re.search(r"\s*\??\.\s*$", self.shape[max(0, start - 80):start])
                if not access:
                    break
                start -= len(access.group(0))
        return (start, end) if start < end else None

    def operand_after(self, start):
        """The range of the variable, call or parentheses that starts at start."""
        start += len(self.shape[start:]) - len(self.shape[start:].lstrip())
        end = start
        while True:
            more = re.compile(r"[(\[]" if end == start else r"[(\[]|!(?!=)|\s*\??\.\s*\w+").match(self.shape, end)
            if not more and end == start:
                more = re.compile(r"\w+").match(self.shape, end)
            if not more:
                return (start, end) if start < end else None
            end = self.end(more.end()) + 1 if more.group(0) in "([" else more.end()

    def joined_before(self, end):
        """The range of the operands that end at end and are joined with +, such as method + " " + tail."""
        start = end = len(self.code[:end].rstrip())
        while True:
            if start not in self.strings:
                part = self.operand_before(start)
                if not part:
                    break
                start = part[0]
            # Either the operand is a string, or its methods can be called on one.
            start = self.strings.get(start, start)
            before = self.code[:start].rstrip()
            if before[-1:] != "+":
                break
            start = len(before[:-1].rstrip())
        return (start, end) if start < end else None

    def joined_after(self, start):
        """The range of the operands that start at start and are joined with +, such as method + " " + tail."""
        end = start
        while True:
            end = re.compile(r"\s*(?:await\s+)?").match(self.code, end).end()
            text = re.compile(STRING, re.S).match(self.code, end)
            if text:
                end = text.end()
                method = re.compile(r"\s*\??\.\s*(?=\w)").match(self.code, end)
                part = self.operand_after(method.end()) if method else None
            else:
                part = self.operand_after(end)
            end = part[1] if part else end
            more = re.compile(r"\s*\+").match(self.code, end)
            if not more:
                return (start, end) if start < end else None
            end = more.end()

    def relative(self):
        """The (path, range of the value) of every comparison with a string that can be a path without a leading slash."""
        for m in re.finditer(STRING, self.code, flags=re.S):
            if not re.fullmatch(r"[a-z][\w:/{}.-]*", m.group(0)[1:-1]):
                continue
            start, end = self.enclosed(*m.span())
            before, after = self.shape[:start].rstrip(), re.compile(r"\s*[!=]==?").match(self.shape, end)
            equals = re.search(r"[!=]==?$", before[-3:])
            span = None
            if equals:
                span = self.operand_before(len(before) - len(equals.group(0)))
            elif after:
                span = self.operand_after(after.end())
            elif before[-1:] in ("[", ",") and re.compile(r"\s*[,\]]").match(self.shape, end):
                close = self.end(end)
                listed_in = re.compile(r"\]\s*\.includes\(").match(self.shape, close)
                span = listed_in and (listed_in.end(), self.end(listed_in.end()))
            elif re.compile(r"\s*(?:\|[^=;{}]*)?=>").match(self.shape, end):
                # Only the pattern of an arm is compared with the subject, not a string in its result.
                for subject, subject_end, body, body_end in self.matches():
                    if body <= start < body_end and not self.nested(body, start):
                        span = subject, subject_end
            if span:
                yield m.group(0)[1:-1], span

    def prefixes(self):
        """The (call, start, end, method, path, name) of every prefix that startsWith or stripPrefix gets.

        call is where the name of the method starts. The string is at start:end, which is the value of the variable
        with that name when there is one.
        """
        call = r"\b(?:startsWith|stripPrefix)\(\s*"
        literal = QUOTE + "(?:(" + METHODS + r") )?([^\"'\x60\s]+)" + QUOTE
        for m in re.finditer(call + "(?=" + QUOTE + ")", self.code):
            held = re.compile(literal).match(self.code, m.end())
            if held:
                yield m.start(), *held.span(), held.group(1) or "", held.group(2), None
        for m in re.finditer(call + r"(\w+)\s*\)", self.shape):
            if self.code[m.start():m.end()] != m.group(0):
                continue
            for start, end in self.values(m.group(1), m.start(1))[0]:
                held = re.compile(r"\s*" + literal + r"\s*").fullmatch(self.code, start, end)
                if held:
                    yield m.start(), start, end, held.group(1) or "", held.group(2), m.group(1)

    def relative_prefixes(self):
        """The (path, range of the value) of every check for a prefix that can be a path without a leading slash."""
        for call, _, _, method, p, _ in self.prefixes():
            subject = self.operand_before(len(re.sub(r"\??\.$", "", self.shape[:call])))
            if method or not re.match("[a-z]", p) or self.shape[call - 1:call] != "." or not subject:
                continue
            end = self.end(self.shape.index("(", call) + 1) + 1
            # What is compared below a prefix that is only removed has routes of its own.
            if self.shape.startswith("startsWith", call) or self.tested(subject[0], end) or self.unchanged(subject, end):
                yield p, subject

    def tested(self, start, end):
        """Whether the value at start:end decides a condition as it is."""
        while True:
            before, after = self.shape[:start].rstrip(), self.shape[end:end + 80].lstrip()
            if before[-1:] == "!" or re.match(r"&&|\|\||\?(?![.?])", after):
                return True
            if after[:1] != ")":
                return False
            if before[-2:] in ("&&", "||"):
                # The last part of a condition decides it together with the parts before it.
                depth = 0
                while start and depth >= 0:
                    start -= 1
                    depth += (self.shape[start] in ")]}") - (self.shape[start] in "([{")
                before = self.shape[:start + 1]
            if before[-1:] != "(":
                return False
            before = before[:-1].rstrip()
            if re.search(r"(?<![\w.])(?:if|while)$", before[-6:]):
                return True
            if re.search(r"[\w.)\]]$", before) and not re.search(r"(?<![\w.])(?:" + NOT_CALLED + r")$", before[-12:]):
                return False
            start, end = len(before), self.end(end) + 1

    def unchanged(self, subject, end):
        """Whether the value from subject to end, in which a prefix was removed, is compared with the subject to see if it had one."""
        def bare(span):
            text = self.code[slice(*span)].strip()
            while text.startswith("(") and text.endswith(")"):
                text = text[1:-1].strip()
            return text

        text, removed = bare(subject), bare((subject[0], end))
        for m in re.finditer(r"[!=]==?", self.shape):
            sides = self.operand_before(m.start()), self.operand_after(m.end())
            for one, other in (sides, sides[::-1]):
                if not one or not other or bare(other) != text:
                    continue
                if one[0] <= subject[0] and end <= one[1] and bare(one) == removed:
                    return True
                # The rest can be in a variable, as in const below = rest.stripPrefix("in/"); below !== rest.
                if re.fullmatch(r"\w+", bare(one)) and any(
                        a <= subject[0] and end <= b and bare((a, b)) == removed for a, b in self.values(bare(one), one[0])[0]):
                    return True
        return False

    def is_rest(self, span):
        """Whether the value is the variable rest, which holds a remainder even when the code does not show its prefix."""
        return bool(re.search(r"\brest\s*$", self.shape[slice(*span)]))

    def nested(self, start, pos):
        """Whether a bracket that opens after start is still open at pos."""
        return sum((c in "([{") - (c in ")]}") for c in self.shape[start:pos]) != 0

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


def onto(mount, prefix):
    """The full prefix after one with a leading slash is removed from what remains after mount.

    A mount of "" or None is a path from which nothing was removed, as far as the code shows. What remains after a
    mount that ends with a slash does not start with one, so the prefix is another root there.
    """
    return prefix if not mount or mount.endswith("/") else mount + prefix


def cut(mounts, prefix):
    """The mounts after a prefix with a leading slash is removed as well. None stays, as its start is not known.

    A prefix that does not match leaves the value as it is, so a mount that ends with a slash stays too.
    """
    kept = {mount for mount in mounts if mount is None or mount.endswith("/")}
    return kept | {onto(mount, prefix) for mount in mounts or {""} if mount is not None and not (prefix == "/" and mount in kept)}


def subject_mounts(sources, source, span, mounts, seen=frozenset()):
    """What value_mounts finds for a value, with "" when it can be a whole path and None only for a removed prefix."""
    return mounts - {None} | remains(sources, source, span, seen) & {None, ""}


def remembered(follow):
    """Keep what follow finds, because the steps of a loop lead to the same values in many orders."""
    def find(sources, source, span, seen=frozenset()):
        key = follow, span, seen
        if key not in source.mounts:
            source.mounts[key] = frozenset(follow(sources, source, span, seen))
        return source.mounts[key]
    return find


@remembered
def value_mounts(sources, source, span, seen):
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
            subject = span[0] + m.start(), at
            start = at + call.end()
            at = source.end(start) + 1 if call.group(2) else start
            if call.group(1) != "stripPrefix":
                continue
            removed = True
            prefix = stripped(source, start, at - 1)
            if prefix is None:
                mounts = {None}
            elif prefix.startswith("/"):
                mounts = cut(subject_mounts(sources, source, subject, mounts, seen), params(prefix))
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


def remainder_mounts(sources, source, span):
    """The prefixes of a path whose whole remainder is the value in a source range.

    Unlike value_mounts it leaves out a value that is only made from a remainder, such as one segment of it, as a
    string that is compared with that is not a route. None stands for a prefix that the code does not show.
    """
    return remains(sources, source, span) - {""}


@remembered
def remains(sources, source, span, seen):
    """What remainder_mounts returns, with "" when the value can also be one from which no prefix was removed."""
    start, end = span[0], source.end(span[0], ",") if span[0] < span[1] else span[1]
    end = min(end, span[1])
    text = source.shape[start:end]
    start, end = start + len(text) - len(text.lstrip()), start + len(text.rstrip())

    def either(*spans):
        return set().union(*(remains(sources, source, part, seen) for part in spans))

    assigned = re.compile(r"\w+\s*=(?![=>])").match(source.shape, start, end)
    if assigned:
        return either((assigned.end(), end))
    # Find the operator that is applied last: a conditional, then || and ??, then &&.
    question = colon = other = both = None
    depth = nested = 0
    for m in re.finditer(r"[(\[{)\]}]|\?\?|\?(?!\.)|\|\||&&|:", source.shape[start:end]):
        token, at = m.group(0), start + m.start()
        if token in "([{" or token in ")]}":
            depth += 1 if token in "([{" else -1
        elif depth:
            continue
        elif token == "?":
            nested += 1
            question = at if question is None else question
        elif token == ":":
            nested -= 1
            colon = at if nested == 0 and colon is None else colon
        elif token == "&&":
            both = at
        elif question is None:
            other = at
    if question is not None:
        return either((question + 1, colon), (colon + 1, end)) if colon else set()
    if other is not None:
        return either((start, other), (other + 2, end))
    if both is not None:
        return either((both + 2, end))
    for subject, _, body, body_end in source.matches():
        if re.fullmatch(r"match\s*\(", source.shape[start:subject]) and body_end + 1 == end:
            arrows = [(source.shape.find("=>", a, b), b) for a, b in source.arguments(body)]
            return either(*((arrow + 2, b) for arrow, b in arrows if arrow >= 0))
    head = re.compile(r"(?:await\s+)?(?:(\w+)|(\())").match(source.shape, start, end)
    if not head:
        return set()
    at, path = head.end(), head.group(1) in ("path", "pathname")
    if head.group(2):
        at = source.end(at) + 1
        mounts = either((head.end(), at - 1))
    elif source.shape[at:at + 1] == "(":
        at, mounts = source.end(at + 1) + 1, {""}
    elif re.fullmatch(r"\d\w*|true|false|null|undefined", head.group(1)):
        mounts = set()
    else:
        mounts = variable_mounts(sources, source, head.group(1), head.start(1), seen, remains, set(), {""})
    while at < end:
        step = re.compile(r"\s*\??\.\s*(\w+)(\()?|(\[)|!|\s+as\s+\w+").match(source.shape, at, end)
        if not step:
            # The value is an expression of several parts.
            return set()
        inner, at = step.end(), step.end()
        if step.group(2) or step.group(3):
            at = source.end(inner) + 1
        method = step.group(1) if step.group(2) else None
        if method == "stripPrefix":
            prefix = stripped(source, inner, at - 1)
            if prefix is None:
                mounts = {None} if mounts - {""} or path else set()
            elif prefix == "/" and not mounts - {""} and not path:
                # Other text can start with a slash too, such as a chat command.
                mounts = set()
            elif prefix.startswith("/"):
                mounts = cut(mounts, params(prefix))
            else:
                mounts = {mount and mount + params(prefix) for mount in mounts}
            path = False
        elif step.group(1) or step.group(3):
            same = method in ("trim", "trimStart", "trimEnd", "toLowerCase", "toString")
            same = same or method == "stripSuffix" and re.fullmatch(r"\s*" + QUOTE + "/" + QUOTE + r"\s*", source.code[inner:at - 1])
            mounts, path = mounts if same else mounts & {""}, bool(same and path) or step.group(1) in ("path", "pathname") and not method
    return mounts


def variable_mounts(sources, source, name, pos, seen, follow=value_mounts, unknown=frozenset({None}), unset=frozenset()):
    """The prefixes that follow finds for the values of a variable, or unknown for a call that shows none.

    The result includes unset when the code shows no value, or no call of the function that it is a parameter of.
    """
    values, parameter = source.values(name, pos)
    found, called = set(), False
    for value in values:
        if (source, value) not in seen:
            found |= follow(sources, source, value, seen | {(source, value)})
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
                called = True
                if index < len(arguments):
                    found |= follow(sources, other, arguments[index], seen | {(source, parameter)}) or unknown
    if not (called if parameter else values):
        found |= unset
    if len(found) > MOST_MOUNTS:
        raise TooManyMounts
    return found


def mounts_of(follow, sources, source, span):
    """The prefixes that follow finds, or None as the only one when there are too many to list."""
    try:
        return follow(sources, source, span)
    except TooManyMounts:
        return {None}


def guard_mounts(sources, source, call, prefix):
    """The full prefixes that startsWith or stripPrefix at call checks for, below what was already removed from its value."""
    subject = source.operand_before(len(re.sub(r"\??\.$", "", source.shape[:call])))
    if source.shape[call - 1:call] != "." or not subject:
        return {prefix}
    try:
        mounts = subject_mounts(sources, source, subject, value_mounts(sources, source, subject))
    except TooManyMounts:
        mounts = set()
    return {onto(mount, prefix) for mount in mounts or {""}}


def blasto_routes(text):
    """Yield (method, path) for every route in a .blasto source.

    A path that ends with * is a prefix. A path without a leading slash belongs to a route
    table that is mounted elsewhere, such as "GET approvals" under /api/admin/trust/.
    """
    source = Source(text)
    return [(method, p) for method, p, _ in blasto_table([source], source)] + [("", p) for p, _ in remainder_routes([source], source)]


def remainder_routes(sources, source):
    """List (path, mounts) for every relative path that is compared with what remains of a path after its prefix.

    A path that ends with * is a prefix that the remainder is checked for.
    """
    found = [(p, mounts_of(remainder_mounts, sources, source, span)) for p, span in source.relative() if not source.is_rest(span)]
    found += [(p + "*", mounts_of(remainder_mounts, sources, source, span)) for p, span in source.relative_prefixes()]
    return [(p, mounts) for p, mounts in found if mounts]


def blasto_table(sources, source):
    """List (method, path, span) for every route. A relative path was compared with the value in that source range."""
    code = source.code
    found = []
    path = r"(/[^\"'\x60\s]*)"
    name = r"(?:\w+\.)*(?:pathname|path)\b"

    # Prefix guards are not routes themselves. Take them out before reading whole literals.
    for call, start, end, method, p, variable in source.prefixes():
        if p.startswith("/") and p != "/":
            # Below a prefix that was already removed it is not a root of its own.
            found.extend((method, full + "*", None) for full in sorted(guard_mounts(sources, source, call, p)))
        elif method and p != "/":
            at = (start, end) if variable is None else (source.shape.index("(", call) + 1, source.end(source.shape.index("(", call) + 1))
            found.append((method, p + "*", source.compared(*at)))
        # One without a method and a leading slash is in remainder_routes. The string of a variable stays a route when
        # the variable is compared as a whole too. Keep the length, so that positions still match the source.
        if variable is None or not source.equated(variable, (start, end)):
            code = code[:start] + " " * (end - start) + code[end:]
    for m in re.finditer(QUOTE + "(" + METHODS + r") (/?[^\"'\x60\s]+|/)" + QUOTE, code):
        found.append((m.group(1), m.group(2), source.compared(m.start(), m.end())))
    for m in re.finditer(r"@(" + METHODS + r")\(\s*" + QUOTE + path + QUOTE, code, re.I):
        found.append((m.group(1).upper(), m.group(2), None))
    # An API path counts wherever it appears, so a new way to compare or match paths is not skipped.
    for m in re.finditer(QUOTE + r"(/(?:api|v1)/[^\"'\x60\s]*)" + QUOTE, code):
        found.append(("", m.group(1), None))
    # Other paths need a path comparison or a match arm. A lone "/" there checks for an empty path.
    for pattern in [name + r"\s*===?[\s(]*" + QUOTE + path + QUOTE, QUOTE + path + QUOTE + r"[\s)]*===?\s*" + name,
                    QUOTE + path + QUOTE + r"[\s)]*(?=(?:\|[^=;{}]*)?=>)"]:
        for m in re.finditer(pattern, code):
            start, end = source.enclosed(m.start(1) - 1, m.end(1) + 1)
            # Parentheses that hold more than the path make it a part of another value, as in clean("/reports") === path.
            if m.group(1) != "/" and "(" not in code[m.start():start] and ")" not in code[end:m.end()]:
                found.append(("", m.group(1), None))
    # rest is what remains of a path after its prefix. record(rest, groups, actions) splits group/id/action.
    # record(rest.stripPrefix("billing/"), ...) removes one more prefix, which is part of the group's path.
    # An action keeps that prefix and the groups of its record, as in billing/products|deals/{}/refund.
    # A remainder in another variable is a route only when its prefix is known. See remainder_routes.
    found += [("", p, span) for p, span in source.relative() if source.is_rest(span)]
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


def blasto_sources(root):
    """Map each .blasto file to its source."""
    files = {str(file.relative_to(root)): Source(read(file) or "") for file in walk(root) if file.suffix == ".blasto"}
    called = {rel: set(re.findall(r"(?<![\w.])(\w+)\s*\(", source.shape)) - {f[0] for f in source.functions} for rel, source in files.items()}
    for rel, source in files.items():
        source.outside = set().union(*(names for other, names in called.items() if other != rel))
    return files


def relative_routes(root, mounts):
    """Map (route, mount) to a file for each relative .blasto route, once for every prefix it is served under.

    A route whose prefix the code does not show belongs to the only mount in the repository. With several to
    choose from its mount is empty. No spec entry covers it then, as an entry under another mount could hide a gap.
    """
    files = blasto_sources(root)
    only = next(iter(mounts)) if len(mounts) == 1 else ""
    routes = {}
    for rel, source in files.items():
        for method, p, span in blasto_table(list(files.values()), source):
            if not p.startswith("/"):
                for mount in (span and mounts_of(value_mounts, list(files.values()), source, span)) or {None}:
                    routes.setdefault((route_key(method, p), mount or only), rel)
        for p, mounts in remainder_routes(list(files.values()), source):
            for mount in mounts:
                routes.setdefault((route_key("", p), mount or only), rel)
    return routes


def code_routes(root):
    """Map each route with a full path to a file."""
    routes = {}
    files = blasto_sources(root)
    for file in walk(root):
        text = read(file) or ""
        rel = str(file.relative_to(root))
        dart = file.suffix == ".dart"
        if file.suffix == ".blasto":
            for method, p, _ in blasto_table(list(files.values()), files[rel]):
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
        # The path can be in parentheses that hold nothing else.
        for m in re.finditer(r"(?:pathname|path|url\.pathname)\s*===?\s*(\([\s(]*)?[\"'](/(?:api|v1)/[^\"']*)[\"'](?(1)\s*\))", text):
            add("", m.group(2))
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
