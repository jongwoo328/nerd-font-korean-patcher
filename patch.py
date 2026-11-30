import argparse
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

from fontTools import subset
from fontTools.merge import Merger
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTCollection, TTFont, TTLibError
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from fontTools.unicodedata import script

PATCHER_IMAGE = "nerdfonts/patcher:4.22.1"
SYLLABLES = range(0xAC00, 0xD7A4)
COMPATIBILITY_JAMO = range(0x3130, 0x3190)
DOUBLE_CELL_HANGUL = set(SYLLABLES) | (set(COMPATIBILITY_JAMO) - {0x3164}) | set(
    range(0x3200, 0x327F)
)
HALFWIDTH_HANGUL = set(range(0xFFA1, 0xFFDD))
MODERN_JAMO = set(range(0x1100, 0x1113)) | set(range(0x1161, 0x1176)) | set(
    range(0x11A8, 0x11C3)
)
DONOR_TABLES = {
    "head", "hhea", "maxp", "OS/2", "hmtx", "cmap", "loca", "glyf", "name",
    "post", "GDEF", "GPOS", "GSUB",
}


def static_ttf(font):
    if "glyf" not in font or "fvar" in font:
        raise ValueError("Expected a static TrueType font with glyf outlines.")
    return font


def style(font):
    face_style = font["name"].getBestSubFamilyName()
    return "Italic" if face_style == "Regular Italic" else face_style


def hangul_face(path, family, base):
    if path.suffix.lower() != ".ttc":
        return TTFont(path)

    with TTCollection(path, lazy=True) as collection:
        matches = [
            index
            for index, face in enumerate(collection.fonts)
            if face["name"].getBestFamilyName() == family and style(face) == style(base)
        ]
    if len(matches) != 1:
        raise ValueError(f"Expected one {family} {style(base)} face in {path}. Found {len(matches)}.")
    return TTFont(path, fontNumber=matches[0])


def hangul_codepoints(codepoints):
    return {codepoint for codepoint in codepoints if script(chr(codepoint)) == "Hang"}


def subset_base(source, output, removed):
    with TTFont(source) as font:
        codepoints = {
            cp for table in font["cmap"].tables
            if table.isUnicode() and table.format != 14
            for cp in table.cmap
        }
        options = subset.Options()
        options.layout_features = ["*"]
        options.name_IDs = ["*"]
        options.name_languages = ["*"]
        options.name_legacy = True
        options.retain_all_variation_sequences = True
        # Keep layout for the remaining text, while the donor supplies Hangul shaping.
        layout_scripts = {
            record.ScriptTag for tag in ("GSUB", "GPOS")
            if tag in font and font[tag].table.ScriptList
            for record in font[tag].table.ScriptList.ScriptRecord
        }
        options.layout_scripts = sorted(layout_scripts - {"hang"})
        options.glyph_names = True
        subsetter = subset.Subsetter(options=options)
        subsetter.populate(unicodes=codepoints - removed)
        subsetter.subset(font)
        font.save(output)


def patch_icons(source, directory, image, *, single_width_glyphs):
    patcher = os.environ.get("NERD_FONTS_PATCHER")
    if not patcher and not shutil.which("docker"):
        raise ValueError("Docker is required to add Nerd Fonts icons. Use --skip-patch to replace Hangul without adding icons.")
    inputs = directory / "in"
    outputs = directory / "out"
    inputs.mkdir()
    outputs.mkdir()
    staged_font = inputs / "source.ttf"
    shutil.copyfile(source, staged_font)
    flags = ["--complete", "--careful", "--quiet", "--no-progressbars"]
    if single_width_glyphs:
        flags.append("--single-width-glyphs")
    if patcher:
        command = ["fontforge", "--script", patcher, *flags, "--outputdir", outputs, staged_font]
    else:
        command = [
            "docker", "run", "--rm", "-v", f"{inputs}:/in", "-v", f"{outputs}:/out",
            image, *flags,
        ]
    subprocess.run(command, check=True)
    fonts = list(outputs.glob("*.ttf"))
    if len(fonts) != 1:
        raise ValueError(f"Expected one patched TTF, found {len(fonts)}.")
    return fonts[0]


def subset_donor(font, codepoints, layout):
    for tag in set(font.keys()) - DONOR_TABLES - {"GlyphOrder"}:
        del font[tag]
    options = subset.Options()
    options.hinting = False
    options.layout_features = ["*"] if layout else []
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)


