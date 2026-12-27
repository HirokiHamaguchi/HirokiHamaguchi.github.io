import http.client
import json
import re
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Callable

from PIL import Image

from .link_card import replace_standalone_markdown_urls_with_link_cards

_IMG_ATTR_PATTERN = re.compile(
    r'([a-zA-Z_:][\w:.-]*)\s*=\s*("[^"]*"|\'[^\']*\'|[^\s"\'>]+)'
)
_MATH_FENCE_START_PATTERN = re.compile(
    r"^(?P<prefix>(?:[ \t]*>[ \t]?)*[ \t]*)(?P<fence>`{3,})math[ \t]*(?P<newline>\r?\n?)$"
)
_FENCE_END_PATTERN = re.compile(
    r"^(?P<prefix>(?:[ \t]*>[ \t]?)*[ \t]*)(?P<fence>`{3,})[ \t]*(?P<newline>\r?\n?)$"
)
_CODE_FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_NOTE_START_PATTERN = re.compile(r"^:::note(?:[ \t]+(info|warn|alert))?[ \t]*$")
_IMAGE_FENCE_PATTERN = re.compile(r"^(?:[ \t]*>[ \t]?)*[ \t]*(`{3,}|~{3,})(.*)$")
_IMAGE_OR_CODE_PATTERN = re.compile(
    r"(?P<code>(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`))"
    r'''|(?P<img><img\b(?:[^<>"']|"[^"]*"|'[^']*')*>)''',
    re.IGNORECASE,
)


def _convert_qiita_images(content: str) -> str:
    """Quote image dimensions in tables and blockquotes without changing examples."""
    def quote_dimension(match: re.Match[str]) -> str:
        name, value = match.groups()
        if name.lower() in {"width", "height"} and not value.startswith(('"', "'")):
            return f'{name}="{value}"'
        return match.group(0)

    def normalize_image(match: re.Match[str]) -> str:
        if match.group("code") is not None:
            return match.group(0)
        # kramdown rejects unquoted percentage dimensions such as width=100%.
        # https://kramdown.gettalong.org/syntax.html#html-spans
        return _IMG_ATTR_PATTERN.sub(quote_dimension, match.group(0))

    result: list[str] = []
    code_fence = ""
    for line in content.splitlines(keepends=True):
        fence = _IMAGE_FENCE_PATTERN.fullmatch(line.rstrip("\r\n"))
        if fence is not None:
            marker, suffix = fence.groups()
            if not code_fence:
                code_fence = marker
            elif (
                marker[0] == code_fence[0]
                and len(marker) >= len(code_fence)
                and not suffix.strip()
            ):
                code_fence = ""
            result.append(line)
        elif code_fence or line.startswith(("    ", "\t")):
            result.append(line)
        else:
            normalized = _IMAGE_OR_CODE_PATTERN.sub(normalize_image, line)
            result.append(_convert_img_line_to_markdown_if_needed(normalized))
    return "".join(result)


def _convert_qiita_notes(content: str) -> str:
    """Render top-level Qiita notes while preserving Markdown inside them."""
    # Qiita's note syntax: https://qiita.com/Qiita/items/c686397e4a0f4f11683d
    lines = content.splitlines(keepends=True)
    result: list[str] = []
    note_lines: list[str] | None = None
    note_kind = "info"
    code_fence = ""

    for line in lines:
        stripped = line.rstrip("\r\n")
        fence = _CODE_FENCE_PATTERN.fullmatch(stripped)
        if fence is not None:
            marker, suffix = fence.groups()
            if not code_fence:
                code_fence = marker
            elif (
                marker[0] == code_fence[0]
                and len(marker) >= len(code_fence)
                and not suffix.strip()
            ):
                code_fence = ""
            (result if note_lines is None else note_lines).append(line)
            continue

        start = _NOTE_START_PATTERN.fullmatch(stripped) if not code_fence else None
        if note_lines is None and start is not None:
            note_lines = [line]
            note_kind = start.group(1) or "info"
        elif note_lines is not None and not code_fence and stripped.strip() == ":::":
            # Explicit Markdown parsing keeps links, emphasis and formulas in the box.
            if result and result[-1].strip():
                result.append("\n")
            result.append(
                f'<aside class="qiita-note qiita-note--{note_kind}" markdown="1">\n'
            )
            result.extend(note_lines[1:])
            result.append("</aside>\n")
            note_lines = None
        else:
            (result if note_lines is None else note_lines).append(line)

    # An unclosed note must not swallow the remainder of an article.
    if note_lines is not None:
        result.extend(note_lines)
    return "".join(result)


def _parse_img_attributes(line: str) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for key, raw_value in _IMG_ATTR_PATTERN.findall(line):
        value = raw_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        attributes[key] = value
    return attributes


