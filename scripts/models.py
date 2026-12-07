"""Generate candidate photos into a private directory, or import reviewed images."""
import argparse
from pathlib import Path

from backend.core.model_catalog import MODELS
from backend.services import prompts

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["generate", "import"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--only", choices=list(MODELS))
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    for slug, (name, subject) in MODELS.items():
        if args.only and args.only != slug:
            continue
        path = args.directory / (slug + ".jpg")
        if args.action == "generate":
            if path.exists():
                print(f"Keeping {path.name}")
                continue
            from backend.services.ai import generate_model
            image = generate_model(prompts.model_reference(subject))
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(image)
            temporary.replace(path)
        else:
            from backend.core.db import import_model
            import_model(slug, name, path.read_bytes())
        print(f"{args.action}: {name}")


if __name__ == "__main__":
    main()
