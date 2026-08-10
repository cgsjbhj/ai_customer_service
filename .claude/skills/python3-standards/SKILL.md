# Python 3.12 代码规范

## 触发条件
当用户请求编写、审查或修改 Python 代码时，自动应用此规范。

---

## 1. 代码风格 (PEP 8 + 现代 Python)

### 1.1 命名规范

#### 禁止与关键字冲突
```python
# ✗ 错误: 使用关键字作为变量名
class = "User"       # SyntaxError: invalid syntax
def = 10            # SyntaxError: invalid syntax
from = "source"     # SyntaxError: invalid syntax
import = "module"   # SyntaxError: invalid syntax
id = 123            # 虽然不报错，但覆盖了内置函数 id()
type = str          # 覆盖了内置函数 type()
list = [1, 2, 3]    # 覆盖了内置函数 list()
dict = {}           # 覆盖了内置函数 dict()

# ✓ 正确: 使用描述性名称
user_class = "User"
result_count = 10
source_from = "source"
import_module = "module"
user_id = 123
data_type = str
items_list = [1, 2, 3]
config_dict = {}
```

#### Python 3.12 软关键字 (Soft Keywords)
```python
# 以下单词在某些上下文中是关键字，避免作为变量名
match = 1     # 尽量避免 (match 语句关键字)
case = 2      # 尽量避免 (case 语句关键字)
type = "x"    # 尽量避免 (Python 3.12 中 type 是软关键字)

# ✓ 正确
match_result = 1
case_number = 2
data_type = "x"
```

#### 检查关键字的方法
```python
import keyword
import builtins

# 检查是否为关键字
print(keyword.iskeyword('class'))   # True
print(keyword.iskeyword('user'))    # False

# 打印所有关键字
print(keyword.kwlist)
# ['False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await',
#  'break', 'class', 'continue', 'def', 'del', 'elif', 'else', 'except',
#  'finally', 'for', 'from', 'global', 'if', 'import', 'in', 'is',
#  'lambda', 'nonlocal', 'not', 'or', 'pass', 'raise', 'return',
#  'try', 'while', 'with', 'yield', 'match', 'case', 'type']

# 避免覆盖内置函数/类
print(dir(builtins)[:20])  # 查看内置名称
```

#### 命名规范
```python
# 模块名: 全小写，下划线分隔
user_profile.py

# 类名: 驼峰命名法且类名必须是名词
class UserProfile:
    pass

# 函数/变量: 全小写、下划线分隔且必须是以动词开头
def get_user_name():
    user_name = "John"
    return user_name

# 常量: 全大写，下划线分隔
MAX_RETRY_COUNT = 3
DEFAULT_TIMEOUT = 30

# 私有成员: 单下划线前缀
class MyClass:
    def __init__(self):
        self._internal_value = 0  # 私有
```

### 1.2 类型注解（必须）

**所有函数的形参和返回值必须写明类型注解，类型能从 `typing` 中导入的，优先使用 `typing`。**

```python
from typing import List, Dict, Optional, Union, Callable, Tuple

# ✓ 正确: 形参和返回值都有类型注解，使用 typing 类型
def calculate_price(quantity: int, unit_price: float) -> float:
    return quantity * unit_price

# ✓ 正确: 可选返回值使用 Optional
def find_user(user_id: int) -> Optional[Dict[str, any]]:
    return None

# ✓ 正确: 列表/字典参数使用 typing 的 List/Dict
def batch_query(user_ids: List[int]) -> Dict[int, dict]:
    return {}

# ✓ 正确: 多种返回类型使用 Union
def get_config(key: str) -> Union[str, int, None]:
    return None

# ✗ 错误: 缺少形参或返回值的类型注解
def calculate_price(quantity, unit_price):
    return quantity * unit_price

# ✗ 错误: 使用内建 list/dict 而非 typing
def batch_query(user_ids: list[int]) -> dict[int, dict]:
    return {}

# ✗ 错误: 返回值无类型注解
def find_user(user_id: int):
    return None
```

### 1.3 Python 3.12 新特性优先使用
```python
# 1. 类型参数语法 (PEP 695)
def func[T](value: T) -> T:  # 替代 TypeVar
    return value

class MyClass[T]:
    def __init__(self, value: T) -> None:
        self.value = value

# 2. f-string 调试 (Python 3.8+)
print(f"{user_name=}")  # 输出: user_name='John'
print(f"{value=}")  # 输出: value=42
```

---

## 2. 代码组织

### 2.1 导入顺序

#### 导入分组
```python
# 1. 标准库导入
import os
import sys
from datetime import datetime
from typing import List, Optional

# 2. 第三方库导入
import requests
from django.db import models

# 3. 本地应用导入
from gm_service.common.config import settings
from website.station.views import order
```