def private_use(codepoint):
    return (
        0xE000 <= codepoint <= 0xF8FF
        or 0xF0000 <= codepoint <= 0xFFFFD
        or 0x100000 <= codepoint <= 0x10FFFD
    )


def split_width_aliases(font, wide, narrow):
    by_glyph = {}
    for codepoint, name in font.getBestCmap().items():
        width_group = 2 if codepoint in wide else 1 if codepoint in narrow else 0
        by_glyph.setdefault(name, {}).setdefault(width_group, []).append(codepoint)

    glyf = font["glyf"]
    metrics = font["hmtx"].metrics
    unicode_tables = [
        table for table in font["cmap"].tables if table.isUnicode() and table.format != 14
    ]
    for name, groups in by_glyph.items():
        for width_group in sorted(groups)[1:]:
            # Several codepoints can share one outline but require different advances.
            alias = f"{name}.cell{width_group}"
            while alias in glyf:
                alias += "_"
            glyf[alias] = deepcopy(glyf[name])
            metrics[alias] = metrics[name]
            for table in unicode_tables:
                for codepoint in groups[width_group]:
                    if codepoint in table.cmap:
                        table.cmap[codepoint] = alias


def set_centered_advance(font, codepoints, width):
    cmap = font.getBestCmap()
    glyf = font["glyf"]
    metrics = font["hmtx"].metrics
    names = sorted({cmap[cp] for cp in codepoints})
    component_names = {
        component.glyphName
        for name in glyf.keys()
        if glyf[name].isComposite()
        for component in glyf[name].components
    }
    source_names = {}
    for name in names:
        advance, _ = metrics[name]
        if not otRound((width - advance) / 2) or not glyf[name].numberOfContours:
            continue
        if name not in component_names and not glyf[name].isComposite():
            continue
        outline_name = name + ".originalWidth"
        while outline_name in metrics:
            outline_name += "_"
        source_names[name] = outline_name
        metrics[outline_name] = metrics[name]

    # Existing composites must still see the original geometry of each component.
    if source_names:
        for name in glyf.keys():
            glyph = glyf[name]
            if glyph.isComposite():
                for component in glyph.components:
                    component.glyphName = source_names.get(component.glyphName, component.glyphName)

    for name in names:
        advance, lsb = metrics[name]
        glyph = glyf[name]
        shift = otRound((width - advance) / 2) if glyph.numberOfContours else 0
        if name in source_names:
            outline_name = source_names[name]
            glyf[outline_name] = glyf[name]
            component = GlyphComponent()
            component.glyphName = outline_name
            component.x = shift
            component.y = 0
            component.flags = 0
            replacement = Glyph()
            replacement.numberOfContours = -1
            replacement.components = [component]
            glyf[name] = replacement
        elif shift:
            glyph.coordinates.translate((shift, 0))
        metrics[name] = (width, lsb + shift)


def rename(font, family):
    names = font["name"]
    face_style = style(font)
    legacy_style = names.getDebugName(2) or face_style
    legacy_family = family
    if face_style != legacy_style:
        legacy_family = f"{family} {face_style.removesuffix(' ' + legacy_style)}"
    postscript = re.sub(r"[^A-Za-z0-9-]", "", f"{family}-{face_style}")
    if not postscript.partition("-")[0] or len(postscript) > 63:
        raise ValueError("Family must produce a nonempty PostScript name of at most 63 characters.")
    version = names.getDebugName(5) or "Version 1.0"
    replacements = {
        1: legacy_family, 2: legacy_style, 3: f"{version};{postscript}",
        4: f"{family} {face_style}", 6: postscript, 16: family, 17: face_style,
        18: f"{family} {face_style}", 21: family, 22: face_style,
    }
    existing_ids = {record.nameID for record in names.names}
    for record in names.names:
        if record.nameID in replacements:
            record.string = replacements[record.nameID]
    for name_id in (1, 2, 3, 4, 6, 16, 17):
        if name_id not in existing_ids:
            names.setName(replacements[name_id], name_id, 3, 1, 0x409)


