import unittest

from .qiita import _convert_qiita_images, _convert_qiita_math_fences, _convert_qiita_notes


class ConvertQiitaMathFencesTest(unittest.TestCase):
    def test_converts_math_fence(self):
        source = "before\n\n```math\nx^2 + y^2 = 1\n```\n\nafter\n"
        expected = "before\n\n$$\nx^2 + y^2 = 1\n$$\n\nafter\n"
        self.assertEqual(_convert_qiita_math_fences(source), expected)

    def test_converts_math_fence_in_blockquote(self):
        source = "> ```math\n> x = 1\n> ```\n"
        expected = "> $$\n> x = 1\n> $$\n"
        self.assertEqual(_convert_qiita_math_fences(source), expected)

    def test_does_not_convert_other_code_fences(self):
        source = "```python\nprint('$x$')\n```\n"
        self.assertEqual(_convert_qiita_math_fences(source), source)

    def test_keeps_unclosed_math_fence(self):
        source = "before\n```math\nx = 1\n"
        self.assertEqual(_convert_qiita_math_fences(source), source)


class ConvertQiitaImagesTest(unittest.TestCase):
    def test_quotes_dimensions_in_tables_and_blockquotes(self):
        source = '| <img width=100% height=200 src="image.png" alt="example"> |\n'
        expected = '| <img width="100%" height="200" src="image.png" alt="example"> |\n'
        for prefix in ("", "> "):
            with self.subTest(prefix=prefix):
                self.assertEqual(_convert_qiita_images(prefix + source), prefix + expected)

    def test_preserves_quoted_attributes_and_alt_text(self):
        source = '> <img width="100%" src="image.png" alt="example width=100%">\n'
        self.assertEqual(_convert_qiita_images(source), source)

    def test_preserves_code_examples(self):
        image = '<img width=100% src="image.png" alt="example">'
        for source in (
            f"`{image}`\n",
            f"``{image}``\n",
            f"```html\n{image}\n```\n",
            f"~~~html\n{image}\n~~~\n",
            f"> ```html\n> {image}\n> ```\n",
            f"    {image}\n",
            f"```html\n{image}\n",
        ):
            with self.subTest(source=source):
                self.assertEqual(_convert_qiita_images(source), source)

    def test_preserves_standalone_image_conversion(self):
        source = '<img width=100% src="image.png" alt="example">\n'
        self.assertEqual(_convert_qiita_images(source), "![example](image.png)\n")


class ConvertQiitaNotesTest(unittest.TestCase):
    def test_preserves_markdown_and_note_kinds(self):
        for kind in ("", " info", " warn", " alert"):
            with self.subTest(kind=kind):
                body = "**Theorem**\n\n[reference](https://example.com) and $x$\n"
                result = _convert_qiita_notes(f":::note{kind}\n{body}:::\n")
                self.assertIn(f'qiita-note--{kind.strip() or "info"}', result)
                self.assertIn('markdown="1"', result)
                self.assertIn(body, result)
                self.assertNotIn(":::", result)

    def test_keeps_examples_in_code_fences(self):
        for fence in ("```", "~~~~"):
            source = f"{fence}markdown\n:::note warn\nexample\n:::\n{fence}\n"
            self.assertEqual(_convert_qiita_notes(source), source)

    def test_code_fence_in_note_does_not_end_note(self):
        source = ":::note\n```text\n:::\n```\nafter code\n:::\n"
        result = _convert_qiita_notes(source)
        self.assertIn("```text\n:::\n```\nafter code\n", result)
        self.assertEqual(result.count("</aside>"), 1)

    def test_keeps_unclosed_or_unsupported_notes(self):
        for source in (":::note\nunfinished\n", ":::note unknown\ntext\n:::\n"):
            with self.subTest(source=source):
                self.assertEqual(_convert_qiita_notes(source), source)


if __name__ == "__main__":
    unittest.main()
