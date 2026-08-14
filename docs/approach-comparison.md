# Palworld AI NPC - アプローチ比較表

## 概要

PalworldのDedicated ServerでプレイヤーがチャットでトリガーするとAI agent（LLM）が応答するNPCを実現するための各アプローチの技術的実現可能性と工数比較。

## 比較表

| # | アプローチ | 技術スタック | サーバーサイド対応 | 推定工数 | 難易度 | 安定性 |
|---|-----------|-------------|-----------------|---------|--------|--------|
| **A** | Palversation拡張 | UE4SS Lua + launcher.exe | ❌ クライアント側のみ | 小（1-2日） | 低 | 中（既存modベース） |
| **B** | UE4SS Server-side Lua | UE4SS Lua + Python Bridge | ✅ | 中（3-5日） | 中 | 中（UE4SSのHTTP API依存） |
| **C** | Blueprint Logic Mod | PalworldModdingKit + UE5 | ✅ | 大（1-2週間） | 高 | 高（ネイティブ統合） |
| **D** | 外部エージェント + REST API | Python + Palworld REST API | ✅ | 最小（0.5-1日） | 低 | 中（ログ監視依存） |

## 各アプローチ詳細

### アプローチA: Palversation拡張

**概要**: 既存のPalversation mod（UE4SS Lua + 外部launcher.exe）を参考に実装。

**技術**:
- UE4SS Lua scriptでPalキャラクターへの話しかけをフック
- 外部launcher.exeがLLM APIと通信

**利点**:
- 既存実装が参考になる（[Palversation](https://www.nexusmods.com/palworld/mods/5084)）
- NPC（Pal）らしい表現が可能
- OpenAI/Gemini/Ollama対応済み

**制約**:
- **シングルプレイヤー専用**（Dedicated Server未対応）
- マルチプレイ対応には大幅な改修が必要
- launcher.exeがWindows依存

**判定**: 今回のDedicated Server要件には**不適合**

---

### アプローチB: UE4SS Server-side Lua

**概要**: Dedicated Server上でUE4SS Lua modを動作させ、チャットをフックしてPythonブリッジサーバーに中継。

**技術**:
- RE-UE4SS をDedicated Serverにインストール
- Lua modがチャットイベントをフック → HTTP POST → Python Bridge Server
- Bridge ServerがLLM APIに問い合わせ → REST API announceで返答

**利点**:
- 全プレイヤーが利用可能
- より自然なゲーム内統合
- チャット検知が確実（ログ解析不要）

**制約**:
- UE4SS のDedicated Server対応状況の確認が必要
- Lua HTTP APIの利用可否がUE4SSバージョン依存
- Palworldの関数名がアップデートで変わる可能性
- チャットフック関数名の特定が必要（デバッグ作業あり）

**判定**: **推奨（段階2）** — アプローチDでE2E確認後に移行

---

### アプローチC: Blueprint Logic Mod

**概要**: PalworldModdingKitを使いUnreal Engine 5でBlueprint modを作成。NPCキャラクターとして深く統合。

**技術**:
- PalworldModdingKit（UE5プラグイン）
- Blueprint/C++でカスタムNPCを実装
- 外部サーバーとの通信もBlueprintで実装

**利点**:
- 最も深いゲーム統合
- カスタムNPCキャラクターの追加が可能
- Palworldのアップデートへの耐性が高い

**制約**:
- UE5開発環境の整備が必要（大容量）
- Blueprint modのDedicated Server配布が複雑
- 最大工数

**判定**: **本格実装向け**（POC段階では過剰）

---

### アプローチD: 外部エージェント + REST API ⭐ 推奨（段階1）

**概要**: mod不要。Pythonエージェントがサーバーログを監視してチャットコマンドを検知し、LLMに問い合わせてREST API経由で返答。

**技術**:
- Pythonエージェント（`approach-d/agent.py`）
- サーバーログファイルのtail監視でチャット検知
- LLM: OpenAI / Ollama / Anthropic (設定可能)
- Palworld REST API `/v1/api/announce` で全体に返答

**利点**:
- **mod不要** → デプロイ最小
- 全プレイヤーが利用可能（サーバーサイド動作）
- LLMバックエンドの切り替えが容易
- Docker対応

**制約**:
- **チャットログの形式がPalworldバージョンに依存**（要動作確認）
- REST APIにチャット取得エンドポイントがなく、ログ監視に依存
- NPC表現が「アナウンス」形式（ゲーム内NPCキャラクターではない）
- ログファイルパスのサーバー環境による差異

**判定**: **POC段階の第一選択** — 最速でE2E動作確認可能

## 推奨実施順序

```
Phase 1 (POC): アプローチD
  └─ 目標: "!npc こんにちは" → AI返答 のE2Eを最速で確認
  └─ 検証環境: lolice の palserver-2

Phase 2 (改善): アプローチB
  └─ 目標: チャット検知をログ解析からUE4SS Luaフックに移行
  └─ UE4SS Dedicated Server対応確認が前提

Phase 3 (本格実装): アプローチC (必要に応じて)
  └─ 目標: 専用NPCキャラクターとして深く統合
```

## 既知の制約・課題

| 課題 | 影響 | 対策 |
|------|------|------|
| チャットログ形式がバージョン依存 | アプローチD | ログパターンを複数定義し動作確認で調整 |
| REST APIにチャット取得エンドポイントなし | A/D | ログ監視またはUE4SS Luaフックで対応 |
| UE4SSのHTTP APIが実験的 | B | ファイルポーリングへのフォールバック実装済み |
| Palworldアップデートで関数名変更の可能性 | B | hook候補を複数定義 |
| サーバーアナウンスの文字数制限 | A/B/D | max_response_length設定で制限 |
