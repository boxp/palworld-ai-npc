-- Palworld AI NPC Bridge - Approach B
-- UE4SS Lua mod: サーバーサイドでチャットをフックし、ローカルPythonサーバーに中継する
--
-- 前提:
--   - RE-UE4SS がPalworld Dedicated Serverにインストール済み
--   - ローカルにPythonブリッジサーバーが起動している (bridge_server.py)
--   - UE4SSがHTTPリクエストをサポートしている (UE4SS 3.x以降)
--
-- 動作フロー:
--   1. プレイヤーチャットイベントをフック
--   2. "!npc <message>" を検知
--   3. HTTP POSTでブリッジサーバー (localhost:8765) に転送
--   4. ブリッジサーバーがLLM APIに問い合わせ
--   5. 返答をゲーム内のアナウンスで配信
--
-- 注意: UE4SSのLua HTTP APIは実験的機能。実際のPalworldの
--       チャットフック関数名はバージョンにより異なる可能性があります。
--       Palversationのコードを参考に関数名を確認してください。

local NPC_TRIGGER = "!npc"
local BRIDGE_URL = "http://localhost:8765/chat"

-- プレイヤーのレート制限 (秒)
local RATE_LIMIT_SEC = 10
local last_request = {}

local function is_rate_limited(player_name)
    local now = os.time()
    if last_request[player_name] and (now - last_request[player_name]) < RATE_LIMIT_SEC then
        return true
    end
    last_request[player_name] = now
    return false
end

local function starts_with(str, prefix)
    return str:sub(1, #prefix):lower() == prefix:lower()
end

-- チャットメッセージハンドラ
local function on_chat_message(player_controller, message, ...)
    -- player_controllerからプレイヤー名を取得
    -- 実際のUE4SS APIに合わせて調整が必要
    local player_name = "Unknown"
    local ok, name = pcall(function()
        return player_controller:GetPlayerState():GetPlayerName():ToString()
    end)
    if ok then player_name = name end

    local msg_str = message:ToString()

    -- !npc コマンドの検知
    if not starts_with(msg_str, NPC_TRIGGER) then
        return
    end

    local query = msg_str:sub(#NPC_TRIGGER + 1):match("^%s*(.-)%s*$")
    if not query or query == "" then
        return
    end

    if is_rate_limited(player_name) then
        print(string.format("[NPC-AI] Rate limited: %s", player_name))
        return
    end

    print(string.format("[NPC-AI] Request from %s: %s", player_name, query))

    -- HTTP POSTでブリッジサーバーに中継
    -- UE4SS HTTP APIが利用できる場合 (バージョン依存)
    -- 利用できない場合はログ書き出し方式にフォールバック
    local json_body = string.format('{"player":"%s","query":"%s"}',
        player_name:gsub('"', '\\"'),
        query:gsub('"', '\\"')
    )

    -- UE4SS HTTP APIを試みる
    local http_available = pcall(function()
        -- UE4SS 3.xのHTTP API (存在する場合)
        HTTP.Post(BRIDGE_URL, json_body, function(status, response)
            print(string.format("[NPC-AI] Bridge response status: %d", status))
        end)
    end)

    if not http_available then
        -- フォールバック: ファイルに書き出してブリッジサーバーにポーリングさせる
        local tmpfile = io.open("/tmp/palworld_npc_request.json", "w")
        if tmpfile then
            tmpfile:write(json_body)
            tmpfile:close()
            print("[NPC-AI] Written request to /tmp/palworld_npc_request.json")
        end
    end
end

-- UE4SS フック登録
-- ※ 実際の関数名はPalworldのバージョンにより異なる。
--    Palversationのコードまたはpwmodding.wikiを参照してください。
--    候補: BP_PlayerController_C.ServerChat, APlayerController.ServerSay, etc.
local hook_candidates = {
    "BP_PalPlayerController_C.ServerChat",
    "APlayerController.ServerSay",
    "APalPlayerController.ServerChat",
}

local hooked = false
for _, func_name in ipairs(hook_candidates) do
    local ok = pcall(function()
        RegisterHook(func_name, function(self, message, ...)
            on_chat_message(self, message, ...)
        end)
    end)
    if ok then
        print(string.format("[NPC-AI] Hook registered: %s", func_name))
        hooked = true
        break
    end
end

if not hooked then
    print("[NPC-AI] WARNING: Could not register chat hook. Check function names for your Palworld version.")
    print("[NPC-AI] Refer to: https://pwmodding.wiki/docs/developers/ue4ss-modding/lua-mods/hooking-functions")
end

print("[NPC-AI] NPC-AI-Bridge mod loaded.")
