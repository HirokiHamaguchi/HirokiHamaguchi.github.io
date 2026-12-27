import json
import os
from typing import Callable

import pandas as pd


def talks(dirname: str, html_escape: Callable[[str], str]):
    with open(os.path.join(dirname, "json/talks.json"), "r", encoding="utf-8") as file:
        data = json.load(file)

    # Validate translations before overwriting any generated pages.
    for item in data:
        for field in ("title_en", "venue_en", "location_en"):
            if field in item:
                assert isinstance(item[field], str) and item[field].strip(), field
        if "authors_en" in item:
            assert isinstance(item["authors_en"], list) and len(
                item["authors_en"]
            ) == len(item["authors"]), "authors_en must match the original author list"
            assert all(
                isinstance(name, str) and name.strip() for name in item["authors_en"]
            ), "authors_en must contain nonempty names"

    talks = pd.DataFrame(data)

    for row, item in talks.iterrows():
        md_filename = str(item.date) + "-" + item.url_slug + ".md"
        html_filename = str(item.date) + "-" + item.url_slug

        md = '---\ntitle: "' + item.title + '"'

        md += "\nauthors: '" + ", ".join(item.authors) + "'"

        # Keep the original display text independent of the map's location_id.
        for field in ("title_en", "authors_en", "venue_en", "location_en"):
            value = item.get(field)
            if isinstance(value, list):
                value = ", ".join(value)
            if isinstance(value, str):
                md += "\n" + field + ": " + json.dumps(value, ensure_ascii=False)

        md += "\ncollection: talks" + "\n"

        if len(str(item.type)) > 3:
            md += 'type: "' + item.type + '"\n'
        else:
            md += 'type: "Talk"\n'

        md += "permalink: /talks/" + html_filename + "\n"

        if len(str(item.venue)) > 3:
            md += 'venue: "' + item.venue + '"\n'

        if len(str(item.date)) > 3:
            md += "date: " + str(item.date) + "\n"

        if len(str(item.location)) > 3:
            md += 'location: "' + str(item.location) + '"\n'

        if len(str(item.poster_url)) > 3:
            md += "poster_url: " + str(item.poster_url) + "\n"

        if len(str(item.slide_url)) > 3:
            md += "slide_url: " + str(item.slide_url) + "\n"

        # Explicit excerpts keep link labels bilingual on listings and detail pages.
        links_ja = []
        links_en = []
        for field, label_ja, label_en in (
            ("talk_url", "発表ページ", "Link to the Page"),
            ("poster_url", "ポスターをダウンロード", "Download the Poster"),
            ("slide_url", "スライドをダウンロード", "Download the Slides"),
        ):
            url = item.get(field)
            if isinstance(url, str) and url:
                links_ja.append(f"[{label_ja}]({url})")
                links_en.append(f"[{label_en}]({url})")
        md += "excerpt: " + json.dumps(" \\| ".join(links_ja), ensure_ascii=False) + "\n"
        md += "excerpt_en: " + json.dumps(" \\| ".join(links_en), ensure_ascii=False) + "\n"
        md += "---\n\n{% include page-excerpt.html %}\n"

        if "description" in item:
            md += html_escape(item.description) + "\n"

        md_filename = os.path.basename(md_filename)
        print(md_filename)
        with open(
            os.path.join(dirname, "../_talks/" + md_filename),
            "w",
            encoding="utf-8",
            newline="\n",
        ) as f:
            f.write(md)


def main():
    print("Run from gen_all.py")


if __name__ == "__main__":
    main()