def _convert_img_line_to_markdown_if_needed(line: str) -> str:
    line_without_newline = line.rstrip("\n")
    if not (
        line_without_newline.startswith("<img") and line_without_newline.endswith(">")
    ):
        return line

    attrs = _parse_img_attributes(line_without_newline)
    src = attrs.get("src", "")
    alt = attrs.get("alt", "")

    if not src:
        return line

    converted = f"![{alt}]({src})"
    if line.endswith("\n"):
        converted += "\n"
    return converted


def _convert_qiita_math_fences(content: str) -> str:
    """Convert Qiita's ```math blocks to kramdown display math blocks."""
    lines = content.splitlines(keepends=True)
    result: list[str] = []
    index = 0

    while index < len(lines):
        start = _MATH_FENCE_START_PATTERN.match(lines[index])
        if start is None:
            result.append(lines[index])
            index += 1
            continue

        closing_index = index + 1
        while closing_index < len(lines):
            end = _FENCE_END_PATTERN.match(lines[closing_index])
            if (
                end is not None
                and end.group("prefix") == start.group("prefix")
                and len(end.group("fence")) >= len(start.group("fence"))
            ):
                break
            closing_index += 1

        # Keep malformed input unchanged instead of turning the rest of the post
        # into a math block.
        if closing_index == len(lines):
            result.extend(lines[index:])
            break

        prefix = start.group("prefix")
        result.append(f'{prefix}$${start.group("newline")}')
        result.extend(lines[index + 1 : closing_index])
        end = _FENCE_END_PATTERN.match(lines[closing_index])
        assert end is not None
        result.append(f'{prefix}$${end.group("newline")}')
        index = closing_index + 1

    return "".join(result)


def _wrap_unique_code_fence_with_liquid_raw(
    content: str,
    unique_fence_prefix: str,
    liquid_error_message: str,
) -> str:
    match_count = content.count(unique_fence_prefix)
    if match_count == 0:
        return content

    if match_count != 1:
        print(
            f"[WARN] Liquid raw-wrap skipped: expected 1 match, got {match_count}. "
            f"prefix={unique_fence_prefix.splitlines()[0]}"
        )
        return content

    block_start = content.find(unique_fence_prefix)
    if block_start == -1:
        return content

    if "{% raw %}" in content[max(0, block_start - 200) : block_start]:
        return content

    block_end = content.find("\n```", block_start + 3)
    if block_end == -1:
        print(
            "[WARN] Liquid raw-wrap skipped: closing code fence not found. "
            f"prefix={unique_fence_prefix.splitlines()[0]}"
        )
        return content

    insert_before = f"<!-- AUTO-FIX: {liquid_error_message} -->\n{{% raw %}}\n"
    content = content[:block_start] + insert_before + content[block_start:]

    block_end_after_insert = block_end + len(insert_before)
    closing_fence_end = block_end_after_insert + len("\n```")
    insert_after = "\n{% endraw %}"
    content = content[:closing_fence_end] + insert_after + content[closing_fence_end:]

    return content


def _apply_liquid_error_fixes(content: str) -> str:
    content = _wrap_unique_code_fence_with_liquid_raw(
        content,
        "```C++:differentKey.cpp\n#include <iostream>\n#include <map>\n#include <vector>",
        'Liquid syntax error (line 831): Expected end_of_string but found comma in "&#123;&#123;key_a, 4&#125;&#125;"',
    )
    content = _wrap_unique_code_fence_with_liquid_raw(
        content,
        "```tex\n% \\XeTeXLinkBoxを使う例\n\\href{https://hirokihamaguchi.github.io/}{%",
        "Liquid syntax error (line 27): Tag '&#123;%' was not properly terminated with regexp: /\\%\\}/",
    )
    return content


def _transform_qiita_markdown(content: str, title: str = "") -> str:
    transformed = _convert_qiita_images(content)
    transformed = _convert_qiita_math_fences(transformed)
    transformed = _convert_qiita_notes(transformed)
    transformed = _map_qiita_prose(transformed, _convert_qiita_html_blocks)
    transformed = _map_qiita_prose(transformed, _convert_qiita_inline_math)
    transformed = _map_qiita_prose(
        transformed, lambda text: _convert_qiita_heading_links(text, title)
    )
    transformed = _apply_liquid_error_fixes(transformed)
    transformed = replace_standalone_markdown_urls_with_link_cards(transformed)
    return transformed


