# iSH+ AltStore PAL ソース

iSH+ の iOS アプリを [AltStore PAL](https://altstore.io/) で配信するためのソースです。

## インストール方法

対象: 日本国内で、日本の Apple アカウントを使っている iOS 26.2 以降の iPhone

1. Safari で [altstore.io](https://altstore.io/) を開き、AltStore PAL をインストールする
2. AltStore PAL の「ソース」タブで「+」を押し、次の URL を追加する
   `https://edutec-developer.github.io/ishplus_altstore/source.json`
3. 「ブラウズ」から iSH+ をインストールする

## 構成

| パス | 内容 |
|---|---|
| `source.json` | 本番ソース |
| `source.staging.json` | 確認用ソース |
| `assets/` | アイコン・スクリーンショット |
| `tools/altstore_kit.py` | ソース更新用スクリプト |

アプリ本体（ADP）は各バージョンの [Releases](https://github.com/edutec-developer/ishplus_altstore/releases) に添付しています。