#### 禁止相对路径导入
```python
# ✗ 错误: 使用相对路径导入
from . import config
from ..models import User
from ...utils import helper

# ✗ 错误: 点开头的相对导入
from .config import settings
from ..dals.order import get_order

# ✓ 正确: 使用绝对路径导入
from website.station.config import settings
from website.station.dals.order import get_order
from gm_service.models import User
from gm_service.common.utils import helper

# ✓ 正确: 同一包内使用完整模块路径
from website.station.views.order import OrderView
from website.station.dals.query_order import get_order_detail
```

#### 相对导入的唯一允许场景
```python
# 仅在以下场景允许相对导入:
# 1. 包内 __init__.py 中导入子模块
# 2. 明确的包结构需要时

# website/station/__init__.py
from .views import order
from .dals import query_order

# 即使如此，推荐使用绝对路径
from website.station.views import order
from website.station.dals import query_order
```

#### 其他禁止的导入方式
```python
# ✗ 禁止: 通配符导入
from module import *

# ✗ 禁止: 循环导入
# file_a.py
from file_b import func_b
# file_b.py
from file_a import func_a

# ✗ 禁止: 导入未使用的模块
import os  # 如果代码中未使用 os，应删除此行

# ✓ 正确: 明确导入需要的名称
from datetime import datetime, timedelta
from typing import List, Dict, Optional
```

### 2.2 模块结构顺序
```python
"""
模块文档字符串
"""

# 1. 标准库导入
import os

# 2. 第三方库导入
import requests

# 3. 本地导入（使用绝对路径）
from website.station.config import settings

# 4. 常量定义
MAX_ITEMS = 100

# 5. 全局变量
_cache = {}

# 6. 类定义
class MyClass:
    pass

# 7. 函数定义
def my_function():
    pass

# 8. 主程序
if __name__ == "__main__":
    pass
```

### 2.3 文件头注释（必须）

所有新增的 `.py` 文件，必须在文件内容最开头插入以下格式的头部注释：

```python
#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: 项目名称
# @File: 文件名.py
# @Author: 作者名
# @Date: 创建日期
# @Desc: 文件功能描述
```

```python
# ✓ 正确: 新文件带完整头部注释
#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: gm_service
# @File: order_export.py
# @Author: 金松
# @Date: 2026/5/29
# @Desc: 订单导出异步任务

import os
# ...

# ✗ 错误: 新文件无头部注释
import os
# ...
```

**规则**：
- 日期使用创建当天的日期
- `@Desc` 统一描述文件用途，不要在文件头下方额外写三引号模块级 docstring
- 仅新增文件需要，修改已有文件时不强制补加

---

## 3. 错误处理

### 3.1 异常处理最佳实践
```python
# ✓ 正确: 捕获具体异常
try:
    result = divide(a, b)
except ZeroDivisionError as e:
    logger.error(f"Division by zero: {e}")
    return 0

# ✗ 错误: 捕获所有异常
try:
    result = divide(a, b)
except Exception:
    pass  # 永远不要这样做

# ✓ 正确: 使用 else 和 finally
try:
    file = open("data.txt")
    data = file.read()
except FileNotFoundError:
    logger.error("File not found")
    data = ""
else:
    # 没有异常时执行
    process_data(data)
finally:
    # 无论是否有异常都执行
    if 'file' in locals():
        file.close()
```

### 3.2 自定义异常
```python
class BaseServiceError(Exception):
    """基础服务异常"""

    def __init__(self, message: str, code: int = 500):
        self.message = message
        self.code = code
        super().__init__(message)


class UserNotFoundError(BaseServiceError):
    """用户未找到异常"""

    def __init__(self, user_id: int):
        super().__init__(f"User {user_id} not found", 404)
```

---

## 4. 类设计

### 4.1 类定义规范
```python
from dataclasses import dataclass
from typing import ClassVar

# 1. 使用 dataclass 简化代码
@dataclass
class User:
    """用户实体类"""
    id: int
    name: str
    email: str
    _age: int = 0  # 私有属性

    def get_age(self) -> int:
        return self._age

# 2. 常规类定义
class OrderService:
    """订单服务类"""

    # 类变量
    MAX_ORDERS: ClassVar[int] = 1000

    def __init__(self, db_session):
        self.db_session = db_session  # 实例变量

    def create_order(self, user_id: int, items: List[dict]) -> Order:
        """创建订单"""
        # 实现...
        pass

    @classmethod
    def from_config(cls, config: dict) -> 'OrderService':
        """类方法工厂"""
        return cls(db_session=config['db'])

    @staticmethod
    def validate_items(items: List[dict]) -> bool:
        """静态方法"""
        return len(items) > 0

    @property
    def is_connected(self) -> bool:
        """属性装饰器"""
        return self.db_session is not None
```

