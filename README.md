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
config.jsonに、以下のように書き込んでください。
```
{
    "mention_roles": {
        "ロールのあるサーバーid": "ロールid"
    },
    "activity": "b!help"
}
```

## 開発者向けの構成
- `bot.py`: 起動とCogの読み込み
- `cogs/general.py`: `help` / `ping` / `on_ready`
- `cogs/notifications.py`: Bump検出 / 通知ループ / `schedule`
- `cogs/store.py`: 設定・通知データの管理

## その他説明書
<a href="COMMANDS.md">コマンド一覧</a>