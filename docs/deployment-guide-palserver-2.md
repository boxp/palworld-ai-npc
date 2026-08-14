# デプロイガイド: lolice palserver-2

## 前提確認

### palserver-2 の環境確認

```bash
# palserver-2 のコンテナ/プロセス確認
ssh lolice "docker ps | grep palserver-2"
# または
ssh lolice "ps aux | grep PalServer"

# サーバーログファイルの場所を確認
ssh lolice "find /palworld* /home -name 'PalServer.log' 2>/dev/null"
# Docker の場合
ssh lolice "docker exec palserver-2 find / -name 'PalServer.log' 2>/dev/null"

# REST API の設定確認 (AdminPassword と REST API Port)
ssh lolice "docker exec palserver-2 cat /palworld/Pal/Saved/Config/LinuxServer/PalWorldSettings.ini"
```

### REST API の有効化確認

`PalWorldSettings.ini` に以下の設定が必要:
```ini
[/Script/Pal.PalGameWorldSettings]
OptionSettings=(
    ...
    AdminPassword="your-admin-password",
    RESTAPIEnabled=True,
    RESTAPIPort=8212,
    ...
)
```

## アプローチD POC デプロイ手順

### Step 1: ログファイルパスの確認

```bash
# palserver-2 のログをリアルタイム確認
ssh lolice "docker exec palserver-2 tail -f /palworld/Pal/Saved/Logs/PalServer.log"
# または Docker logs
ssh lolice "docker logs -f palserver-2 | grep -i chat"
```

**チャットメッセージのログ形式を確認する**。実際のプレイヤーチャットがどのようにログに出力されるか確認し、`agent.py` の `CHAT_PATTERNS` を調整する。

### Step 2: REST API の動作確認

```bash
# palserver-2 の REST API に接続確認
curl -u "admin:your-admin-password" http://lolice:8212/v1/api/info
curl -u "admin:your-admin-password" http://lolice:8212/v1/api/players

# アナウンステスト
curl -u "admin:your-admin-password" \
  -H "Content-Type: application/json" \
  -X POST http://lolice:8212/v1/api/announce \
  -d '{"message": "[Pal Sage] テスト: REST API接続確認"}'
```

### Step 3: エージェントの設定

`approach-d/config.yaml` を編集:

```yaml
palworld:
  host: "lolice"           # loliceのIPまたはホスト名
  port: 8212
  admin_password: "実際のAdminPassword"
  log_file: "/palworld/Pal/Saved/Logs/PalServer.log"  # 確認したパスに変更

llm:
  backend: "ollama"        # loliceにOllamaがあればollama、なければopenai
  ollama:
    host: "http://localhost:11434"
    model: "llama3.2"
```

### Step 4: エージェント起動

```bash
# lolice上で起動 (palserver-2と同一ホスト推奨)
ssh lolice

cd /path/to/palworld-ai-npc/approach-d

# 依存パッケージインストール
pip install -r requirements.txt

# Ollama でローカルLLMを使う場合
ollama pull llama3.2

# エージェント起動
python agent.py

# または Docker で
docker-compose up

# バックグラウンド起動
nohup python agent.py > npc_agent.log 2>&1 &
```

### Step 5: E2E動作確認

1. Palworldクライアントでpalserver-2に接続
2. チャットに `!npc こんにちは、Pal Sage！` と入力
3. サーバーアナウンスとして `[Pal Sage] ...` の返答が表示されることを確認

## トラブルシューティング

### チャットが検知されない場合

1. ログファイルを `tail -f` してプレイヤーチャットがどう出力されるか確認
2. `agent.py` の `CHAT_PATTERNS` に実際のログ形式を追加
3. `logging.level: DEBUG` に設定してデバッグ情報を確認

### REST API接続エラーの場合

1. `PalWorldSettings.ini` でRESTAPI有効化を確認
2. ファイアウォールでポート8212が開いているか確認
3. AdminPasswordが正しいか確認

### ログファイルが見つからない場合

- Docker利用時はボリュームマウントまたは `docker exec` でアクセス
- `docker cp palserver-2:/palworld/Pal/Saved/Logs/PalServer.log .` でコピーして確認

## 次のステップ（アプローチB移行）

アプローチDでE2E確認後、より安定したチャット検知のためにアプローチB（UE4SS Lua）への移行を検討:

1. `RE-UE4SS` をpalserver-2にインストール
2. `approach-b/UE4SS-Lua/NPC-AI-Bridge/` をmod directoryに配置
3. `approach-b/bridge_server.py` を起動
4. Luaのチャットフック関数名を実際のPalworldバージョンに合わせて調整
