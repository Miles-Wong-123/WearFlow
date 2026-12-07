"""Generate candidate photos into a private directory, or import reviewed images."""
import argparse
from pathlib import Path

from backend.services import prompts

CATALOG = [
    ("child", "幼儿", "一名四岁儿童"),
    ("boy", "男孩", "一名八岁男孩"),
    ("girl", "女孩", "一名八岁女孩"),
    ("young-man", "青年男性", "一名二十五岁男性"),
    ("young-woman", "青年女性", "一名二十五岁女性"),
    ("middle-man", "中年男性", "一名四十八岁男性"),
    ("middle-woman", "中年女性", "一名四十八岁女性"),
    ("older-man", "老年男性", "一名七十岁男性"),
    ("older-woman", "老年女性", "一名七十岁女性"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["generate", "import"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--only", choices=[row[0] for row in CATALOG])
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    for slug, name, subject in CATALOG:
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