### 4.2 继承与多态
```python
from abc import ABC, abstractmethod

class PaymentProcessor(ABC):
    """支付处理器抽象基类"""

    @abstractmethod
    def process(self, amount: float) -> bool:
        """处理支付"""
        pass


class WeChatPayment(PaymentProcessor):
    """微信支付实现"""

    def process(self, amount: float) -> bool:
        # 具体实现
        return True
```

---

## 5. 资源管理

### 5.1 上下文管理器
```python
# ✓ 使用 with 语句管理资源
with open("file.txt", "r") as f:
    content = f.read()
    # 自动关闭文件

# 自定义上下文管理器
from contextlib import contextmanager

@contextmanager
def database_transaction(session):
    """数据库事务上下文管理器"""
    try:
        session.begin()
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
```

### 5.2 使用 contextlib
```python
from contextlib import suppress, contextmanager

# 抑制特定异常
with suppress(FileNotFoundError):
    os.remove("temp.file")

# 计时上下文
@contextmanager
def timer(name: str):
    start = time.time()
    yield
    print(f"{name} took {time.time() - start:.2f}s")

with timer("database_query"):
    results = db.query("SELECT * FROM users")
```

---

## 6. 并发与异步

### 6.1 异步编程
```python
import asyncio

async def fetch_user(user_id: int) -> dict:
    """异步获取用户"""
    await asyncio.sleep(0.1)  # 模拟 IO
    return {"id": user_id, "name": "John"}

async def main():
    # 并发执行
    results = await asyncio.gather(
        fetch_user(1),
        fetch_user(2),
        fetch_user(3),
    )
    return results

# 运行异步代码
asyncio.run(main())
```

### 6.2 线程池与进程池
```python
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

def process_data(data: dict) -> dict:
    # CPU 密集型任务用 ProcessPoolExecutor
    return data

# IO 密集型用 ThreadPoolExecutor
with ThreadPoolExecutor(max_workers=10) as executor:
    results = executor.map(process_data, data_list)
```

---

## 7. 日志与调试

### 7.1 日志规范
```python
import logging

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

# 使用日志级别
logger.debug("调试信息")
logger.info("普通信息")
logger.warning("警告信息")
logger.error("错误信息")
logger.critical("严重错误")

# 异常堆栈
try:
    risky_operation()
except Exception as e:
    logger.exception("操作失败")  # 自动记录堆栈信息
```

### 7.2 调试技巧
```python
# 1. 使用 breakpoint() 进入调试器 (Python 3.7+)
def complex_function(x, y):
    breakpoint()  # 程序在此暂停
    return x + y

# 2. 使用 pdb
import pdb; pdb.set_trace()

# 3. 使用 assert 进行断言
def divide(a, b):
    assert b != 0, "Divisor cannot be zero"
    return a / b
```

---

## 8. 性能优化

### 8.1 列表推导式与生成器
```python
# ✓ 列表推导式 - 用于构建列表
squares = [x**2 for x in range(1000)]

# ✓ 生成器表达式 - 用于大数据集，节省内存
total = sum(x**2 for x in range(1000000))

# ✓ 生成器函数 - 处理流式数据
def process_large_file(filepath):
    with open(filepath) as f:
        for line in f:
            yield process_line(line)

# ✗ 避免：在循环中append
squares = []
for x in range(1000):
    squares.append(x**2)  # 每次append都有开销
```

### 8.2 使用内置函数和标准库
```python
# ✓ 使用内置函数（C实现，速度快）
total = sum(numbers)
max_value = max(numbers)
min_value = min(numbers)
any_true = any(condition(x) for x in items)
all_true = all(condition(x) for x in items)

# ✓ 使用 itertools 处理迭代器
from itertools import chain, islice, tee, zip_longest

combined = chain(list1, list2)          # 连接多个迭代器
first_ten = islice(large_iterator, 10)   # 切片迭代器
iter1, iter2 = tee(iterator)            # 复制迭代器
zipped = zip_longest(list1, list2)      # 长度不一致时的zip

# ✓ 使用 operator 模块
from operator import itemgetter, attrgetter, methodcaller

# 替代 lambda: itemgetter 更快
get_name = itemgetter('name')
names = map(get_name, users)            # 比 lambda x: x['name'] 快

# 替代 lambda: attrgetter 更快
get_age = attrgetter('age')
ages = map(get_age, users)              # 比 lambda x: x.age 快
```

### 8.3 字符串操作优化
```python
# ✓ 使用 join 连接字符串（O(n)）
result = ''.join(list_of_strings)

# ✗ 避免使用 + 连接大量字符串（O(n²)）
result = ''
for s in list_of_strings:
    result += s  # 每次都创建新字符串

# ✓ 使用 f-string 格式化（Python 3.6+，最快）
name = "John"
age = 25
message = f"Hello, {name}. You are {age} years old."

# ✓ 使用 format 次选
message = "Hello, {}. You are {} years old.".format(name, age)

# ✗ 避免 % 格式化（旧式，较慢）
message = "Hello, %s. You are %d years old." % (name, age)

# ✓ 字符串查找：in 操作符
if substring in text:          # O(n) 但优化过
    pass

# ✓ 正则表达式预编译
import re
PATTERN = re.compile(r'\d+')

def find_numbers(text):
    return PATTERN.findall(text)     # 比每次 re.findall 快
```

