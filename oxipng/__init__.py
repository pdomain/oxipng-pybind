"""Python facade for the native oxipng extension."""

import inspect
from enum import Enum
from typing import TYPE_CHECKING, ClassVar, cast

from . import _pyoxipng_compat as _compat


class Interlacing(Enum):
    """PNG interlacing behavior."""

    keep = "keep"
    off = "off"
    on = "on"

    if TYPE_CHECKING:
        Off: "ClassVar[_compat.DeprecatedAlias]"
        Adam7: "ClassVar[_compat.DeprecatedAlias]"


# Deprecated pyoxipng names are declared in the class and assigned here: Astroid
# 4.0.x recurses on the descriptors inside an Enum body.
Interlacing.Off = _compat.DeprecatedAlias("off")
Interlacing.Adam7 = _compat.DeprecatedAlias("on")


class StripChunks(Enum):
    """Metadata stripping behavior."""

    none = "none"
    safe = "safe"
    all = "all"

    @staticmethod
    def strip(
        names: "_compat.StableIterable[str]",
    ) -> "_compat.CompatStripChunks":
        """Create a strip-chunk option for explicit PNG chunk names."""
        return _compat.strip_chunks(names)

    @staticmethod
    def keep(
        names: "_compat.StableIterable[str]",
    ) -> "_compat.CompatStripChunks":
        """Create a keep-chunk option for explicit PNG chunk names."""
        return _compat.keep_chunks(names)

    def __call__(self) -> "StripChunks":
        """Create a deprecated pyoxipng-compatible factory."""
        _compat.warn_pyoxipng_compat()
        return self


class Deflater(Enum):
    """DEFLATE backend."""

    libdeflater = "libdeflater"
    zopfli = "zopfli"


class Deflaters:
    """DEFLATE option factories."""

    @staticmethod
    def libdeflater(compression: "int" = 11) -> "_compat.CompatDeflater":
        """Create a libdeflater option with an explicit compression level."""
        return _compat.libdeflater(compression)

    @staticmethod
    def zopfli(iterations: "int" = 15) -> "_compat.CompatDeflater":
        """Create a zopfli option with an explicit iteration count."""
        return _compat.zopfli(iterations)


class FilterStrategy(Enum):
    """PNG row filter strategy."""

    none = "none"
    sub = "sub"
    up = "up"
    average = "average"
    paeth = "paeth"
    minsum = "minsum"
    entropy = "entropy"
    bigrams = "bigrams"
    bigent = "bigent"
    brute = "brute"

    @staticmethod
    def predefined(
        filters: "_compat.StableIterable[object]",
    ) -> "_compat.PredefinedFilters":
        """Create a predefined row-filter sequence."""
        return _compat.predefined_filters(filters)


class RowFilter(Enum):
    """PNG row filter names."""

    _none = "none"
    _sub = "sub"
    _up = "up"
    _average = "average"
    _paeth = "paeth"
    _minsum = "minsum"
    _entropy = "entropy"
    _bigrams = "bigrams"
    _bigent = "bigent"
    _brute = "brute"

    if TYPE_CHECKING:
        none: "ClassVar[_compat.DeprecatedAlias]"
        sub: "ClassVar[_compat.DeprecatedAlias]"
        up: "ClassVar[_compat.DeprecatedAlias]"
        average: "ClassVar[_compat.DeprecatedAlias]"
        paeth: "ClassVar[_compat.DeprecatedAlias]"
        minsum: "ClassVar[_compat.DeprecatedAlias]"
        entropy: "ClassVar[_compat.DeprecatedAlias]"
        bigrams: "ClassVar[_compat.DeprecatedAlias]"
        bigent: "ClassVar[_compat.DeprecatedAlias]"
        brute: "ClassVar[_compat.DeprecatedAlias]"
        NoOp: "ClassVar[_compat.DeprecatedAlias]"
        Sub: "ClassVar[_compat.DeprecatedAlias]"
        Up: "ClassVar[_compat.DeprecatedAlias]"
        Average: "ClassVar[_compat.DeprecatedAlias]"
        Paeth: "ClassVar[_compat.DeprecatedAlias]"
        MinSum: "ClassVar[_compat.DeprecatedAlias]"
        Entropy: "ClassVar[_compat.DeprecatedAlias]"
        Bigrams: "ClassVar[_compat.DeprecatedAlias]"
        BigEnt: "ClassVar[_compat.DeprecatedAlias]"
        Brute: "ClassVar[_compat.DeprecatedAlias]"


RowFilter.none = _compat.DeprecatedAlias("none")
RowFilter.sub = _compat.DeprecatedAlias("sub")
RowFilter.up = _compat.DeprecatedAlias("up")
RowFilter.average = _compat.DeprecatedAlias("average")
RowFilter.paeth = _compat.DeprecatedAlias("paeth")
RowFilter.minsum = _compat.DeprecatedAlias("minsum")
RowFilter.entropy = _compat.DeprecatedAlias("entropy")
RowFilter.bigrams = _compat.DeprecatedAlias("bigrams")
RowFilter.bigent = _compat.DeprecatedAlias("bigent")
RowFilter.brute = _compat.DeprecatedAlias("brute")
RowFilter.NoOp = _compat.DeprecatedAlias("none")
RowFilter.Sub = _compat.DeprecatedAlias("sub")
RowFilter.Up = _compat.DeprecatedAlias("up")
RowFilter.Average = _compat.DeprecatedAlias("average")
RowFilter.Paeth = _compat.DeprecatedAlias("paeth")
RowFilter.MinSum = _compat.DeprecatedAlias("minsum")
RowFilter.Entropy = _compat.DeprecatedAlias("entropy")
RowFilter.Bigrams = _compat.DeprecatedAlias("bigrams")
RowFilter.BigEnt = _compat.DeprecatedAlias("bigent")
RowFilter.Brute = _compat.DeprecatedAlias("brute")


