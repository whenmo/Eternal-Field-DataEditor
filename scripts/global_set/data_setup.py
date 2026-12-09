import json
import os
from copy import deepcopy

from scripts.global_set.app_set import PATH_CARD_DATA, PATH_CONFIG, PATH_DATA
from scripts.global_set.card_data_set import CardDataSet
from scripts.global_set.config_set import (
    DEFAULT_CONFIG,
    DEFAULT_LUA,
    FONT_SIZE_DEFAULT,
    FONT_SIZE_MAX,
    FONT_SIZE_MIN,
    LEGACY_DEFAULT_LUA,
)

DEFAULT_CARD_DATA = {
    "typ": {
        "default": "monstyp",
        "mapping": {
            "monstyp": {
                "display": "造物卡",
                "default": "0x1",
                "options": {"0x1": "子类型 N/A"},
            },
            "calltyp": {
                "display": "启迪卡",
                "default": "0x2",
                "options": {
                    "0x2": "消耗",
                    "0x12": "速攻",
                    "0x22": "永续",
                    "0x42": "装备",
                },
            },
            "banetyp": {
                "display": "灾祸卡",
                "default": "0x8",
                "options": {
                    "0x4": "消耗",
                    "0x24": "永续",
                    "0x84": "反击",
                },
            },
            "areatyp": {
                "display": "领域卡",
                "default": "0x8",
                "options": {"0x8": "子类型 N/A"},
            },
        },
    },
    "life": {
        "display": "生命",
        "default": "0",
        "range": {"N/A": "0", "min": "5", "max": "40"},
    },
    "cost": {
        "display": "费用",
        "default": "0",
        "range": {"min": "0", "max": "10"},
    },
    "atk": {
        "display": "ATK",
        "default": "0",
        "range": {"?": "-2", "min": "0", "max": "20"},
    },
    "move_point": {
        "display": "行动点",
        "default": "0",
        "range": {"min": "0", "max": "5"},
    },
    "from": {
        "display": "阵营",
        "default": "0x0",
        "mapping": {
            "0x0": "N/A",
            "0x1": "极境",
            "0x2": "深渊",
            "0x4": "天灾",
            "0x8": "文明",
            "0x10": "异界",
            "0x20": "自然",
        },
    },
    "race": {
        "display": "种族",
        "default": "0x0",
        "mapping": {
            "0x0": "N/A",
            "0x1": "龙",
            "0x2": "魔法师",
            "0x4": "天使",
            "0x8": "恶魔",
        },
    },
    "setcode": {
        "default": "0x0",
        "mapping": {
            "-1": "自定义",
            "0x0": "字段 N/A",
            "0x1": "正义盟军",
            "0x2": "次世代",
            "0x1002": "真次世代",
            "0x4": "亚马逊",
            "0x5": "秘仪之力",
            "0x6": "暗黑界",
        },
    },
}


def _merge_defaults(data: dict, defaults: dict) -> dict:
    merged = deepcopy(defaults)
    for key, value in data.items():
        if (
            key in defaults
            and isinstance(value, dict)
            and isinstance(defaults[key], dict)
        ):
            merged[key] = _merge_defaults(value, defaults[key])
        else:
            merged[key] = value
    return merged


def _is_valid_card_data(data: dict) -> bool:
    try:
        card_data = CardDataSet(data)
        typ_default, typ_mapping = card_data.get_typ_data()
        if typ_default not in typ_mapping:
            return False
        for typ_data in typ_mapping.values():
            options = typ_data["options"]
            if not isinstance(options, dict) or not options:
                return False

        _, setcode_options = card_data.get_setcode_data()
        if not setcode_options:
            return False
        for key in ("life", "cost", "atk", "move_point", "from", "race"):
            _, mapping, default = card_data.get_combobox_data(key)
            if not mapping or default not in mapping:
                return False
        return True
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def _normalize_config(config: dict) -> dict:
    normalized = _merge_defaults(config, DEFAULT_CONFIG)
    history = normalized["DATABASE_HISTORY"]
    if not isinstance(history, dict):
        history = deepcopy(DEFAULT_CONFIG["DATABASE_HISTORY"])
    else:
        history_paths = history.get("history_paths")
        if not isinstance(history_paths, list) or not all(
            isinstance(path, str) for path in history_paths
        ):
            history["history_paths"] = []
        max_record = history.get("max_record")
        if not isinstance(max_record, int) or max_record < 0:
            history["max_record"] = DEFAULT_CONFIG["DATABASE_HISTORY"]["max_record"]
    normalized["DATABASE_HISTORY"] = history

    if normalized["LUA_DEFAULT"] == LEGACY_DEFAULT_LUA:
        normalized["LUA_DEFAULT"] = DEFAULT_LUA
    elif not isinstance(normalized["LUA_DEFAULT"], str):
        normalized["LUA_DEFAULT"] = DEFAULT_CONFIG["LUA_DEFAULT"]
    if normalized["HIDE_ILLEGAL"] not in (0, 1):
        normalized["HIDE_ILLEGAL"] = DEFAULT_CONFIG["HIDE_ILLEGAL"]
    font_size = normalized["FONT_SIZE"]
    if not isinstance(font_size, int):
        font_size = FONT_SIZE_DEFAULT
    normalized["FONT_SIZE"] = max(FONT_SIZE_MIN, min(font_size, FONT_SIZE_MAX))
    if normalized["INTERNAL_SCRIPT_EDITOR"] not in (0, 1):
        normalized["INTERNAL_SCRIPT_EDITOR"] = DEFAULT_CONFIG[
            "INTERNAL_SCRIPT_EDITOR"
        ]
    return normalized


def _load_json_file(path: str):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"資料檔案無效，將重新建立預設內容: {path}\n{e}")
        return None


def _write_json_file(path: str, data: dict):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def ensure_data_directory():
    """Create missing or invalid application data files without discarding valid settings."""
    os.makedirs(PATH_DATA, exist_ok=True)

    if os.path.exists(PATH_CONFIG):
        config = _load_json_file(PATH_CONFIG)
        if isinstance(config, dict):
            normalized_config = _normalize_config(config)
        else:
            normalized_config = deepcopy(DEFAULT_CONFIG)
    else:
        config = None
        normalized_config = deepcopy(DEFAULT_CONFIG)
    if normalized_config != config:
        _write_json_file(PATH_CONFIG, normalized_config)

    if os.path.exists(PATH_CARD_DATA):
        card_data = _load_json_file(PATH_CARD_DATA)
        if isinstance(card_data, dict):
            normalized_card_data = _merge_defaults(card_data, DEFAULT_CARD_DATA)
            if not _is_valid_card_data(normalized_card_data):
                normalized_card_data = deepcopy(DEFAULT_CARD_DATA)
        else:
            normalized_card_data = deepcopy(DEFAULT_CARD_DATA)
    else:
        card_data = None
        normalized_card_data = deepcopy(DEFAULT_CARD_DATA)
    if normalized_card_data != card_data:
        _write_json_file(PATH_CARD_DATA, normalized_card_data)