### 8.4 字典和集合操作优化
```python
# ✓ 使用字典推导式
squares_dict = {x: x**2 for x in range(100)}

# ✓ 使用 set 进行成员查找（O(1)）
unique_items = set(items)
if item in unique_items:           # O(1)
    pass

# ✗ 避免在列表中查找（O(n)）
if item in items:                  # O(n)
    pass

# ✓ 使用 dict.get() 避免两次查找
# ✗ 慢：两次查找
if 'key' in my_dict:
    value = my_dict['key']

# ✓ 快：一次查找
value = my_dict.get('key', default_value)

# ✓ 使用 defaultdict 避免键存在检查
from collections import defaultdict

counter = defaultdict(int)
for item in items:
    counter[item] += 1              # 不需要检查键是否存在

# ✓ 使用 setdefault 或 setdefault 替代多次查找
# ✗ 慢
if key not in my_dict:
    my_dict[key] = []
my_dict[key].append(value)

# ✓ 快
my_dict.setdefault(key, []).append(value)
```

### 8.5 循环优化
```python
# ✓ 将函数调用移到循环外
# ✗ 慢：每次循环都调用函数
for item in items:
    result.append(process(item))

# ✓ 快：使用 map 或列表推导式
result = [process(item) for item in items]
result = list(map(process, items))

# ✓ 使用局部变量（避免全局查找）
def process_fast(items):
    append = list.append  # 局部变量
    result = []
    for item in items:
        result.append(item)  # 比全局 list.append 快
    return result

# ✓ 避免在循环中访问属性
# ✗ 慢
for item in items:
    item.value = item.value * 2

# ✓ 快：使用局部变量
for item in items:
    value = item.value
    value = value * 2
    item.value = value
```

### 8.6 数据库查询优化

#### 核心原则：禁止在循环中查询数据库

无论使用什么数据库访问方式，都必须避免在循环中执行查询。这是最常见的性能问题，会导致 N+1 查询问题。

---

#### Django ORM 最佳实践

```python
# ✗ 错误: 在循环中查询数据库（N+1 问题）
for user_id in user_ids:
    user = User.objects.get(id=user_id)  # 每次循环都查一次数据库
    print(user.name)

# ✓ 正确: 使用批量查询（一次查询获取所有数据）
users = User.objects.filter(id__in=user_ids)  # 只查询一次
for user in users:
    print(user.name)

# ✗ 错误: 在循环中执行关联查询
for order in orders:
    items = order.items.all()  # 每次都触发一次查询
    print(items)

# ✓ 正确: 使用 select_related 预加载外键关系（一对一、多对一）
orders = Order.objects.select_related('user', 'shipping_address').all()
for order in orders:
    # user 和 shipping_address 已经预加载
    print(order.user.name, order.shipping_address.city)

# ✓ 正确: 使用 prefetch_related 预加载多对多/反向关系
from django.db.models import Prefetch

orders = Order.objects.prefetch_related(
    Prefetch('items', queryset=OrderItem.objects.select_related('product'))
).all()
for order in orders:
    # items 已经预加载，不会触发额外查询
    items = order.items.all()
    print(items)

# 批量操作
# ✗ 错误: 逐条插入
for item in items:
    Item.objects.create(name=item['name'])  # N 次插入

# ✓ 正确: 使用 bulk_create 批量插入
Item.objects.bulk_create([
    Item(name=item['name'])
    for item in items
])  # 1 次批量插入

# ✗ 错误: 逐条更新
for item in items:
    item.value = new_value
    item.save()  # N 次更新

# ✓ 正确: 使用 bulk_update 批量更新
for item in items:
    item.value = new_value
Item.objects.bulk_update(items, ['value'])  # 1 次批量更新

# ✓ 正确: 使用 queryset.update() 批量更新
Item.objects.filter(category='electronics').update(value=new_value)

# 查询结果缓存
# ✗ 错误: 重复评估 queryset
orders = Order.objects.filter(status='pending')
if orders:  # 第一次查询
    pass
for order in orders:  # 第二次查询
    pass
count = orders.count()  # 第三次查询

# ✓ 正确: 使用 list() 缓存结果
orders = list(Order.objects.filter(status='pending'))  # 只查询一次
if orders:
    pass
for order in orders:  # 使用缓存
    pass
count = len(orders)  # 使用缓存

# 只查询需要的字段
# ✗ 查询所有字段
users = User.objects.all()

# ✓ 只查询需要的字段
users = User.objects.values('id', 'name', 'email')

# ✓ 只查询需要的字段（返回模型实例）
users = User.objects.only('id', 'name', 'email')

# ✓ 排除不需要的字段
users = User.objects.defer('large_field', 'temporary_data')

# 使用 exists() 代替遍历检查
# ✗ 慢
if User.objects.filter(email='test@example.com'):
    pass

# ✓ 快: 只判断是否存在
if User.objects.filter(email='test@example.com').exists():
    pass
```

