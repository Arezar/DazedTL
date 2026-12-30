"""Optional pixel limits for translated message bodies, never for commands."""

from collections.abc import Callable
from dataclasses import dataclass

from .codec import _INLINE, _MAX_LINES


@dataclass(frozen=True)
class Window:
    measure: Callable[[str], float]
    width: int
    rows: int
    substitutions: dict[str, str]

    @classmethod
    def from_font(cls, font, size, width, height, line_height, substitutions):
        from PIL import ImageFont

        if not all(v and v > 0 for v in (size, width, height, line_height)) or not font:
            raise ValueError(
                "Supply a font, positive size, width, height and line height in pixels"
            )
        if height < line_height or not isinstance(substitutions, dict):
            raise ValueError("Check window height and substitutions")
        face = ImageFont.truetype(str(font), size)

        def measure(text):
            left, top, right, bottom = face.getbbox(text)
            if bottom - top > line_height:
                raise ValueError("Glyphs exceed line height")
            return max(right, face.getlength(text)) - min(0, left)

        return cls(
            measure, width, min(_MAX_LINES, height // line_height), substitutions
        )

    def wrap(self, text, block):
        def visible(match):
            if match[1] == "C":
                return ""
            value = self.substitutions.get(match[0])
            if not isinstance(value, str) or not value or not value.isprintable():
                raise ValueError(
                    f"{block['id']}: supply a displayed value for {match[0]}"
                )
            return value

        lines = []

        def fits(line, final):
            prefix = block["left"] if not lines else ("　" if block["speaker"] else "")
            rendered = (
                prefix + _INLINE.sub(visible, line) + (block["right"] if final else "")
            )
            return self.measure(rendered) <= self.width

        # Only replace ordinary spaces. Protected commands stay attached to the
        # surrounding word and nonbreaking spaces remain nonbreaking.
        paragraphs = text.split("\n")
        for index, paragraph in enumerate(paragraphs):
            words = paragraph.split(" ")
            line = words[0]
            for i, word in enumerate(words[1:], 1):
                candidate = line + " " + word
                final = index == len(paragraphs) - 1 and i == len(words) - 1
                if line.strip() and word and not fits(candidate, final):
                    if not fits(line, False):
                        raise ValueError(f"{block['id']}: word exceeds window width")
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            if not fits(line, index == len(paragraphs) - 1):
                raise ValueError(f"{block['id']}: word exceeds window width")
            lines.append(line)
            if len(lines) > self.rows:
                raise ValueError(f"{block['id']}: needs more than {self.rows} lines")
        return "\n".join(lines)