def verify(result, base, filtered_base, hangul_advances, icons, cell):
    mapping = result.getBestCmap()
    original = base.getBestCmap()
    retained = filtered_base.getBestCmap()
    korean = set(hangul_advances)
    expected_base = set(original) - korean
    if set(retained) != expected_base:
        raise ValueError("Base subsetting changed the expected non-Hangul coverage.")
    if set(mapping) != expected_base | korean | icons:
        raise ValueError("The merged Unicode map differs from the expected coverage.")
    widths = result["hmtx"]
    if any(widths[mapping[cp]] != base["hmtx"][original[cp]] for cp in expected_base):
        raise ValueError("A non-Hangul base advance or side bearing changed.")
    expected_advances = hangul_advances | dict.fromkeys(icons, cell)
    for cp, expected in expected_advances.items():
        actual = widths[mapping[cp]][0]
        if actual != expected:
            raise ValueError(f"U+{cp:04X} has advance {actual}, expected {expected}.")
    for tag in ("GSUB", "GPOS"):
        if tag in filtered_base and filtered_base[tag].table.FeatureList:
            original_features = {record.FeatureTag for record in filtered_base[tag].table.FeatureList.FeatureRecord}
            merged_features = {record.FeatureTag for record in result[tag].table.FeatureList.FeatureRecord}
            if not original_features <= merged_features:
                raise ValueError(f"Original {tag} features are missing from the merged font.")


def build(args):
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".font-build-", dir=args.output.parent) as temp:
        work = Path(temp).resolve()
        with TTFont(args.base_font) as base, hangul_face(args.hangul_font, args.hangul_family, base) as donor:
            static_ttf(base)
            static_ttf(donor)
            original = base.getBestCmap()
            if not set(range(0x20, 0x7F)).issubset(original):
                raise ValueError("The base input does not cover printable ASCII.")
            cell = base["hmtx"][original[0x20]][0]
            if cell <= 0 or any(base["hmtx"][original[cp]][0] != cell for cp in range(0x20, 0x7F)):
                raise ValueError("Expected a single base advance across printable ASCII.")
            base_hangul = hangul_codepoints(original)
            korean = hangul_codepoints(donor.getBestCmap())
            required_hangul = base_hangul | set(SYLLABLES) | MODERN_JAMO | set(range(0x3131, 0x3164))
            missing = required_hangul - korean
            if missing:
                sample = ", ".join(f"U+{cp:04X}" for cp in sorted(missing)[:12])
                raise ValueError(f"Hangul font is missing {len(missing)} required codepoints: {sample}")

            upem = base["head"].unitsPerEm
            icons = set()
            icon_glyphs = 0
            merge_inputs = []
            if not args.skip_patch:
                icon_path = work / "icons.ttf"
                patched = patch_icons(
                    args.base_font, work, args.patcher_image,
                    single_width_glyphs=args.single_width_glyphs,
                )
                with TTFont(patched) as symbols:
                    static_ttf(symbols)
                    icons = {cp for cp in symbols.getBestCmap().keys() - original.keys() if private_use(cp)}
                    if not icons:
                        raise ValueError("No new Private Use Area icons found in the patched font.")
                    subset_donor(symbols, icons, layout=False)
                    scale_upem(symbols, upem)
                    set_centered_advance(symbols, icons, cell)
                    symbols.save(icon_path)
                    icon_glyphs = symbols["maxp"].numGlyphs
                merge_inputs.append(icon_path)

            subset_donor(donor, korean, layout=True)
            scale_upem(donor, upem)
            donor_cmap = donor.getBestCmap()
            donor_widths = donor["hmtx"]
            hangul_advances = {cp: donor_widths[donor_cmap[cp]][0] for cp in korean}
            if args.fit_hangul_to_grid:
                wide_hangul = korean & DOUBLE_CELL_HANGUL
                narrow_hangul = korean & HALFWIDTH_HANGUL
                split_width_aliases(donor, wide_hangul, narrow_hangul)
                set_centered_advance(donor, wide_hangul, 2 * cell)
                set_centered_advance(donor, narrow_hangul, cell)
                hangul_advances.update(dict.fromkeys(wide_hangul, 2 * cell))
                hangul_advances.update(dict.fromkeys(narrow_hangul, cell))
            donor.save(work / "hangul.ttf")

            base_path = args.base_font
            if base_hangul:
                base_path = work / "base-without-hangul.ttf"
                subset_base(args.base_font, base_path, base_hangul)

            with TTFont(base_path) as filtered_base:
                total_glyphs = filtered_base["maxp"].numGlyphs + icon_glyphs + donor["maxp"].numGlyphs
                if total_glyphs > 65535:
                    raise ValueError(f"The combined fonts require {total_glyphs} glyphs. Static TTF supports at most 65535.")
            merger = Merger()
            # The resulting terminal font uses horizontal metrics.
            merger.options.drop_tables = ["vhea", "vmtx", "VORG"]
            result = merger.merge([base_path, *merge_inputs, work / "hangul.ttf"])
            for tag in ("name", "STAT"):
                if tag in base:
                    result[tag] = deepcopy(base[tag])
            for field in ("ascent", "descent", "lineGap"):
                setattr(result["hhea"], field, getattr(base["hhea"], field))
            for field in ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "fsSelection", "xAvgCharWidth"):
                setattr(result["OS/2"], field, getattr(base["OS/2"], field))
            result["post"].isFixedPitch = base["post"].isFixedPitch
            result["OS/2"].recalcUnicodeRanges(result)
            rename(result, args.family)
            output = work / "result.ttf"
            result.save(output)
            with TTFont(output) as written, TTFont(base_path) as filtered_base:
                verify(written, base, filtered_base, hangul_advances, icons, cell)
            output.replace(args.output)
    icon_summary = f"{len(icons)} icons"
    if args.skip_patch:
        retained = sum(private_use(cp) for cp in original)
        icon_summary = f"{retained} retained PUA codepoints"
    width_summary = "Hangul advances preserved"
    if args.fit_hangul_to_grid:
        width_summary = f"Hangul fitted to {2 * cell}/{cell} unit advances"
    print(
        f"{args.output} — {icon_summary}, {len(korean)} Hangul codepoints, ASCII advance {cell}, {width_summary}",
        flush=True,
    )