def _convert_qiita_heading_links(content: str, title: str) -> str:
    # The title lives in the layout, so its TOC entry cannot use a body heading ID.
    if title:
        content = re.sub(
            r"\[([^\]\n]+)\]\(#[^)\n]+\)",
            lambda m: f"[{m[1]}](#article-title)" if m[1] == title else m[0],
            content,
        )
    # Smart typography turns -- into an en dash before automatic IDs are made.
    # Explicit IDs retain the fragment identifiers used by these existing links.
    return re.sub(
        r"^(#{1,6} )(Fenchel--(?:Young Inequality|Moreau Theorem))[ \t]*$",
        lambda m: f"{m[1]}{m[2]} {{#{m[2].lower().replace(' ', '-')}}}",
        content,
        flags=re.MULTILINE,
    )


def _map_qiita_prose(content: str, transform: Callable[[str], str]) -> str:
    """Apply a conversion outside fenced, indented and inline code examples."""
    result: list[str] = []
    prose: list[str] = []
    fence = ""
    math_block = False

    def flush() -> None:
        text = "".join(prose)
        # Splitting retains the delimiters, so code examples are copied verbatim.
        parts = re.split(r"(`+)(?!`)", text)
        position = 0
        while position < len(parts):
            result.append(transform(parts[position]))
            position += 1
            if position >= len(parts):
                break
            marker = parts[position]
            closing = next(
                (i for i in range(position + 2, len(parts), 2) if parts[i] == marker),
                None,
            )
            if closing is None:
                result.append(marker)
                position += 1
            else:
                result.append("".join(parts[position : closing + 1]))
                position = closing + 1
        prose.clear()

    for line in content.splitlines(keepends=True):
        match = _IMAGE_FENCE_PATTERN.fullmatch(line.rstrip("\r\n"))
        if match is not None:
            flush()
            marker, suffix = match.groups()
            if not fence:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not suffix.strip():
                fence = ""
            result.append(line)
        elif fence:
            flush()
            result.append(line)
        elif re.fullmatch(r"(?:[ \t]*>[ \t]?)*[ \t]*\$\$[ \t]*", line.rstrip("\r\n")):
            flush()
            math_block = not math_block
            result.append(line)
        elif math_block:
            result.append(line)
        elif line.startswith(("    ", "\t")):
            flush()
            result.append(line)
        else:
            prose.append(line)
    flush()
    return "".join(result)


def _convert_qiita_inline_math(content: str) -> str:
    """Let kramdown protect TeX before Markdown can consume its punctuation."""
    # kramdown's native inline math uses $$, unlike Qiita's single dollars.
    # https://kramdown.gettalong.org/syntax.html#math-blocks
    pattern = re.compile(
        r'(?P<display>\$\$.*?\$\$)|(?P<html><[^>\n]+>)'
        r'|(?P<inline>(?<![\\$])\$(?!\$)(?:\\.|[^$\\\n])+?(?<!\\)\$)',
        re.DOTALL,
    )

    def convert(match: re.Match[str]) -> str:
        if match.group("inline") is None:
            return match.group(0)
        math = match.group(0)[1:-1]
        # Table parsing precedes inline math. Equivalent TeX commands prevent
        # literal pipes from splitting a formula into separate table cells.
        math = math.replace(r"\|", r"\Vert ").replace("|", r"\vert ")
        # Qiita authors escape Markdown stars even inside TeX (e.g. f^\*).
        math = math.replace(r"\*", "*")
        result = f"$${math}$$"
        prefix = content[: match.start()].rsplit("\n", 1)[-1]
        suffix = content[match.end() :].split("\n", 1)[0]
        # Only a formula-only line needs a span to prevent block-math parsing.
        if (
            re.fullmatch(r"(?:[ \t]*>[ \t]?)*[ \t]*(?:[-+*] |\d+[.)] )?", prefix)
            and not suffix.strip()
        ):
            return f"<span>{result}</span>"
        return result

    return pattern.sub(convert, content)


def _convert_qiita_html_blocks(content: str) -> str:
    """Keep embedded HTML intact and give collapsible bodies block boundaries."""
    # HTML bodies need explicit parsing modes when parse_block_html is enabled.
    # https://kramdown.gettalong.org/syntax.html#html-blocks
    original = content
    content = re.sub(
        r'(<blockquote\b[^>]*\bclass="twitter-tweet"[^>]*)(>.*?</blockquote>)',
        lambda m: f'\n\n{m[1]} markdown="0"{m[2]}\n\n',
        content,
        flags=re.DOTALL,
    )
    content = re.sub(r"[ \t]*<details>[ \t]*", '\n\n<details markdown="1">\n\n', content)
    content = re.sub(r"[ \t]*</details>[ \t]*", "\n\n</details>\n\n", content)
    content = re.sub(
        r"[ \t]*<summary>(.*?)</summary>[ \t]*",
        lambda m: f'\n\n<summary markdown="span">{m[1]}</summary>\n\n',
        content,
        flags=re.DOTALL,
    )
    # Some exports put a div directly after summary; its contents are Markdown.
    content = content.replace("<div>", '\n\n<div markdown="1">\n\n')
    content = content.replace("</div>", "\n\n</div>\n\n")
    if content != original:
        content = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", content)
        # A preceding protected code fence already contributes its final newline.
        if content.startswith("\n\n") and original.startswith("\n") and not original.startswith("\n\n"):
            content = content[1:]
    # Repair only the malformed nested URL form, without touching valid links.
    return re.sub(r"\]\(\((https?://[^\s()]+)\)\)", r"](\1)", content)


