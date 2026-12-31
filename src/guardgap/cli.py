"""Command line: list rules, audit a suite, and write the missing tests."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .worker import Worker


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="guardgap", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("rules", help="list the permission rules the agent enforces")
    checking = commands.add_parser("audit", help="find rules whose removal your tests do not notice")
    fixing = commands.add_parser("fix", help="audit, then write proven tests for the gaps")
    for sub in (listing, checking, fixing):
        sub.add_argument("target", help="module:agent, or module:function returning an agent")
        sub.add_argument("--sample", metavar="module:function",
                         help="a no-argument function that builds the agent through TARGET, "
                              "for a TARGET factory that needs arguments")
        sub.add_argument("--no-grants", action="store_true",
                         help="ignore 'this agent must not have that tool' rules")
        sub.add_argument("--json", action="store_true", help="print results as JSON")
    for sub in (checking, fixing):
        sub.add_argument("tests", nargs="+", help="existing pytest files or folders")
        sub.add_argument("--tools-are-fake", action="store_true",
                         help="confirm that running your tests cannot touch real systems")
        sub.add_argument("--timeout", type=float, default=120, help="seconds per suite run")
        sub.add_argument("--isolate", action="store_true",
                         help="use a new process for every suite run (slower)")
    fixing.add_argument("-o", "--output", default="tests/test_guardgap.py")
    fixing.add_argument("--force", action="store_true", help="replace an existing output file")
    fixing.add_argument("--contexts", help="module:mapping of named run contexts to try")
    return parser


def _refusal(args: argparse.Namespace) -> str | None:
    if args.command == "rules":
        return None
    if not args.tools_are_fake:
        return ("This runs your tests with safety rules removed. If they can reach real systems, "
                "a forbidden action could really happen.\nPoint them at fakes, then add "
                "--tools-are-fake.")
    if args.command == "fix" and Path(args.output).exists() and not args.force:
        return f"{args.output} already exists; use --force to replace it."
    return None


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if refusal := _refusal(args):
        print(refusal, file=sys.stderr)
        return 2
    sys.path.insert(0, os.getcwd())
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # show progress even through a pipe
    worker = None
    if args.command != "rules":
        # Both processes load the agent SDK, which can be slow, so let them do it together.
        worker = Worker(args.target, timeout=args.timeout, isolate=args.isolate)
        worker.start()
    try:
        from .commands import run
        from .errors import GuardgapError

        try:
            return run(args, worker)
        except (GuardgapError, ImportError) as error:
            print(f"guardgap: {error}", file=sys.stderr)
            return 2
    finally:
        if worker:
            worker.stop()


if __name__ == "__main__":
    raise SystemExit(main())
