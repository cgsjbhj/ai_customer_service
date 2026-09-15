-- webhook_session.lua
-- 原子解析 webhook 会话映射: 命中则续期并返回既有 session_id; 未命中则以候选值建映射并返回候选值
-- 消除 GET→SET 两步竞态: ① 两步间隙 key 过期导致无条件 SET 复活旧值; ② 并发首条消息双 uuid 裂会话
-- KEYS[1] = webhook:session:{conversation_id}
-- ARGV[1] = TTL (秒)
-- ARGV[2] = 候选 session_id (Python 侧预生成 uuid)
local cached = redis.call('GET', KEYS[1])
if cached then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    return cached
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', tonumber(ARGV[1]))
return ARGV[2]
