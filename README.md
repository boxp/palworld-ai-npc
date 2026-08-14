# Palworld AI NPC POC

PalworldのDedicated Server上で、プレイヤーがチャットでトリガーするとAI agent（LLM）が応答するNPCを実現するPOC実装。

**対象サーバー**: lolice の palserver-2

## 構成

```
palworld-ai-npc/
├── approach-d/          # ⭐ 推奨POC (外部エージェント + REST API)
│   ├── agent.py         # メインエージェント (ログ監視 → LLM → announce)
│   ├── config.yaml      # 設定ファイル (palserver-2用に編集必要)
│   ├── requirements.txt
│   ├── Dockerfile
│   └── docker-compose.yml
├── approach-b/          # UE4SS Lua mod方式 (段階2)
│   ├── UE4SS-Lua/NPC-AI-Bridge/Scripts/main.lua  # Luaフックmod
│   └── bridge_server.py # LuaからのリクエストをLLMに中継するHTTPサーバー
└── docs/
    ├── approach-comparison.md          # アプローチA〜D比較表
    └── deployment-guide-palserver-2.md # lolice palserver-2へのデプロイ手順
```

## クイックスタート (アプローチD)

### 1. 設定

```bash
cd approach-d
cp config.yaml config.local.yaml
# config.local.yaml を編集:
#   - palworld.host: loliceのIPまたはホスト名
#   - palworld.admin_password: サーバーのAdminPassword
#   - palworld.log_file: PalServer.logの実際のパス
#   - llm.backend: "ollama" または "openai"
```

### 2. 起動

```bash
pip install -r requirements.txt

# Ollamaを使う場合
ollama pull llama3.2

NPC_CONFIG=config.local.yaml python agent.py
```

### 3. 動作確認

Palworldサーバーに接続してチャットに入力:
```
!npc こんにちは！
```

サーバーアナウンスに `[Pal Sage] ...` として返答が表示されれば成功。

## アプローチ一覧

| # | 方式 | 工数 | サーバー対応 | 詳細 |
|---|------|------|------------|------|
| D | 外部エージェント + REST API | 最小 | ✅ | **今回のPOC** |
| B | UE4SS Lua + Python Bridge | 中 | ✅ | 段階2 |
| C | Blueprint Logic Mod | 大 | ✅ | 本格実装 |
| A | Palversation拡張 | 小 | ❌ | シングルのみ |

詳細は [docs/approach-comparison.md](docs/approach-comparison.md) を参照。

## 必要要件

- Palworld Dedicated Server (REST API有効化済み)
  - `PalWorldSettings.ini` に `RESTAPIEnabled=True` が必要
- Python 3.12+
- LLM: Ollama (ローカル) または OpenAI/Anthropic API キー

## 関連リンク

- [Palversation mod (Nexus Mods)](https://www.nexusmods.com/palworld/mods/5084)
- [RE-UE4SS](https://github.com/UE4SS-RE/RE-UE4SS)
- [Palworld REST API公式](https://docs.palworldgame.com/category/rest-api/)
- [Palworld Modding Wiki - Lua Modding](https://pwmodding.wiki/docs/category/lua-modding)
