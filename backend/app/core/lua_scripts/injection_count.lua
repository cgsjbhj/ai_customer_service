-- injection_count.lua
-- 原子递增注入命中日计数: INCR 后仅首次创建 (返回 1) 时补 EXPIRE
-- 消除 INCR 与 EXPIRE 两步间隙进程崩溃致 key 永生的竞态 (多命令读写必须 Lua 原子化)
-- KEYS[1] = webhook:injection:count:{YYYYMMDD}
-- ARGV[1] = TTL (秒, 259200 = 3 天, 见 prompt-injection-guard design Decision 4)
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
