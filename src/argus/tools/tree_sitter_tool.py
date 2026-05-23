"""Tree-sitter AST analysis tool.

Wraps the `tree-sitter-languages` package, which ships pre-built parsers for
30+ languages. Given a file path and content, returns a structural summary the
LLM agents can reason about (function names, classes, imports, function-length
distribution, call sites for risky APIs).
"""

from __future__ import annotations

import json
import threading
from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from argus.core.logging import get_logger

logger = get_logger(__name__)

_parser_lock = threading.Lock()
_parser_cache: dict[str, Any] = {}


def _get_parser(language: str) -> Any:
    """Thread-safe per-language parser cache."""
    with _parser_lock:
        if language not in _parser_cache:
            from tree_sitter_languages import get_parser  # noqa: WPS433 - lazy

            _parser_cache[language] = get_parser(language)
        return _parser_cache[language]


def _text(node: Any, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _find_nodes(root: Any, types: set[str]) -> list[Any]:
    """Depth-first walk yielding nodes whose type is in `types`."""
    out: list[Any] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in types:
            out.append(node)
        # Push children in reverse so we walk in document order.
        for i in range(node.child_count - 1, -1, -1):
            stack.append(node.children[i])
    return out


# Risky API names per language - flagged as call sites worth inspecting.
RISKY_CALLS: dict[str, set[str]] = {
    "python": {
        "eval",
        "exec",
        "compile",
        "pickle.loads",
        "yaml.load",
        "subprocess.call",
        "subprocess.run",
        "os.system",
        "os.popen",
        "shell=True",
    },
    "javascript": {"eval", "Function", "innerHTML", "dangerouslySetInnerHTML", "exec"},
    "typescript": {"eval", "Function", "innerHTML", "dangerouslySetInnerHTML", "exec"},
}

# Function / class node types per language we know about.
NODE_TYPES: dict[str, dict[str, set[str]]] = {
    "python": {
        "function": {"function_definition"},
        "class": {"class_definition"},
        "import": {"import_statement", "import_from_statement"},
        "call": {"call"},
    },
    "javascript": {
        "function": {"function_declaration", "method_definition", "arrow_function"},
        "class": {"class_declaration"},
        "import": {"import_statement"},
        "call": {"call_expression"},
    },
    "typescript": {
        "function": {"function_declaration", "method_definition", "arrow_function"},
        "class": {"class_declaration"},
        "import": {"import_statement"},
        "call": {"call_expression"},
    },
    "go": {
        "function": {"function_declaration", "method_declaration"},
        "class": set(),
        "import": {"import_declaration"},
        "call": {"call_expression"},
    },
    "rust": {
        "function": {"function_item"},
        "class": {"struct_item", "enum_item"},
        "import": {"use_declaration"},
        "call": {"call_expression"},
    },
    "java": {
        "function": {"method_declaration", "constructor_declaration"},
        "class": {"class_declaration"},
        "import": {"import_declaration"},
        "call": {"method_invocation"},
    },
}


def analyze(source: str, language: str) -> dict[str, Any]:
    """Parse the source and return a structural summary."""
    if language not in NODE_TYPES:
        return {
            "language": language,
            "supported": False,
            "reason": f"Language '{language}' not in the tree-sitter analysis set.",
        }

    parser = _get_parser(language)
    src_bytes = source.encode("utf-8")
    tree = parser.parse(src_bytes)
    root = tree.root_node

    types = NODE_TYPES[language]
    function_nodes = _find_nodes(root, types["function"])
    class_nodes = _find_nodes(root, types["class"])
    import_nodes = _find_nodes(root, types["import"])
    call_nodes = _find_nodes(root, types["call"])

    funcs: list[dict[str, Any]] = []
    for fn in function_nodes:
        # Best-effort: identifier child gives us the function name.
        name = None
        for child in fn.children:
            if child.type == "identifier":
                name = _text(child, src_bytes)
                break
        line_count = fn.end_point[0] - fn.start_point[0] + 1
        funcs.append(
            {
                "name": name,
                "start_line": fn.start_point[0] + 1,
                "end_line": fn.end_point[0] + 1,
                "length_lines": line_count,
            }
        )

    classes = [
        {
            "name": next(
                (_text(c, src_bytes) for c in cls.children if c.type == "identifier"),
                None,
            ),
            "start_line": cls.start_point[0] + 1,
        }
        for cls in class_nodes
    ]

    risky = RISKY_CALLS.get(language, set())
    risky_calls = []
    for call in call_nodes:
        text = _text(call, src_bytes)
        head = text.split("(", 1)[0].strip()
        if head in risky:
            risky_calls.append(
                {
                    "name": head,
                    "line": call.start_point[0] + 1,
                    "snippet": text[:120],
                }
            )

    long_funcs = [f for f in funcs if (f["length_lines"] or 0) > 60]

    return {
        "language": language,
        "supported": True,
        "function_count": len(funcs),
        "class_count": len(classes),
        "import_count": len(import_nodes),
        "long_functions": long_funcs,
        "risky_calls": risky_calls,
        "functions": funcs,
        "classes": classes,
        "ast_root_type": root.type,
        "has_errors": root.has_error,
    }


class TreeSitterInput(BaseModel):
    source: str = Field(..., min_length=1)
    language: str = Field(..., min_length=2, max_length=30)


class TreeSitterTool(BaseTool):
    """Parse source code into an AST summary using tree-sitter."""

    name: str = "tree_sitter_tool"
    description: str = (
        "Parse a source file into an AST and return a structural summary: "
        "function list (with line counts), class list, import count, risky API "
        "call sites, and a parse-error flag. Input JSON: `source` (string), "
        "`language` (e.g. python, javascript, typescript, go, rust, java). "
        "Returns JSON."
    )
    args_schema: type[BaseModel] = TreeSitterInput

    def _run(self, **kwargs: Any) -> str:
        try:
            params = TreeSitterInput(**kwargs)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"Invalid input: {exc}"})
        try:
            data = analyze(params.source, params.language)
            return json.dumps(data, indent=2)
        except Exception as exc:  # noqa: BLE001
            logger.warning("tree_sitter_failed", error=str(exc))
            return json.dumps({"error": f"tree-sitter analysis failed: {exc}"})