"""Explicit format routing shared by both CLIs. Never retry a failed native job as SVG."""


def add_backend(parser):
    parser.add_argument("--backend", choices=("illustrator", "svg"),
                        help="Defaults to Illustrator unless --output ends in .svg")


def select_backend(parser, args):
    suffix = args.output.suffix.lower() if args.output else None
    backend = args.backend or ("svg" if suffix == ".svg" else "illustrator")
    expected = ".svg" if backend == "svg" else ".ai"
    if suffix is not None and suffix != expected:
        parser.error(f"{backend} requires a {expected} output")
    if backend == "svg" and args.delivery_plan:
        parser.error("--delivery-plan verifies saved Illustrator documents only")
    return backend
