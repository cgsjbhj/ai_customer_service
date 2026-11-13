-- reply_timeout_turn.lua
-- 回合状态机原子操作: 客户侧消息幂等开/归入回合, 有效回复原子闭合回合
-- 消除竞态: 重投的同首条消息不重开(墓碑去重), 回合已开时归入不刷新首条时间,
--           闭合 = DEL hash + ZREM 索引 + 写墓碑 三步原子
-- 摘要补位 (spec: timeout-message-context): 回合以非文本消息开启(excerpt 为占位, exc_ph=1)时,
--           归入的回合内首条文本客户消息原子补位更新摘要(单向占位→文本, first_at/索引分数不动)
-- KEYS[1] = rt:turn:{roomid}   回合 HASH (turn_id/first_at/excerpt/room_name/reminded/exc_ph)
-- ARGV[1] = op: "customer" | "close"
-- ARGV[2] = roomid
-- ARGV[3] = turn_id (首条客户消息 msgid)
-- ARGV[4] = first_at 毫秒时间戳
-- ARGV[5] = excerpt 问题摘要
-- ARGV[6] = room_name 群名
-- ARGV[7] = turn_ttl 回合 HASH TTL 秒
-- ARGV[8] = done_ttl 关闭墓碑 TTL 秒
-- ARGV[9] = is_placeholder "1"=本条摘要为非文本占位 / "0"=文本 (仅 customer 用, 缺省 0)
-- 返回: 1=开新回合/已闭合, 0=幂等跳过(归入/无回合/墓碑命中), -1=未知操作
local open_key = 'rt:open'
local done_key = 'rt:done:' .. ARGV[2]
local op = ARGV[1]
if op == 'customer' then
    local ph = ARGV[9] or '0'
    if redis.call('GET', done_key) == ARGV[3] then
        return 0
    end
    if redis.call('EXISTS', KEYS[1]) == 1 then
        if redis.call('HGET', KEYS[1], 'exc_ph') == '1' and ph == '0' then
            redis.call('HSET', KEYS[1], 'excerpt', ARGV[5], 'exc_ph', '0')
        end
        return 0
    end
    redis.call('HSET', KEYS[1], 'turn_id', ARGV[3], 'first_at', ARGV[4],
               'excerpt', ARGV[5], 'room_name', ARGV[6], 'reminded', '0', 'exc_ph', ph)
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[7]))
    redis.call('ZADD', open_key, ARGV[4], ARGV[2])
    return 1
end
if op == 'close' then
    if redis.call('EXISTS', KEYS[1]) == 0 then
        return 0
    end
    local turn_id = redis.call('HGET', KEYS[1], 'turn_id')
    redis.call('DEL', KEYS[1])
    redis.call('ZREM', open_key, ARGV[2])
    redis.call('SET', done_key, turn_id, 'EX', tonumber(ARGV[8]))
    return 1
end
return -1
