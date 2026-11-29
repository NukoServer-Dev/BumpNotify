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

## 設定の書き方
初回起動時に、既存の `notify_list.json` と `config.json` を `db.sqlite3` へ一度だけ移行します。
移行後は非同期SQLite（`db.sqlite3`）が保存先になり、JSONファイルはバックアップとして残ります。

| データ | 保存先 |
| --- | --- |
| 通知予定 | `notifications` テーブル |
| メンションロール | `role_settings` テーブル（`guild_id`, `role_id`） |
| ステータスなど | `settings` テーブル（`key`, `value`） |

メンションロールは `b!role <ロール>` で設定できます（「ロールの管理」権限が必要です）。
`b!role` で現在の設定を確認し、`b!role clear` で解除できます。

`activity` などその他の設定はBotを停止し、SQLiteクライアントで編集してください。
```
UPDATE settings SET value = 'b!help' WHERE key = 'activity';
```

## 開発者向けの構成
- `bot.py`: 起動とCogの読み込み
- `cogs/general.py`: `help` / `ping` / `on_ready`
- `cogs/notifications.py`: Bump検出 / 通知ループ / `schedule` / `role`
- `cogs/store.py`: 設定・通知データの管理（非同期SQLite / 既存JSONの移行）

## その他説明書
<a href="COMMANDS.md">コマンド一覧</a>