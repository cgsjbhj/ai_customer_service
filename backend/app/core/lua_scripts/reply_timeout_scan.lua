-- reply_timeout_scan.lua
-- 原子扫描超时回合: 按 first_at 取 score <= now-threshold 的开放回合, 未提醒的置 reminded=1 并收集返回
-- 取出与标记在同一脚本内串行完成 -> 任一回合至多被收集一次(同回合只提醒一次的原子保证)
-- 自愈: ZSET 成员的 HASH 已过期(TTL 到期/进程崩溃残留)时顺手 ZREM, 索引不膨胀
-- KEYS[1] = rt:open  开放回合索引 ZSET (member=roomid, score=first_at)
-- ARGV[1] = now 毫秒时间戳
-- ARGV[2] = threshold_ms 阈值毫秒
-- ARGV[3] = turn_key_prefix (rt:turn:)
-- ARGV[4] = limit 单轮上限
-- 返回: ["roomid\x1ffirst_at\x1fexcerpt\x1froom_name", ...] 未提醒的超时回合列表
local cutoff = tonumber(ARGV[1]) - tonumber(ARGV[2])
local rooms = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', cutoff, 'LIMIT', 0, tonumber(ARGV[4]))
local out = {}
for _, roomid in ipairs(rooms) do
    local h = ARGV[3] .. roomid
    if redis.call('EXISTS', h) == 0 then
        redis.call('ZREM', KEYS[1], roomid)
    elseif redis.call('HGET', h, 'reminded') == '0' then
        redis.call('HSET', h, 'reminded', '1')
        local first_at = redis.call('HGET', h, 'first_at') or ''
        local excerpt = redis.call('HGET', h, 'excerpt') or ''
        local room_name = redis.call('HGET', h, 'room_name') or ''
        table.insert(out, roomid .. '\31' .. first_at .. '\31' .. excerpt .. '\31' .. room_name)
    end
end
return out
