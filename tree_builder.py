from pathlib import Path

from folder_reader import should_ignore, validate_folder_path


def build_tree_node(path: Path, root_path: Path):
    relative_path = path.relative_to(root_path)

    if path.is_file():
        return {
            "name": path.name,
            "relative_path": str(relative_path),
            "type": "file",
            "extension": path.suffix.lower(),
            "size": path.stat().st_size,
        }

    children = []

    for child in sorted(path.iterdir(), key=lambda item: (item.is_file(), item.name.lower())):
        if should_ignore(child):
            continue

        children.append(
            build_tree_node(child, root_path)
        )

    return {
        "name": path.name,
        "relative_path": str(relative_path) if str(relative_path) != "." else "",
        "type": "folder",
        "children": children,
    }


def build_file_tree(folder_name: str):
    folder_path = validate_folder_path(folder_name)

    tree = build_tree_node(folder_path, folder_path)

    return {
        "folder_name": folder_name,
        "tree": tree,
    }
