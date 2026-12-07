"""A small TextMate grammar interpreter: enough of the format to run `tdl.tmLanguage.json`.

It exists so the grammar can be tested against `tess_dl.tokenize` in the plain test run, without
Node. It follows vscode-textmate where the grammar depends on it: the rule with the earliest match
wins, the end rule first on a tie (unless `applyEndPatternLast`), `\\G` is the end of the last begin
match, `\\A` is the start of the first line, and an `include` of a grammar that is not there is
nothing. It uses Python's `re`, so a pattern must mean the same in both engines. The Node test
`editors/vscode/test/drift.js` runs the real engine on the same files.
"""

import re
from dataclasses import dataclass, field


@dataclass
class _Frame:
    rule: dict
    end: str | None
    scopes: tuple[str, ...]  # name + contentName: what the characters inside carry
    anchor_at_push: int


@dataclass
class Grammar:
    data: dict
    _cache: dict[str, re.Pattern[str]] = field(default_factory=dict)

    def regex(self, source: str) -> tuple[re.Pattern[str], str]:
        """The compiled pattern and its anchor: "G" (only at the anchor), "A" or "" (anywhere)."""
        anchor = ""
        if source.startswith("\\G"):
            anchor, source = "G", source[2:]
        elif source.startswith("\\A"):
            anchor, source = "A", source[2:]
        if source not in self._cache:
            self._cache[source] = re.compile(source)
        return self._cache[source], anchor

    def flatten(self, patterns: list[dict]) -> list[dict]:
        """The rules a `patterns` list stands for, includes resolved (unknown ones are nothing)."""
        out: list[dict] = []
        for pattern in patterns:
            ref = pattern.get("include")
            if ref is None:
                if "match" in pattern or "begin" in pattern:
                    out.append(pattern)
                else:
                    out += self.flatten(pattern.get("patterns", []))
            elif ref.startswith("#"):
                target = self.data["repository"][ref[1:]]
                out += self.flatten([target])
            elif ref == "$self":
                out += self.flatten(self.data["patterns"])
        return out

    def tokenize(self, text: str) -> list[list[tuple[str, ...]]]:
        """For each line, the tuple of scope names of each character."""
        stack: list[_Frame] = []
        result = []
        anchor = -1
        for number, line in enumerate(text.split("\n")):
            scopes, stack, anchor = self._line(line + "\n", number == 0, stack, anchor)
            result.append(scopes[:-1])
        return result

    def _scopes_here(self, stack: list[_Frame]) -> tuple[str, ...]:
        return stack[-1].scopes if stack else ()

    def _line(
        self, line: str, first: bool, stack: list[_Frame], anchor: int
    ) -> tuple[list[tuple[str, ...]], list[_Frame], int]:
        scopes: list[tuple[str, ...]] = [()] * len(line)
        anchor = -1
        pos = 0
        guard = 0
        while pos < len(line):
            guard += 1
            assert guard < 10 * len(line) + 100, f"no progress on {line!r}"
            frame = stack[-1] if stack else None
            rules = self.flatten(frame.rule.get("patterns", []) if frame else self.data["patterns"])
            candidates: list[tuple[int, int, str, dict, re.Match[str]]] = []
            if frame and frame.end is not None:
                pattern, kind = self.regex(frame.end)
                match = self._search(pattern, kind, line, pos, anchor, first)
                if match:
                    last = bool(frame.rule.get("applyEndPatternLast"))
                    candidates.append((match.start(), 1 if last else -1, "end", frame.rule, match))
            for index, rule in enumerate(rules):
                source = rule.get("match") or rule["begin"]
                pattern, kind = self.regex(source)
                match = self._search(pattern, kind, line, pos, anchor, first)
                if match:
                    candidates.append((match.start(), index, "rule", rule, match))
            if not candidates:
                for i in range(pos, len(line)):
                    scopes[i] = self._scopes_here(stack)
                break
            start, _, what, rule, match = min(candidates, key=lambda c: (c[0], c[1]))
            for i in range(pos, start):
                scopes[i] = self._scopes_here(stack)
            here = self._scopes_here(stack)
            if what == "end":
                self._paint(scopes, match, here, rule.get("endCaptures", {}))
                popped = stack.pop()
                anchor = popped.anchor_at_push
                pos = match.end()
                continue
            if "begin" in rule:
                name = (rule["name"],) if "name" in rule else ()
                self._paint(scopes, match, here + name, rule.get("beginCaptures", {}))
                content = (rule["contentName"],) if "contentName" in rule else ()
                end = self._resolve_end(rule, match)
                stack.append(_Frame(rule, end, here + name + content, anchor))
                anchor = match.end()
            else:
                name = (rule["name"],) if "name" in rule else ()
                self._paint(scopes, match, here + name, rule.get("captures", {}))
            if match.end() == match.start():
                pos = match.end() + 1
            else:
                pos = match.end()
        return scopes, stack, anchor

    def _search(
        self, pattern: re.Pattern[str], kind: str, line: str, pos: int, anchor: int, first: bool
    ) -> re.Match[str] | None:
        if kind == "G":
            return pattern.match(line, pos) if pos == anchor else None
        if kind == "A":
            return pattern.match(line, pos) if first and pos == 0 else None
        return pattern.search(line, pos)

    def _resolve_end(self, rule: dict, match: re.Match[str]) -> str:
        return rule["end"]

    def _paint(
        self,
        scopes: list[tuple[str, ...]],
        match: re.Match[str],
        base: tuple[str, ...],
        captures: dict,
    ) -> None:
        for i in range(match.start(), match.end()):
            scopes[i] = base
        for group, spec in captures.items():
            index = int(group)
            if index > (match.re.groups):
                continue
            span = match.span(index)
            if span[0] < 0 or "name" not in spec:
                continue
            for i in range(span[0], span[1]):
                scopes[i] = (*scopes[i], spec["name"])