def build_with_context(args):
    try:
        build(args)
    except (OSError, TTLibError, ValueError, subprocess.CalledProcessError) as error:
        raise ValueError(f"{args.base_font}: {error}") from error


def main():
    parser = argparse.ArgumentParser(description="Replace Hangul and optionally add Nerd Fonts icons to a static TTF.")
    parser.add_argument(
        "--base-font", "--monolisa", type=Path, action="append", required=True,
        help="Base static TTF. Repeat to build multiple styles",
    )
    parser.add_argument(
        "--hangul-font", "--sarasa", type=Path, action="append", required=True,
        help="Hangul TTF or TTC. Specify one to share, or one per base in the same order",
    )
    parser.add_argument(
        "--hangul-family", "--sarasa-family",
        help="Family to select in each Hangul font collection (required for TTC)",
    )
    parser.add_argument(
        "--skip-patch", action="store_true",
        help="Skip Nerd Fonts patching and keep any existing icons in the base",
    )
    parser.add_argument(
        "--single-width-glyphs", action="store_true",
        help="Fit newly patched Nerd Fonts icons into one cell",
    )
    parser.add_argument(
        "--fit-hangul-to-grid", action="store_true",
        help="Fit full-width Hangul to two ASCII cells and half-width Hangul to one",
    )
    parser.add_argument("--patcher-image", default=PATCHER_IMAGE, help="Override the default Nerd Fonts patcher image")
    parser.add_argument("--family", required=True, help="Output font family")
    parser.add_argument(
        "--output", type=Path, action="append", required=True,
        help="New TTF to write. Specify one per input font in the same order",
    )
    parser.add_argument("--jobs", type=int, default=1, help="Maximum concurrent font builds (default: 1)")
    parser.add_argument("--extended-jamo", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if len(args.hangul_font) not in (1, len(args.base_font)):
        parser.error("Specify one shared --hangul-font or one per --base-font.")
    if any(path.suffix.lower() == ".ttc" for path in args.hangul_font) and not (args.hangul_family or "").strip():
        parser.error("--hangul-family is required when --hangul-font is a TTC file.")
    if args.jobs < 1:
        parser.error("--jobs must be at least 1.")
    if len(args.output) != len(args.base_font):
        parser.error("Specify one --output per --base-font.")
    if any(path.suffix.lower() != ".ttf" for path in args.output):
        parser.error("--output must end with .ttf")
    outputs = {path.resolve() for path in args.output}
    if len(outputs) != len(args.output):
        parser.error("Each --output path must be unique.")
    inputs = {path.resolve() for path in [*args.base_font, *args.hangul_font]}
    if outputs & inputs:
        parser.error("Output must be different from the source files.")

    hangul_fonts = args.hangul_font
    if len(hangul_fonts) == 1:
        hangul_fonts = hangul_fonts * len(args.base_font)
    builds = [
        argparse.Namespace(**(vars(args) | {"base_font": base, "hangul_font": hangul, "output": output}))
        for base, hangul, output in zip(args.base_font, hangul_fonts, args.output, strict=True)
    ]
    workers = min(args.jobs, len(builds))
    try:
        if workers == 1:
            for build_args in builds:
                build_with_context(build_args)
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                list(pool.map(build_with_context, builds))
    except (OSError, ValueError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
