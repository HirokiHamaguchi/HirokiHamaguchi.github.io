import unittest
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from .link_card import (
    replace_standalone_html_urls_with_link_cards,
    replace_standalone_markdown_urls_with_link_cards,
)
from .note import convert_note_inline_math


class _IframeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.attributes: dict[str, str | None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "iframe":
            self.attributes.update(attrs)


class ArticleConversionTest(unittest.TestCase):
    def test_html_link_card_preserves_query_parameters(self):
        for source in (
            '<p>https://example.com/?cls=col1&amp;pkey=10779</p>',
            '<p><a href="https://example.com/?cls=col1&amp;pkey=10779">'
            'https://example.com/?cls=col1&amp;pkey=10779</a></p>',
            '<p>https://example.com/?cls=col1&#38;pkey=10779</p>',
        ):
            with self.subTest(source=source):
                parser = _IframeParser()
                parser.feed(replace_standalone_html_urls_with_link_cards(source))
                embed_url = parser.attributes.get("src")
                self.assertIsNotNone(embed_url)
                target = parse_qs(urlsplit(str(embed_url)).query)["url"][0]
                self.assertEqual(
                    parse_qs(urlsplit(target).query),
                    {"cls": ["col1"], "pkey": ["10779"]},
                )

    def test_markdown_url_is_not_html_decoded(self):
        result = replace_standalone_markdown_urls_with_link_cards(
            "https://example.com/?literal=%26amp%3B\n"
        )
        self.assertIn("literal%3D%2526amp%253B", result)

    def test_note_inline_math_preserves_tex_and_code(self):
        source = r'<p>文書$${T}$$と$${\mathcal{O}(1)}$$。</p>'
        self.assertEqual(
            convert_note_inline_math(source),
            r'<p>文書\({T}\)と\({\mathcal{O}(1)}\)。</p>',
        )
        for tag in ("pre", "code"):
            code = f'<{tag}>$${{T}}$$</{tag}>'
            self.assertEqual(convert_note_inline_math(code), code)
        self.assertEqual(convert_note_inline_math("$$\nx^2\n$$"), "$$\nx^2\n$$")

    def test_note_tex_groups_are_not_liquid_expressions(self):
        self.assertEqual(
            convert_note_inline_math(r"$${{v_1,\dots,v_{2n}}}$$"),
            r"{% raw %}\({{v_1,\dots,v_{2n}}}\){% endraw %}",
        )


if __name__ == "__main__":
    unittest.main()