---

#### SQLAlchemy ORM 最佳实践

```python
from sqlalchemy.orm import selectinload, joinedload, subqueryload
from sqlalchemy import select, update, delete

# ✗ 错误: 在循环中查询
for user_id in user_ids:
    user = session.query(User).filter_by(id=user_id).one()  # N 次查询
    print(user.name)

# ✓ 正确: 使用 in_ 批量查询
users = session.query(User).filter(User.id.in_(user_ids)).all()  # 1 次查询
for user in users:
    print(user.name)

# ✗ 错误: 在循环中访问关联对象
for order in orders:
    print(order.user.name)  # 每次都触发 lazy loading

# ✓ 正确: 使用 joinedload 预加载（类似 Django select_related）
from sqlalchemy.orm import joinedload

orders = session.query(Order).options(
    joinedload(Order.user),
    joinedload(Order.shipping_address)
).all()
for order in orders:
    print(order.user.name)  # 已经预加载

# ✓ 正确: 使用 selectinload 预加载一对多/多对多
from sqlalchemy.orm import selectinload

orders = session.query(Order).options(
    selectinload(Order.items).selectinload(OrderItem.product)
).all()
for order in orders:
    for item in order.items:  # 已经预加载
        print(item.product.name)

# ✓ 使用现代 2.0 风格查询
stmt = select(User).where(User.id.in_(user_ids))
users = session.execute(stmt).scalars().all()

# 批量操作
# ✗ 错误: 逐条插入
for item_data in items_data:
    item = Item(name=item_data['name'])
    session.add(item)  # 需要多次 flush
session.commit()

# ✓ 正确: 使用 bulk_save_objects 批量插入
from sqlalchemy.orm import bulk_save_objects

items = [Item(name=item_data['name']) for item_data in items_data]
session.bulk_save_objects(items)
session.commit()

# ✓ 正确: 使用 core insert() 批量插入
from sqlalchemy.dialects.mysql import insert

stmt = insert(Item).values([
    {'name': item['name']} for item in items_data
])
session.execute(stmt)
session.commit()

# 批量更新
# ✗ 错误: 逐条更新
for item in items:
    item.status = 'processed'
    session.add(item)  # N 次更新
session.commit()

# ✓ 正确: 使用 update() 批量更新
stmt = update(Item).where(Item.category == 'old').values(status='archived')
session.execute(stmt)
session.commit()

# 只查询需要的列
# ✗ 查询所有列
users = session.query(User).all()

# ✓ 只查询需要的列
users = session.query(User.id, User.name, User.email).all()

# ✓ 使用 load_only 只加载特定列
from sqlalchemy.orm import load_only

users = session.query(User).options(load_only(User.name, User.email)).all()

# 判断是否存在
# ✗ 慢
exists = session.query(User).filter_by(email='test@example.com').first() is not None

# ✓ 快: 使用 exists()
from sqlalchemy import exists

stmt = select().where(
    session.query(User).filter_by(email='test@example.com').exists()
)
result = session.execute(stmt).scalar()
```

---

#### 原生 SQL 最佳实践

```python
import psycopg2
from typing import List, Dict

# ✗ 错误: 在循环中执行 SQL
conn = psycopg2.connect(...)
cursor = conn.cursor()

for user_id in user_ids:
    cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))  # N 次查询
    user = cursor.fetchone()
    print(user)

# ✓ 正确: 使用 IN 子句批量查询
cursor.execute(
    "SELECT * FROM users WHERE id = ANY(%s)",
    (list(user_ids),)
)  # 1 次查询
users = cursor.fetchall()

# ✓ 正确: 使用 executemany（适用于不同参数的批量操作）
data = [('name1', 'email1'), ('name2', 'email2'), ('name3', 'email3')]
cursor.executemany(
    "INSERT INTO users (name, email) VALUES (%s, %s)",
    data
)  # 优化后的批量插入
conn.commit()

# ✓ 正确: 使用 COPY 命令（PostgreSQL 大批量数据）
import io

data = io.StringIO()
data.write("name1\temail1\n")
data.write("name2\temail2\n")
data.seek(0)

cursor.copy_from(data, 'users', columns=('name', 'email'))
conn.commit()

# ✓ 正确: 使用事务批量操作
def batch_update(user_ids: List[int], new_status: str):
    conn = psycopg2.connect(...)
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN")
        # 使用 update with case when 批量更新不同值
        cursor.execute("""
            UPDATE users
            SET status = %s
            WHERE id = ANY(%s)
        """, (new_status, list(user_ids)))
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise

# 使用连接池
# ✗ 错误: 每次查询都创建新连接
for query in queries:
    conn = psycopg2.connect(...)
    cursor = conn.cursor()
    cursor.execute(query)
    conn.close()

# ✓ 正确: 使用连接池
from psycopg2 import pool

connection_pool = pool.SimpleConnectionPool(
    minconn=1,
    maxconn=10,
    dbname='mydb',
    user='user',
    password='pass'
)

conn = connection_pool.getconn()
try:
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users")
finally:
    connection_pool.putconn(conn)
```

