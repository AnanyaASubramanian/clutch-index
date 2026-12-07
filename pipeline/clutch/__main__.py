"""Command-line entry point: ``python -m clutch <command>``."""

from __future__ import annotations

import argparse
import logging

from clutch import build, config, download


def cmd_data(args: argparse.Namespace) -> None:
    if not args.skip_download:
        download.download_all(config.SOURCES, config.RAW_DIR)
    con = build.build_database()
    build.write_reports(con)
    print(build.summarize(con))
    con.close()


def cmd_model(args: argparse.Namespace) -> None:
    from clutch.model.train import train_all

    train_all()


def cmd_score(args: argparse.Namespace) -> None:
    from clutch.model.train import score_all

    score_all()


def cmd_export(args: argparse.Namespace) -> None:
    from clutch.metrics.run import build_metrics

    build_metrics()


def main() -> None:
    parser = argparse.ArgumentParser(prog="clutch", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    data = sub.add_parser("data", help="download Cricsheet data and build the database")
    data.add_argument("--skip-download", action="store_true", help="reuse files in data/raw")
    data.set_defaults(func=cmd_data)

    model = sub.add_parser("model", help="train and validate win-probability models")
    model.set_defaults(func=cmd_model)

    score = sub.add_parser(
        "score", help="win probabilities for every ball from the saved model (no retraining)"
    )
    score.set_defaults(func=cmd_score)

    export = sub.add_parser(
        "export", help="leverage, WPA, Clutch Index, robustness check, JSON for the site"
    )
    export.set_defaults(func=cmd_export)

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args.func(args)


if __name__ == "__main__":
    main()
