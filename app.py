from __future__ import annotations

import argparse
import os
from pathlib import Path

from agent import run_openai_agent
from analysis import load_dataset
from report import DEFAULT_QUESTION, build_offline_report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Battery storage performance analysis agent."
    )
    parser.add_argument(
        "--csv",
        default="data.csv",
        help="Path to the battery CSV file. Defaults to data.csv in this folder.",
    )
    parser.add_argument(
        "--question",
        default=DEFAULT_QUESTION,
        help="User prompt for the agent.",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
        help="OpenAI model name for tool-calling mode.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run deterministic local analysis instead of calling the OpenAI API.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    csv_path = Path(args.csv)
    context = load_dataset(csv_path)
    if args.offline:
        print(build_offline_report(context, args.question))
        return
    print(run_openai_agent(context, args.question, model=args.model))


if __name__ == "__main__":
    main()