---

#### MongoDB 最佳实践

```python
from pymongo import MongoClient, UpdateOne
from bson.objectid import ObjectId

# ✗ 错误: 在循环中查询
client = MongoClient('mongodb://localhost:27017/')
db = client['mydb']
collection = db['users']

for user_id in user_ids:
    user = collection.find_one({'_id': ObjectId(user_id)})  # N 次查询
    print(user['name'])

# ✓ 正确: 使用 $in 批量查询
users = collection.find({'_id': {'$in': [ObjectId(uid) for uid in user_ids]}})  # 1 次查询
for user in users:
    print(user['name'])

# 批量操作
# ✗ 错误: 逐条插入
for item_data in items_data:
    collection.insert_one(item_data)  # N 次网络往返

# ✓ 正确: 使用 insert_many 批量插入
collection.insert_many(items_data)  # 1 次网络往返

# ✗ 错误: 逐条更新
for item_id in item_ids:
    collection.update_one(
        {'_id': ObjectId(item_id)},
        {'$set': {'status': 'processed'}}
    )  # N 次网络往返

# ✓ 正确: 使用 bulk_write 批量更新
from pymongo import UpdateOne

operations = [
    UpdateOne(
        {'_id': ObjectId(item_id)},
        {'$set': {'status': 'processed'}}
    )
    for item_id in item_ids
]
collection.bulk_write(operations)  # 1 次网络往返

# ✓ 正确: 使用 update_many 批量更新相同值
collection.update_many(
    {'category': 'old'},
    {'$set': {'status': 'archived'}}
)

# 投影：只查询需要的字段
# ✗ 查询所有字段
users = collection.find({'status': 'active'})

# ✓ 只查询需要的字段
users = collection.find(
    {'status': 'active'},
    {'name': 1, 'email': 1, '_id': 1}  # 1 表示包含，0 表示排除
)

# ✓ 排除大字段
users = collection.find(
    {'status': 'active'},
    {'large_data': 0, 'temp_data': 0}
)

# 判断是否存在
# ✗ 慢: 查询所有文档
exists = collection.count_documents({'email': 'test@example.com'}) > 0

# ✓ 快: 只判断是否存在（使用 limit(1)）
exists = collection.find_one({'email': 'test@example.com'}, {'_id': 1}) is not None

# 索引提示
# ✓ 使用索引提示强制使用特定索引
collection.find({'status': 'active'}).hint('status_1')

# 聚合管道
# ✗ 错误: 在 Python 中处理数据
orders = collection.find({'status': 'completed'})
total = 0
for order in orders:
    total += order['amount']  # 在应用层聚合

# ✓ 正确: 使用聚合管道在数据库层处理
pipeline = [
    {'$match': {'status': 'completed'}},
    {'$group': {'_id': None, 'total': {'$sum': '$amount'}}}
]
result = list(collection.aggregate(pipeline))
total = result[0]['total'] if result else 0
```

### 8.7 数据结构选择
```python
# ✓ 根据使用场景选择合适的数据结构

# 列表 - 适合有序、频繁索引访问
my_list = [1, 2, 3, 4, 5]
value = my_list[2]              # O(1)

# 集合 - 适合成员查找、去重
my_set = {1, 2, 3, 4, 5}
exists = 5 in my_set            # O(1)

# 字典 - 适合键值查找、计数
my_dict = {'a': 1, 'b': 2}
value = my_dict['a']            # O(1)

# deque - 适合头部/尾部频繁插入删除
from collections import deque
d = deque([1, 2, 3])
d.appendleft(0)                 # O(1)
d.pop()                         # O(1)

# namedtuple - 适合轻量级数据类（比类快）
from collections import namedtuple
Point = namedtuple('Point', ['x', 'y'])
p = Point(1, 2)

# dataclass - 适合需要默认值和方法的类（Python 3.7+）
from dataclasses import dataclass

@dataclass
class Point:
    x: int
    y: int
```

