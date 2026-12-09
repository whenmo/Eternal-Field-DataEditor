import re

_FUNCTION_PATTERN = re.compile(r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(")


def load_lua_function_data(path: str) -> tuple[list[str], dict[str, str]]:
    """Read function names and their descriptions from the Lua reference file."""
    function_names: set[str] = set()
    descriptions_by_function: dict[str, list[str]] = {}
    current_function: str | None = None
    description_lines: list[str] = []

    def save_description():
        if current_function is None:
            return
        description = "\n".join(description_lines).strip()
        if description:
            descriptions = descriptions_by_function.setdefault(
                current_function, []
            )
            if description not in descriptions:
                descriptions.append(description)

    with open(path, "r", encoding="utf-8-sig") as file:
        for line in file:
            line = line.rstrip("\r\n")
            if line.startswith("●"):
                save_description()
                current_function = None
                description_lines = []
                match = _FUNCTION_PATTERN.search(line)
                if match:
                    current_function = match.group(1)
                    function_names.add(current_function)
                continue

            if current_function is not None:
                if line.startswith("=========="):
                    save_description()
                    current_function = None
                    description_lines = []
                else:
                    description_lines.append(line)

    save_description()

    completions: set[str] = set()
    documentation: dict[str, str] = {}
    short_name_descriptions: dict[str, list[tuple[str, str]]] = {}
    for name in function_names:
        completions.add(name)
        if "." in name:
            completions.add(name.rsplit(".", 1)[-1])

    for name, descriptions in descriptions_by_function.items():
        documentation[name] = "\n\n".join(descriptions)
        short_name = name.rsplit(".", 1)[-1]
        if short_name != name:
            short_name_descriptions.setdefault(short_name, []).extend(
                (name, description) for description in descriptions
            )

    for short_name, entries in short_name_descriptions.items():
        distinct_entries = list(dict.fromkeys(entries))
        if len(distinct_entries) == 1:
            documentation[short_name] = distinct_entries[0][1]
        else:
            documentation[short_name] = "\n\n".join(
                f"{name}\n{description}" for name, description in distinct_entries
            )

    return sorted(completions, key=str.casefold), documentation


def load_lua_completions(path: str) -> list[str]:
    """Read function names from declarations in the Lua reference file."""
    return load_lua_function_data(path)[0]
