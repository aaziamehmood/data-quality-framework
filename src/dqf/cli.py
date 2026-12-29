"""Command line entry point: python -m dqf.cli <command>"""
import argparse

from .config import dataset_names


def main() -> None:
    p = argparse.ArgumentParser(prog="dqf")
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("batch", help="run the batch pipeline")
    b.add_argument("dataset", nargs="?", choices=dataset_names())
    s = sub.add_parser("stream", help="run the streaming pipeline")
    s.add_argument("--resume", action="store_true", help="continue the last stream from its checkpoint")
    s.add_argument("--stop-after", type=int, help="stop after this many batches in total")
    sub.add_parser("accuracy", help="measure detection accuracy with known errors")
    sub.add_parser("benchmark", help="run the scalability test")
    args = p.parse_args()
    if args.command == "batch":
        from .batch import run_batch

        for name in [args.dataset] if args.dataset else dataset_names():
            run_batch(name)
    elif args.command == "stream":
        from .streaming import run_stream

        run_stream(args.resume, args.stop_after)
    elif args.command == "accuracy":
        from .accuracy import run_accuracy

        run_accuracy()
    else:
        from .benchmark import run_benchmark

        run_benchmark()


if __name__ == "__main__":
    main()
