# BumpNotify
様々なBotのBumpを通知するBot

# セルフホスト
このBotはセルフホスト可能です。

## 必要なソフトなど
以下のソフトが必要です↓
- uv

## ライブラリをインストールする
uv syncでインストールできます。

## DiscordBotのTokenを設定する
.envに以下のように書き込んでください。
```
DISCORD_TOKEN=DiscordDeveloperPortalで作ったBotのTokenを入力する
```

## 設定方法
メンションロールは `b!role <ロール>` で設定できます（「ロールの管理」権限が必要です）。
`b!role` で現在の設定を確認し、`b!role clear` で解除できます。

Botのアクティビティ は `b!activity <テキスト>` で設定できます（Botオーナー専用）。
`b!activity` で現在の設定を確認し、`b!activity clear` で解除できます。

## 開発者向けの構成
- `bot.py`: 起動とCogの読み込み
- `cogs/general.py`: `help` / `ping` / `on_ready`
- `cogs/notifications.py`: Bump検出 / 通知ループ / `schedule` / `role`
- `cogs/store.py`: 設定・通知データの管理（非同期SQLite / 既存JSONの移行）

## その他説明書
<a href="COMMANDS.md">コマンド一覧</a>