### 8.8 并发和异步
```python
# ✓ 使用 asyncio 处理 IO 密集型任务
import asyncio

async def fetch_data(url):
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            return await response.json()

async def main():
    results = await asyncio.gather(
        fetch_data(url1),
        fetch_data(url2),
        fetch_data(url3),
    )
    return results

# ✓ 使用 ThreadPoolExecutor 处理阻塞IO
from concurrent.futures import ThreadPoolExecutor

def blocking_io_task(url):
    return requests.get(url).json()

with ThreadPoolExecutor(max_workers=10) as executor:
    results = executor.map(blocking_io_task, urls)

# ✓ 使用 ProcessPoolExecutor 处理CPU密集型任务
from concurrent.futures import ProcessPoolExecutor

def cpu_intensive_task(data):
    return complex_calculation(data)

with ProcessPoolExecutor() as executor:
    results = executor.map(cpu_intensive_task, data_list)
```

### 8.9 内存优化
```python
# ✓ 使用 __slots__ 减少内存占用
class User:
    __slots__ = ['name', 'email', 'age']  # 省约 40% 内存

    def __init__(self, name, email, age):
        self.name = name
        self.email = email
        self.age = age

# ✓ 使用生成器避免创建大列表
def process_large_data():
    with open('large_file.txt') as f:
        for line in f:                     # 逐行处理
            yield process_line(line)

# ✓ 使用弱引用避免循环引用
import weakref

class Node:
    def __init__(self, value):
        self.value = value
        self.parent = None
        self.children = []

    def add_child(self, child):
        self.children.append(weakref.ref(child))  # 弱引用
        child.parent = weakref.ref(self)
```

### 8.10 性能测量和 profiling
```python
# ✓ 使用 timeit 测量小段代码
import timeit

time = timeit.timeit(
    'sum(range(1000))',
    number=10000,
    globals=globals()
)
print(f"平均时间: {time/10000:.6f}秒")

# ✓ 使用 cProfile 分析代码性能
import cProfile

cProfile.run('my_function()')

# ✓ 使用 line_profiler 逐行分析
# pip install line_profiler
# @profile
# def my_function():
#     ...

# ✓ 使用 memory_profiler 分析内存
# pip install memory_profiler
# python -m memory_profiler my_script.py
```

---

## 9. 安全规范

### 9.1 SQL 注入防护
```python
# ✗ 错误: SQL 注入风险
query = f"SELECT * FROM users WHERE name = '{user_name}'"

# ✓ 正确: 使用参数化查询
cursor.execute("SELECT * FROM users WHERE name = %s", (user_name,))
```

### 9.2 敏感信息处理
```python
import os
from dotenv import load_dotenv

# ✓ 使用环境变量
load_dotenv()
api_key = os.getenv('API_KEY')

# ✗ 禁止硬编码
# api_key = "sk-1234567890"
```

---

## 10. 文档规范

### 10.1 Docstring 格式（必须，Sphinx/reST 风格）

**所有函数必须编写 Sphinx 风格的 docstring，按固定顺序包含：`:param` 参数名、`:type` 参数类型、`:return` 返回值描述、`:rtype` 返回值类型。**

```python
def calculate_discount(price: float, discount_rate: float) -> float:
    """
    计算折扣后的价格
    :param price: 原价
    :type price: float
    :param discount_rate: 折扣率,范围 0-1
    :type discount_rate: float
    :return: 折扣后的价格
    :rtype: float
    :raises ValueError: 当折扣率不在有效范围内时
    """
    if not 0 <= discount_rate <= 1:
        raise ValueError("折扣率必须在 0-1 之间")
    return price * (1 - discount_rate)
```

**Docstring 编写顺序（严格按此顺序，不可调换）**：
1. 先写函数主要功能描述
2. 再用 `:param` 描述每个形参的含义，紧跟 `:type` 描述类型
3. 最后 `:return` 说明返回值，`:rtype` 说明返回类型
4. 不要留 `_description_` 占位符，必须填写实际描述

```python
# ✓ 正确: 完整的 Sphinx 风格 docstring
def get_order_list(group_id: int, page: int, page_size: int) -> Dict[str, any]:
    """
    获取订单列表
    :param group_id: 商户ID
    :type group_id: int
    :param page: 页码
    :type page: int
    :param page_size: 每页数量
    :type page_size: int
    :return: 订单列表及分页信息
    :rtype: Dict[str, any]
    """
    pass

# ✗ 错误: 缺少 :type / :rtype
def get_order_list(group_id, page, page_size):
    """
    获取订单列表
    :param group_id: 商户ID
    :param page: 页码
    """
    pass

# ✗ 错误: 使用 Google 风格（本项目统一用 Sphinx）
def get_order_list(group_id, page, page_size):
    """
    获取订单列表

    Args:
        group_id (int): 商户ID
        page (int): 页码

    Returns:
        Dict[str, any]: 订单列表
    """
    pass
```

