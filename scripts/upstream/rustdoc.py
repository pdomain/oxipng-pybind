"""Extract the public surface from upstream rustdoc JSON."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from scripts.upstream.cli_source import UpstreamCliSurface

_TYPE_KINDS = ("struct", "enum", "union", "trait", "type_alias")
_CONSTANT_KINDS = ("constant", "static")
# In precedence order.
_ITEM_KINDS = ("function", *_TYPE_KINDS, *_CONSTANT_KINDS)


@dataclass(frozen=True)
class UpstreamSurface:
    """Relevant upstream declarations."""

    options_fields: list[str]
    enums: dict[str, list[str]]
    functions: list[str]
    types: list[str] = field(default_factory=list)
    constants: list[str] = field(default_factory=list)
    cli: UpstreamCliSurface | None = None


def _index(document: Mapping[str, object]) -> Mapping[str, object]:
    index = document.get("index")
    if not isinstance(index, Mapping):
        raise TypeError("rustdoc JSON index not found")
    return cast("Mapping[str, object]", index)


def _item_mapping(index: Mapping[str, object], item_id: object) -> Mapping[str, object] | None:
    item = index.get(str(item_id))
    return cast("Mapping[str, object]", item) if isinstance(item, Mapping) else None


def _inner(item: Mapping[str, object]) -> Mapping[str, object]:
    inner = item.get("inner")
    return cast("Mapping[str, object]", inner) if isinstance(inner, Mapping) else {}


def _name(item: Mapping[str, object]) -> str | None:
    name = item.get("name")
    return name if isinstance(name, str) else None


def _is_public(item: Mapping[str, object]) -> bool:
    return item.get("visibility") == "public"


def _item_id_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    items = cast("list[object]", value)
    return [str(item) for item in items if isinstance(item, str | int)]


def _public_struct_fields(
    index: Mapping[str, object], struct_item: Mapping[str, object]
) -> list[str]:
    struct = _inner(struct_item).get("struct")
    if not isinstance(struct, Mapping):
        return []
    struct = cast("Mapping[str, object]", struct)
    kind = struct.get("kind")
    if not isinstance(kind, Mapping):
        return []
    kind = cast("Mapping[str, object]", kind)
    plain = kind.get("plain")
    if not isinstance(plain, Mapping):
        return []
    plain = cast("Mapping[str, object]", plain)
    fields = _item_id_list(plain.get("fields"))
    names: list[str] = []
    for field_id in fields:
        field_item = _item_mapping(index, field_id)
        if field_item is None or not _is_public(field_item):
            continue
        name = _name(field_item)
        if name is not None:
            names.append(name)
    return sorted(names)


def _enum_variants(index: Mapping[str, object], enum_item: Mapping[str, object]) -> list[str]:
    enum = _inner(enum_item).get("enum")
    if not isinstance(enum, Mapping):
        return []
    enum = cast("Mapping[str, object]", enum)
    names: list[str] = []
    for variant_id in _item_id_list(enum.get("variants")):
        variant_item = _item_mapping(index, variant_id)
        if variant_item is None:
            continue
        name = _name(variant_item)
        if name is not None:
            names.append(name)
    return names


def _public_items(index: Mapping[str, object]) -> list[tuple[str, str, Mapping[str, object]]]:
    """Return ``(name, kind, item)`` for each public, named item of a tracked kind."""
    found: list[tuple[str, str, Mapping[str, object]]] = []
    for raw_item in index.values():
        if not isinstance(raw_item, Mapping):
            continue
        item = cast("Mapping[str, object]", raw_item)
        name = _name(item)
        kind = next((kind for kind in _ITEM_KINDS if kind in _inner(item)), None)
        if _is_public(item) and name is not None and kind is not None:
            found.append((name, kind, item))
    return found


def public_items_from_rustdoc_json(document: Mapping[str, object]) -> UpstreamSurface:
    """Extract public surface from rustdoc JSON metadata."""
    index = _index(document)
    items = _public_items(index)
    options_fields = next(
        (
            _public_struct_fields(index, item)
            for name, kind, item in reversed(items)
            if kind == "struct" and name == "Options"
        ),
        list[str](),
    )
    enums = {name: _enum_variants(index, item) for name, kind, item in items if kind == "enum"}
    return UpstreamSurface(
        options_fields=sorted(options_fields),
        enums={name: enums[name] for name in sorted(enums)},
        functions=sorted(name for name, kind, _ in items if kind == "function"),
        types=sorted(name for name, kind, _ in items if kind in _TYPE_KINDS),
        constants=sorted(name for name, kind, _ in items if kind in _CONSTANT_KINDS),
    )
