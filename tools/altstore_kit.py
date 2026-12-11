#!/usr/bin/env python3
"""AltStore PAL 配信の補助スクリプト（標準ライブラリのみ）。

サブコマンド:
  permissions <IshPlus.app | xxx.xcarchive>
      アプリの entitlement と Info.plist の UsageDescription から
      source JSON 用の appPermissions を出力する（インストール時の照合と完全一致させるため）。
      注意: xcarchive は Development 署名なので aps-environment の値は development だが、
      appPermissions はキー名だけを並べるので影響しない。

  adp-status <ADP_ID>
      GET https://api.altstore.io/adps/<ADP_ID> の結果を表示する（読み取りのみ）。

  adp-fetch <ADP_ID> <出力ディレクトリ>
      downloadURL があれば ADP をダウンロードして展開する。manifest.json は一切変更しない。

  version-entry --adp-dir DIR --release-base-url URL --version 1.0.0 --build 20
                [--date ISO8601] [--notes TEXT] [--min-os 26.2]
                [--source source.staging.json --write]
      ADP の中身から versions 用のエントリ（size と assetURLs を含む）を作る。
      --write を付けると --source の apps[0].versions の先頭に追加して保存する。
      GitHub Releases はフォルダ構造を保てないので、assetURLs で各ファイルの URL を指定する。
      assetURLs のキーは「拡張子を除いたファイル名」（AltStore FAQ の仕様）。

外部への書き込み（GitHub へのアップロード、AltStore への登録・送信）はこのスクリプトでは行わない。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import plistlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

API = "https://api.altstore.io"
IGNORED_ENTITLEMENTS = {
    "application-identifier",
    "com.apple.developer.team-identifier",
    "get-task-allow",
    "keychain-access-groups",
}


def find_app(path: Path) -> Path:
    if path.suffix == ".app":
        return path
    if path.suffix == ".xcarchive":
        apps = list((path / "Products" / "Applications").glob("*.app"))
        if len(apps) == 1:
            return apps[0]
    sys.exit(f".app が見つかりません: {path}")


def cmd_permissions(args: argparse.Namespace) -> None:
    app = find_app(Path(args.path))
    info = plistlib.loads((app / "Info.plist").read_bytes())
    privacy = {k: v for k, v in sorted(info.items()) if k.startswith("NS") and k.endswith("UsageDescription")}
    out = subprocess.run(
        ["codesign", "-d", "--entitlements", ":-", str(app)], capture_output=True, check=True
    ).stdout
    ents = plistlib.loads(out) if out.strip() else {}
    entitlements = sorted(k for k in ents if k not in IGNORED_ENTITLEMENTS)
    print(json.dumps({"entitlements": entitlements, "privacy": privacy}, ensure_ascii=False, indent=2))


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "altstore-kit"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def cmd_adp_status(args: argparse.Namespace) -> None:
    print(json.dumps(get_json(f"{API}/adps/{args.adp_id}"), ensure_ascii=False, indent=2))


def cmd_adp_fetch(args: argparse.Namespace) -> None:
    info = get_json(f"{API}/adps/{args.adp_id}")
    url = info.get("downloadURL")
    if not url:
        sys.exit(f"まだ処理中です（status: {info.get('status')}）")
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=False)
    tmp = out / "_download"
    with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    if zipfile.is_zipfile(tmp):
        with zipfile.ZipFile(tmp) as z:
            for name in z.namelist():  # zip slip 対策
                if name.startswith("/") or ".." in Path(name).parts:
                    sys.exit(f"不正なパスを含む zip です: {name}")
            z.extractall(out)
        tmp.unlink()
    else:
        print("zip ではありませんでした。中身を確認してください:", tmp)
    print(out)


def adp_root(d: Path) -> Path:
    hits = list(d.rglob("manifest.json"))
    if len(hits) != 1:
        sys.exit(f"manifest.json が 1 つに定まりません: {hits}")
    return hits[0].parent


def cmd_version_entry(args: argparse.Namespace) -> None:
    root = adp_root(Path(args.adp_dir))
    files = sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith("."))
    base = args.release_base_url.rstrip("/")
    asset_urls: dict[str, str] = {}
    for p in files:
        key = p.name.split(".")[0] if "." in p.name else p.name
        if key in asset_urls:
            sys.exit(f"拡張子を除いた名前が重複しています: {key}（GitHub Releases に置けません）")
        asset_urls[key] = f"{base}/{p.name}"
    variants = [p for p in files if "variant" in p.relative_to(root).parts[0].lower()] or [
        p for p in files if p.suffix == ".ipa"
    ]
    if not variants:
        sys.exit("バリアント（variant フォルダの中身か .ipa）が見つかりません。size を手で入れてください")
    size = max(p.stat().st_size for p in variants)
    entry = {
        "version": args.version,
        "buildVersion": args.build,
        "date": args.date or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "localizedDescription": args.notes,
        "downloadURL": asset_urls["manifest"],
        "size": size,
        "minOSVersion": args.min_os,
        "assetURLs": asset_urls,
    }
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    print("\nGitHub Release に添付するファイル（名前を変えずに添付）:", file=sys.stderr)
    for p in files:
        print("  ", p, file=sys.stderr)
    if args.write:
        if not args.source:
            sys.exit("--write には --source が必要です")
        src_path = Path(args.source)
        src = json.loads(src_path.read_text())
        versions = src["apps"][0]["versions"]
        versions[:] = [v for v in versions if not v.get("downloadURL", "").startswith("https://example.invalid")]
        if versions and (versions[0]["version"], versions[0]["buildVersion"]) == (args.version, args.build):
            sys.exit("先頭と同じ version / buildVersion です")
        versions.insert(0, entry)
        src_path.write_text(json.dumps(src, ensure_ascii=False, indent=2) + "\n")
        print(f"\n{src_path} の versions 先頭に追加しました", file=sys.stderr)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(required=True)
    p = sub.add_parser("permissions")
    p.add_argument("path")
    p.set_defaults(func=cmd_permissions)
    p = sub.add_parser("adp-status")
    p.add_argument("adp_id")
    p.set_defaults(func=cmd_adp_status)
    p = sub.add_parser("adp-fetch")
    p.add_argument("adp_id")
    p.add_argument("out_dir")
    p.set_defaults(func=cmd_adp_fetch)
    p = sub.add_parser("version-entry")
    p.add_argument("--adp-dir", required=True)
    p.add_argument("--release-base-url", required=True, help="例: https://github.com/<owner>/<repo>/releases/download/v1.0.0-b20")
    p.add_argument("--version", required=True)
    p.add_argument("--build", required=True)
    p.add_argument("--date")
    p.add_argument("--notes", default="")
    p.add_argument("--min-os", default="26.2")
    p.add_argument("--source")
    p.add_argument("--write", action="store_true")
    p.set_defaults(func=cmd_version_entry)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    main()