### 10.2 类型注解与 Docstring 结合
```python
from typing import Optional

class UserService:
    """用户服务类,提供用户的增删改查操作"""

    def get_user(self, user_id: int) -> Optional[dict]:
        """
        根据用户 ID 获取用户信息
        :param user_id: 用户唯一标识
        :type user_id: int
        :return: 用户信息字典,如果用户不存在则返回 None
        :rtype: Optional[dict]
        """
        return self.db.query(f"SELECT * FROM users WHERE id = {user_id}")
```

---

## 11. 测试规范

### 11.1 单元测试
```python
import unittest
from unittest.mock import Mock, patch

class TestUserService(unittest.TestCase):
    """用户服务测试类"""

    def setUp(self):
        """每个测试前执行"""
        self.service = UserService(db=Mock())

    def tearDown(self):
        """每个测试后执行"""
        pass

    def test_get_user_success(self):
        """测试成功获取用户"""
        # Arrange
        user_id = 1
        self.service.db.query.return_value = {"id": 1, "name": "John"}

        # Act
        result = self.service.get_user(user_id)

        # Assert
        self.assertEqual(result["id"], 1)
        self.assertEqual(result["name"], "John")

    @patch('user_service.requests.get')
    def test_external_api_call(self, mock_get):
        """测试外部 API 调用"""
        mock_get.return_value.status_code = 200
        response = self.service.fetch_external_data()
        self.assertEqual(response.status_code, 200)
```

### 11.2 pytest 风格
```python
import pytest

@pytest.fixture
def user_service():
    """测试夹具"""
    return UserService(db=Mock())

@pytest.mark.parametrize("input,expected", [
    (100, 80),
    (50, 40),
    (0, 0),
])
def test_calculate_discount(user_service, input, expected):
    """参数化测试"""
    assert user_service.calculate_discount(input, 0.2) == expected

def test_get_user_not_found(user_service):
    """测试用户不存在"""
    user_service.db.query.return_value = None
    assert user_service.get_user(999) is None
```

---

## 12. Django/Flask 特定规范

### 12.1 Django 模型
```python
from django.db import models

class Order(models.Model):
    """订单模型"""
    STATUS_CHOICES = [
        ('pending', '待处理'),
        ('completed', '已完成'),
        ('cancelled', '已取消'),
    ]

    user = models.ForeignKey('User', on_delete=models.CASCADE)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
        ]

    def __str__(self):
        return f"Order {self.id} - {self.user.name}"

    def save(self, *args, **kwargs):
        # 保存前的逻辑
        super().save(*args, **kwargs)
        # 保存后的逻辑
```

### 12.2 Flask 视图
```python
from flask import Blueprint, request, jsonify

bp = Blueprint('orders', __name__, url_prefix='/api/orders')

@bp.route('', methods=['POST'])
def create_order():
    """创建订单"""
    data = request.get_json()
    # 验证
    if not data or 'items' not in data:
        return jsonify({'error': 'Invalid data'}), 400

    # 业务逻辑
    order = OrderService.create(data)

    return jsonify(order.to_dict()), 201
```

---

## 13. 代码审查检查清单

在提交代码前，确保：

- [ ] 代码符合 PEP 8 规范（使用 `black` 格式化）
- [ ] 使用绝对路径导入，禁止相对路径导入（`from .xxx`）
- [ ] 没有使用通配符导入（`from module import *`）
- [ ] 删除了未使用的导入
- [ ] 导入顺序正确：标准库 → 第三方库 → 本地导入
- [ ] 添加了类型注解（形参和返回值，优先使用 `typing` 模块）
- [ ] 添加了 docstring（Sphinx 风格：`:param`/`:type`/`:return`/`:rtype`）
- [ ] 新增文件包含文件头注释（`@Project/@File/@Author/@Date/@Desc`）
- [ ] 命名不与关键字或内置函数冲突
- [ ] 异常处理恰当
- [ ] 没有硬编码的敏感信息
- [ ] 使用了上下文管理器管理资源
- [ ] 添加了适当的日志
- [ ] **没有在循环中查询数据库（使用批量查询、select_related、prefetch_related）**
- [ ] **数据库操作使用了批量方法（bulk_create、bulk_update）**
- [ ] **只查询需要的字段（values、only、defer）**
- [ ] 编写了单元测试
- [ ] 通过了 `pylint`/`flake8` 检查
- [ ] 通过了 `mypy` 类型检查

---

## 14. 推荐工具

```bash
# 代码格式化
pip install black isort

# 代码检查
pip install pylint flake8 mypy

# 类型检查
mypy your_project/

# 格式化
black your_project/
isort your_project/

# 检查
pylint your_project/
flake8 your_project/
```

---

## 规范优先级

1. **必须遵守**: PEP 8 基础规范、异常处理、安全问题
2. **强烈建议**: 类型注解、docstring、资源管理
3. **推荐使用**: Python 3.12 新特性、性能优化技巧
