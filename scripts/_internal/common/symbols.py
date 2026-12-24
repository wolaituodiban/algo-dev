"""Normalize mathematical symbols shared by formalizations and proposals."""

import re
import unicodedata


MATH_SPAN = re.compile(r"\$([^$]+)\$")
LATEX_SYMBOLS = {
    "epsilon": "ε",
    "delta": "δ",
    "ell": "ℓ",
    "varphi": "φ",
    "kappa": "κ",
    "gamma": "γ",
    "mu": "μ",
}
PSEUDOCODE_LATEX_SYMBOLS = {
    **LATEX_SYMBOLS,
    "alpha": "α",
    "beta": "β",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "iota": "ι",
    "lambda": "λ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
}
STYLE_COMMAND = re.compile(
    r"\\(widehat|widetilde|mathcal|mathbb|mathbf)\s*\{?\s*([A-Za-z])\s*\}?",
)
SUBSCRIPT_RUN = re.compile(r"[₀₁₂₃₄₅₆₇₈₉]+")
SUBSCRIPT_DIGITS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def canonical_variable(value: str) -> str:
    math_spans = MATH_SPAN.findall(value)
    symbol = math_spans[0] if math_spans else value.strip()
    symbol = symbol.split("=", 1)[0]
    for name, glyph in LATEX_SYMBOLS.items():
        symbol = symbol.replace("\\" + name, glyph)
    return symbol.strip().strip("$`").replace(" ", "").replace("\\{", "{").replace("\\}", "}")


def variable_symbol_parts(value: str) -> list[str]:
    value = canonical_variable(value)
    parts = []
    start = 0
    depth = 0
    for index, character in enumerate(value):
        if character in "([{":
            depth += 1
        elif character in ")]}":
            depth = max(0, depth - 1)
        elif character == "," and depth == 0:
            parts.append(value[start:index])
            start = index + 1
    parts.append(value[start:])
    return [
        re.split(r"\\in\b|∈", part, maxsplit=1)[0].strip()
        for part in parts
        if part.strip()
    ]


def normalize_pseudocode_text(value: str) -> str:
    for name, glyph in PSEUDOCODE_LATEX_SYMBOLS.items():
        value = value.replace("\\" + name, glyph)
    value = STYLE_COMMAND.sub(lambda match: f"{match.group(1)}_{match.group(2)}", value)
    value = value.replace("^\\downarrow", "↓").replace("^\\uparrow", "↑")
    value = value.replace("\\downarrow", "↓").replace("\\uparrow", "↑")
    value = value.replace("\\_", "_")
    value = value.replace("\\left", "").replace("\\right", "")
    for command in ("lvert", "rvert", "vert"):
        value = value.replace("\\" + command, "|")
    for command in ("lVert", "rVert", "Vert"):
        value = value.replace("\\" + command, "‖")
    value = value.replace("{", "").replace("}", "")
    value = SUBSCRIPT_RUN.sub(
        lambda match: "_" + match.group(0).translate(SUBSCRIPT_DIGITS),
        value,
    )
    styled = []
    for character in value:
        name = unicodedata.name(character, "")
        plain = unicodedata.normalize("NFKD", character)
        style = None
        if "MATHEMATICAL" in name and re.fullmatch(r"[A-Za-z]", plain):
            if "SCRIPT" in name:
                style = "mathcal"
            elif "DOUBLE-STRUCK" in name:
                style = "mathbb"
            elif "BOLD" in name:
                style = "mathbf"
        styled.append(f"{style}_{plain}" if style else character)
    value = unicodedata.normalize("NFKD", "".join(styled))
    value = re.sub(r"([A-Za-z])\u0302", r"widehat_\1", value)
    return re.sub(r"([A-Za-z])\u0303", r"widetilde_\1", value)