def _extract_thumbnail_url(rendered_body: str) -> str:
    target = 'data-canonical-src="'
    start = rendered_body.find(target)
    if start == -1:
        return ""
    start += len(target)
    end = rendered_body.find('"', start)
    if end == -1:
        return ""
    return rendered_body[start:end]


def _download_image(url: str):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            image_data = response.read()
        return Image.open(BytesIO(image_data))
    except Exception as e:
        print(f"[WARN] Failed to download thumbnail: {url} ({e})")
        return None


def _ensure_webp_thumbnail(thumbnail_url: str, webp_path: Path) -> bool:
    # An article can replace its image without changing the date or image URL.
    image = _download_image(thumbnail_url)
    if image is None:
        return webp_path.exists()

    try:
        buffer = BytesIO()
        image.save(buffer, "WEBP", quality=85)
        data = buffer.getvalue()
        if not webp_path.exists() or webp_path.read_bytes() != data:
            webp_path.write_bytes(data)
        return True
    except (OSError, ValueError) as e:
        print(f"[WARN] Failed to save webp: {webp_path} ({e})")
        return webp_path.exists()


def qiita(dirname: str, html_escape: Callable[[str], str]):
    USER_ID = "hari64"
    project_root = Path(dirname).parent
    posts_dir = project_root / "_posts"
    thumbnails_dir = project_root / "images" / "thumbnails"
    thumbnails_dir.mkdir(parents=True, exist_ok=True)

    # Assume that the number of items is less than 100
    PAGE = "1"
    PAR_PAGE = "100"

    conn = http.client.HTTPSConnection("qiita.com", 443)
    conn.request(
        "GET",
        "/api/v2/users/" + USER_ID + "/items?page=" + PAGE + "&per_page=" + PAR_PAGE,
    )
    res = conn.getresponse()
    if res.reason != "OK":
        print(res.status, res.reason)
        conn.close()
        raise Exception("Failed to get data from Qiita")

    data = res.read().decode("utf-8")
    jsonStr = json.loads(data)
    for num in range(len(jsonStr)):
        created_at = jsonStr[num]["created_at"]
        title = html_escape(jsonStr[num]["title"])
        date = created_at[:10]

        body = jsonStr[num]["rendered_body"]
        thumbnail_url = _extract_thumbnail_url(body)

        webp_filename = str(date) + "-thumbnail.webp"
        webp_path = thumbnails_dir / webp_filename
        webp_rel_path = "/images/thumbnails/" + webp_filename

        thumbnail = ""
        if thumbnail_url and _ensure_webp_thumbnail(thumbnail_url, webp_path):
            thumbnail = webp_rel_path

        md = '---\ntitle: "' + title + '"'

        md += """\npermalink: /blog/""" + date

        md += "\ndate: " + str(date)

        md += "\nthumbnail: " + thumbnail

        md += "\n---"

        # Check if Qiita.md exists in the external QiitaArticles folder
        # Folder name may be like "20250827_ColorTile", matching "20250827*" pattern
        qiita_articles_dir = Path("c:\\Users\\hirok\\Documents\\QiitaArticles")
        date_without_dash = date.replace("-", "")
        qiita_md_path = None

        assert qiita_articles_dir.exists()
        matching_folders = list(qiita_articles_dir.glob(f"{date_without_dash}*"))
        if len(matching_folders) == 1:
            qiita_md_path = matching_folders[0] / "Qiita.md"
            with open(qiita_md_path, "r", encoding="utf-8") as f:
                md += "\n" + _transform_qiita_markdown(f.read(), title)
        elif len(matching_folders) == 0:
            md += "\n\n" + "[Link to Qiita](" + jsonStr[num]["url"] + ")" + "\n"
        else:
            raise Exception(
                f"Multiple matching folders found for date {date_without_dash} in {qiita_articles_dir}"
            )

        # Windows reserves '?' in filenames. Keep the original title in the page.
        filename_title = title.translate(str.maketrans(" /:?", "---？"))
        md_filename = f"{date}-{filename_title}.md"

        with open(posts_dir / md_filename, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)

    conn.close()


def main():
    print("Run from gen_all.py")


if __name__ == "__main__":
    main()