class BitDepth(Enum):
    """Raw image bit depth."""

    one = 1
    two = 2
    four = 4
    eight = 8
    sixteen = 16


def _color_type_call(
    self: "ColorType",
    transparent: (
        "int | tuple[int, int, int] | list[tuple[int, int, int] | tuple[int, int, int, int]] | None"
    ) = None,
    *,
    bit_depth: "int | BitDepth" = BitDepth.eight,
) -> "_compat.CompatColorType":
    """Create a pyoxipng-compatible color descriptor; emits DeprecationWarning."""
    return _compat.color_type_call(self, transparent, bit_depth=bit_depth)


class ColorType(Enum):
    """Raw image color type."""

    grayscale = "grayscale"
    rgb = "rgb"
    indexed = "indexed"
    grayscale_alpha = "grayscale_alpha"
    rgba = "rgba"

    __call__ = _color_type_call


if TYPE_CHECKING:
    from collections.abc import Callable

    from .__init__ import (
        OptimizationResult,
        PngError,
        RawImage,
    )

    _analyze = cast("Callable[..., OptimizationResult]", None)
    _optimize = cast("Callable[..., None]", None)
    _optimize_from_memory = cast("Callable[..., bytes]", None)
else:
    from _oxipng import (
        OptimizationResult,
        PngError,
        RawImage,
    )
    from _oxipng import (
        analyze as _analyze,
    )
    from _oxipng import (
        optimize as _optimize,
    )
    from _oxipng import (
        optimize_from_memory as _optimize_from_memory,
    )


def _set_signature(function: object, signature: "inspect.Signature") -> None:
    """Attach a native signature to a Python wrapper."""
    setattr(function, "__signature__", signature)  # noqa: B010


# Reuse native PyO3 text signatures. Astroid 4.0.x can recurse while
# transforming large inline inspect.Signature(parameters=[...]) literals.
_SUPPORTED_ANALYZE_SIGNATURE = inspect.signature(_analyze)
_SUPPORTED_OPTIMIZE_SIGNATURE = inspect.signature(_optimize)
_SUPPORTED_OPTIMIZE_FROM_MEMORY_SIGNATURE = inspect.signature(_optimize_from_memory)


_SUPPORTED_ANALYZE_ORDER = tuple(_SUPPORTED_ANALYZE_SIGNATURE.parameters)
_SUPPORTED_OPTIMIZE_ORDER = tuple(_SUPPORTED_OPTIMIZE_SIGNATURE.parameters)
# optimize_from_memory has always validated color_type_reduction after idat_recoding.
_names = [
    name
    for name in _SUPPORTED_OPTIMIZE_FROM_MEMORY_SIGNATURE.parameters
    if name != "color_type_reduction"
]
_names.insert(_names.index("idat_recoding") + 1, "color_type_reduction")
_SUPPORTED_OPTIMIZE_FROM_MEMORY_ORDER = tuple(_names)
del _names


def analyze(input: "object", **options: "object") -> "OptimizationResult":
    """Return PNG optimization sizes without writing output."""
    _compat.check_options(options, _SUPPORTED_ANALYZE_ORDER)
    return _analyze(input, **options)


_set_signature(analyze, _SUPPORTED_ANALYZE_SIGNATURE)
_compat.describe_options(analyze, _SUPPORTED_ANALYZE_SIGNATURE)


def optimize(input: "object", output: "object | None" = None, **options: "object") -> "None":
    """Optimize a PNG file on disk."""
    _compat.check_options(options, _SUPPORTED_OPTIMIZE_ORDER)
    return _optimize(input, output, **options)


_set_signature(optimize, _SUPPORTED_OPTIMIZE_SIGNATURE)
_compat.describe_options(optimize, _SUPPORTED_OPTIMIZE_SIGNATURE)


def optimize_from_memory(data: "object", **options: "object") -> "bytes":
    """Optimize PNG bytes in memory."""
    _compat.check_options(options, _SUPPORTED_OPTIMIZE_FROM_MEMORY_ORDER)
    return _optimize_from_memory(data, **options)


_set_signature(optimize_from_memory, _SUPPORTED_OPTIMIZE_FROM_MEMORY_SIGNATURE)
_compat.describe_options(optimize_from_memory, _SUPPORTED_OPTIMIZE_FROM_MEMORY_SIGNATURE)

__all__ = [
    "BitDepth",
    "ColorType",
    "Deflater",
    "Deflaters",
    "FilterStrategy",
    "Interlacing",
    "OptimizationResult",
    "PngError",
    "RawImage",
    "RowFilter",
    "StripChunks",
    "analyze",
    "optimize",
    "optimize_from_memory",
]
