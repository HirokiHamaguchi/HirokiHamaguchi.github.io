import argparse
import json
import re
import sys
import warnings
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode


def maps_url(query: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": query})


def validate_coordinates(lat, lon):
    for field, value, limit in (("lat", lat, 90), ("lon", lon, 180)):
        if type(value) not in (float, int) or not -limit <= value <= limit:
            raise ValueError(f"Invalid {field}: {value!r}")


def parse_coordinates(text: str) -> tuple[float, float]:
    parts = text.replace("，", ",").split(",")
    if len(parts) != 2:
        raise ValueError("緯度, 経度 の順に入力してください。")
    lat, lon = map(float, parts)
    validate_coordinates(lat, lon)
    return lat, lon


def marker_data(talks, locations, *, warn=True):
    # One marker per venue, in order of the first talk there.
    markers = {}
    missing = set()
    for talk in sorted(talks, key=lambda item: item["date"]):
        key = talk.get("location_id")
        if not key and not talk.get("location"):
            continue
        if key not in locations:
            missing.add(key or f"{talk['date']} ({talk.get('location')})")
            continue
        if key in markers:
            continue
        venue = locations[key]
        name = venue.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Missing name for {key} in locations.json")
        validate_coordinates(venue.get("lat"), venue.get("lon"))
        markers[key] = [name, venue["lat"], venue["lon"]]
    if warn and missing:
        warnings.warn(f"Skipped unregistered location_id: {', '.join(sorted(missing))}")
    points = json.dumps(list(markers.values()), indent=2)
    return f"var addressPoints = {points};\n".encode("utf-8")


def write_if_changed(path: Path, data: bytes):
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    temp = Path(tmp.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def talkmap(dirname: str) -> None:
    root = Path(dirname)
    data_dir = root / "gen" / "json"
    talks = json.loads((data_dir / "talks.json").read_text(encoding="utf-8"))
    locations = json.loads((data_dir / "locations.json").read_text(encoding="utf-8"))
    write_if_changed(root / "files/talkmap/org-locations.js", marker_data(talks, locations))


def add_location(root: Path, key: str = "", query: str = "") -> None:
    data_dir = root / "gen" / "json"
    talks = json.loads((data_dir / "talks.json").read_text(encoding="utf-8"))
    path = data_dir / "locations.json"
    original = path.read_bytes()
    locations = json.loads(original)
    candidates = {}
    for talk in sorted(talks, key=lambda item: item["date"]):
        venue = talk.get("location_id")
        if venue and venue not in locations:
            candidates.setdefault(venue, talk.get("location_query") or talk["location"])

    if not key:
        if not candidates:
            print("未登録の会場はありません。")
            return
        for number, (venue, label) in enumerate(candidates.items(), 1):
            print(f"{number}. {label} ({venue})")
        choice = input("会場番号またはID（Enterで中止）: ").strip()
        if not choice:
            return
        choices = {str(i): venue for i, venue in enumerate(candidates, 1)}
        key = choices.get(choice, choice)
        if key not in candidates:
            raise ValueError("一覧から未登録の会場を選択してください。")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", key):
        raise ValueError("IDには半角英小文字、数字、区切りのハイフンを使用してください。")
    if key in locations:
        raise ValueError(f"{key} は登録済みです。")
    search = query.strip() or candidates.get(key)
    if not search:
        raise ValueError("新規のIDには --query で会場名を指定してください。")

    print(f"{search}\n{maps_url(search)}")
    print("Google マップで目的の地点を右クリックし、緯度・経度をクリックしてコピーしてください。")
    while True:
        text = input("緯度, 経度（Enterで中止）: ").strip()
        if not text:
            return
        try:
            lat, lon = parse_coordinates(text)
        except ValueError as exc:
            print(exc)
            continue
        print(f"ピンを確認: {maps_url(f'{lat},{lon}')}")
        name = input(f"地図の表示名 [{search}]: ").strip() or search
        print(f"{key}  {name}  {lat}, {lon}")
        answer = input("保存しますか？ [y: 保存 / r: 座標再入力 / Enter: 中止] ").strip().lower()
        if answer == "r":
            continue
        if answer not in ("y", "yes"):
            return
        break

    locations[key] = {"name": name, "lat": lat, "lon": lon}
    points = marker_data(talks, locations, warn=False)
    if path.read_bytes() != original:
        raise ValueError("操作中に locations.json が変更されました。再実行してください。")
    content = json.dumps(locations, ensure_ascii=False, indent=4) + "\n"
    write_if_changed(path, content.encode("utf-8"))
    write_if_changed(root / "files/talkmap/org-locations.js", points)
    print(f"保存しました: {key}")
    if key not in candidates:
        print(f'talks.json の該当する講演に "location_id": "{key}" を指定してください。')


def main():
    parser = argparse.ArgumentParser(description="講演地図の再生成・会場登録")
    parser.add_argument("--add", nargs="?", const="", metavar="ID", help="会場を1件登録")
    parser.add_argument("--query", help="Google マップで検索する会場名")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.add is None:
        if args.query:
            parser.error("--query は --add と一緒に使ってください。")
        talkmap(str(root))
        return
    try:
        add_location(root, args.add, args.query or "")
    except (EOFError, KeyboardInterrupt):
        print("\n中止しました。")
        return 130
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
