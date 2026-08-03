-- =====================================================================
-- 员工与部门主数据录入（4 部门 + 20 员工）
-- 幂等：ON CONFLICT DO NOTHING，可重复执行
-- =====================================================================

-- ---------- 1. 部门 ----------
INSERT INTO departments (name, code, sort_order, is_active, is_deleted) VALUES
  ('交付组',         'DELIVERY',  1, TRUE, 0),
  ('售后技术支持组', 'AFTER_SALES', 2, TRUE, 0),
  ('AI组',           'AI',        3, TRUE, 0),
  ('ka组',           'KA',        4, TRUE, 0)
ON CONFLICT (name) DO NOTHING;

-- ---------- 2. 员工 ----------
-- wx_user_id 唯一；department_id 通过子查询绑定（按部门名）
INSERT INTO staffs (wx_user_id, name, department_id, is_active, is_deleted) VALUES
  -- 交付组
  ('jiangyile',     '蒋怡乐', (SELECT id FROM departments WHERE name='交付组'),         TRUE, 0),
  ('LuYu',          '陆羽',   (SELECT id FROM departments WHERE name='交付组'),         TRUE, 0),
  ('shichunmei',    '石春梅', (SELECT id FROM departments WHERE name='交付组'),         TRUE, 0),
  ('ZengJia',       '曾佳',   (SELECT id FROM departments WHERE name='交付组'),         TRUE, 0),
  ('zhangzhigao',   '张志高', (SELECT id FROM departments WHERE name='交付组'),         TRUE, 0),
  ('ZhouMin01',     '周玟',   (SELECT id FROM departments WHERE name='交付组'),         TRUE, 0),
  -- 售后技术支持组
  ('caodan',        '曹丹',   (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  ('chenhuilin',    '陈慧琳', (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  ('cuiyujie',      '崔煜杰', (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  ('jianghongpeng', '蒋宏鹏', (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  ('pengli',        '彭丽',   (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  ('tangbei',       '唐贝',   (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  ('wangruike',     '王瑞珂', (SELECT id FROM departments WHERE name='售后技术支持组'), TRUE, 0),
  -- AI组
  ('lincanfei',     '林灿飞', (SELECT id FROM departments WHERE name='AI组'),           TRUE, 0),
  ('LiXiXi',        '李希希', (SELECT id FROM departments WHERE name='AI组'),           TRUE, 0),
  ('shezhuojie',    '佘卓杰', (SELECT id FROM departments WHERE name='AI组'),           TRUE, 0),
  ('TanLiang',      '谭亮',   (SELECT id FROM departments WHERE name='AI组'),           TRUE, 0),
  -- ka组
  ('LuoYiMing',     '罗一鸣', (SELECT id FROM departments WHERE name='ka组'),           TRUE, 0),
  ('WangKai',       '王凯',   (SELECT id FROM departments WHERE name='ka组'),           TRUE, 0),
  ('xiaoziwei',     '肖紫薇', (SELECT id FROM departments WHERE name='ka组'),           TRUE, 0)
ON CONFLICT (wx_user_id) DO NOTHING;
