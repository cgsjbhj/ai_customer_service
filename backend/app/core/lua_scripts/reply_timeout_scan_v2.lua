-- reply_timeout_scan_v2.lua
-- 原子扫描超时回合（按人提醒语义, spec: reply-timeout-rules「超时判定」）:
-- 按 first_at 取 score <= now-min_threshold 的开放回合, 跳过已"全员提醒完"(rall)的回合,
-- 返回回合字段 + 已提醒 wx 列表(ru:* 字段) 供 Python 按人判档路由。
-- 自愈: ZSET 成员的 HASH 已过期时顺手 ZREM。
-- KEYS[1] = rt:open  开放回合索引 ZSET (member=roomid, score=first_at)
-- ARGV[1] = now 毫秒
-- ARGV[2] = min_threshold_ms 全体最小档（毫秒）
-- ARGV[3] = turn_key_prefix (rt:turn:)
-- ARGV[4] = limit 单轮上限
-- 返回: ["roomid\x1ffirst_at\x1fexcerpt\x1froom_name\x1fru:wx1,ru:wx2", ...]（ru 列表可空）
local cutoff = tonumber(ARGV[1]) - tonumber(ARGV[2])
local rooms = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', cutoff, 'LIMIT', 0, tonumber(ARGV[4]))
local out = {}
for _, roomid in ipairs(rooms) do
    local h = ARGV[3] .. roomid
    if redis.call('EXISTS', h) == 0 then
        redis.call('ZREM', KEYS[1], roomid)
    elseif redis.call('HGET', h, 'rall') == '1' then
        -- 全员已提醒完: 不再返回（等有效回复闭合或 TTL 过期）
    else
        local first_at = redis.call('HGET', h, 'first_at') or ''
        local excerpt = redis.call('HGET', h, 'excerpt') or ''
        local room_name = redis.call('HGET', h, 'room_name') or ''
        local all_fields = redis.call('HGETALL', h)
        local reminded = {}
        for i = 1, #all_fields, 2 do
            local fname = all_fields[i]
            if string.sub(fname, 1, 3) == 'ru:' then
                table.insert(reminded, string.sub(fname, 4))
            end
        end
        table.insert(out, roomid .. '\31' .. first_at .. '\31' .. excerpt .. '\31' .. room_name .. '\31' .. table.concat(reminded, ','))
    end
end
return out
