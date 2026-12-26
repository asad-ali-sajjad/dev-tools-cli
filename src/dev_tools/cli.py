from __future__ import annotations

import sys
from collections.abc import Callable

from dev_tools.commands import clean_repo, ctx, snap, todo, tree_md

COMMANDS: dict[str, Callable[[list[str] | None], int | None]] = {
    "clean-repo": clean_repo.main,
    "ctx": ctx.main,
    "snap": snap.main,
    "todo": todo.main,
    "tree-md": tree_md.main,
}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in {"-h", "--help"}:
        print("Usage: dev-tools <command> [args]")
        print("Commands: " + ", ".join(sorted(COMMANDS)))
        return 0
    name = args[0]
    handler = COMMANDS.get(name)
    if handler is None:
        print(f"Unknown command: {name}")
        print("Available: " + ", ".join(sorted(COMMANDS)))
        return 2
    result = handler(args[1:])
    return int(result) if isinstance(result, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
