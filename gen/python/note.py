import re


def convert_note_inline_math(content: str) -> str:
    """Translate note's inline delimiters while preserving HTML code examples."""
    # note uses $${...}$$ inline, whereas MathJax treats $$ as display math.
    # https://www.help-note.com/hc/ja/articles/4410665086873
    parts = re.split(
        r"(<pre\b[^>]*>.*?</pre>|<code\b[^>]*>.*?</code>)",
        content,
        flags=re.DOTALL,
    )

    def convert(match: re.Match[str]) -> str:
        math = rf"\({match[1]}\)"
        # Nested TeX groups must not be interpreted as Liquid interpolation.
        if "{{" in math or "{%" in math:
            return "{% raw %}" + math + "{% endraw %}"
        return math

    for index in range(0, len(parts), 2):
        parts[index] = re.sub(r"\$\$(\{[^\n]*?\})\$\$", convert, parts[index])
    return "".join(parts)
