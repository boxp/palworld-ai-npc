# BOXP-167 実装計画

## 目標

PalworldのDedicated Server（lolice palserver-2）上で、プレイヤーがチャットで `!npc <message>` とトリガーするとAI agent（LLM）が応答するNPCを実現するPOCを実装する。

## 採用アプローチ

**アプローチD（外部エージェント + REST API）→ アプローチBへの段階的実施**

### 理由

| 比較軸 | アプローチD | アプローチB |
|--------|------------|------------|
| 工数 | 最小（POC向け） | 中（段階2） |
| mod不要 | ✅ | ❌ (UE4SS必要) |
| チャット検知精度 | ログ解析（バージョン依存） | Luaフック（確実） |
| サーバーサイド | ✅ | ✅ |

## 実装ファイル構成

```
palworld-ai-npc/
├── approach-d/
│   ├── agent.py         # Pythonエージェント本体
│   ├── config.yaml      # 設定 (palserver-2用)
│   ├── requirements.txt
│   ├── Dockerfile
│   └── docker-compose.yml
├── approach-b/
│   ├── UE4SS-Lua/NPC-AI-Bridge/Scripts/main.lua
│   └── bridge_server.py
└── docs/
    ├── approach-comparison.md
    ├── deployment-guide-palserver-2.md
    └── project_docs/BOXP-167/plan.md (本ファイル)
```

## Phase 1: アプローチD POC

### 実装済み

- [x] `approach-d/agent.py`: Pythonエージェント
  - ログファイルtail監視（`asyncio` + `aiofiles`ベース）
  - チャットパターン検知（複数パターン対応）
  - LLMバックエンド切り替え（OpenAI / Ollama / Anthropic）
  - Palworld REST API announceで返答
  - レート制限（プレイヤー単位）
- [x] `approach-d/config.yaml`: 設定ファイル（palserver-2向け）
- [x] `approach-d/docker-compose.yml`: Docker構成（Ollama含む）
- [x] `docs/approach-comparison.md`: アプローチ比較表
- [x] `docs/deployment-guide-palserver-2.md`: lolice palserver-2デプロイ手順

### 未実施（要実機確認）

- [ ] palserver-2のPalServer.logチャット出力形式の確認
- [ ] REST API接続確認（AdminPassword、ポート）
- [ ] Ollamaモデル選定（loliceのGPU/CPU環境に依存）
- [ ] E2Eテスト（実際のプレイヤーチャット → AI返答）

## Phase 2: アプローチB (任意)

- [ ] UE4SS Dedicated Server対応確認
- [ ] チャットフック関数名の特定
- [ ] Lua ↔ Python Bridge の動作確認

## 残課題・既知の制約

1. **チャットログ形式の不確実性**: `PalServer.log` のチャット出力形式はPalworldバージョンに依存。実機確認で `agent.py` の `CHAT_PATTERNS` を調整する必要がある。

2. **REST APIの文字数制限**: announceエンドポイントの最大文字数が不明。`config.yaml` の `max_response_length` で調整可能。

3. **NPC表現の限界**: アプローチDでは「サーバーアナウンス」形式のため、ゲーム内NPCキャラクターとしての表現はできない。アプローチBまたはCへの移行で改善可能。

## 受け入れ条件の対応状況

| 受け入れ条件 | 状況 |
|------------|------|
| アプローチA〜D比較表 | ✅ 完了 (`docs/approach-comparison.md`) |
| POC実装（lolice palserver-2デプロイ） | 🔄 実装完了、実機確認待ち |
| "!npc" チャット → AI返答のE2E動作確認 | 🔄 実機確認待ち |
| 制約事項まとめドキュメント | ✅ 完了 (`docs/approach-comparison.md` の既知の制約セクション) |
