#!/usr/bin/env python
# -*- coding: UTF-8 -*-
# @Project: GMCustomerService
# @File: config.py
# @Author: 金松
# @Date: 2026/7/6
# @Desc: 多环境配置加载, 通过真实环境变量 APP_ENV 决定加载 .env.{env} 文件

import os
from functools import lru_cache
from typing import Any, Dict, List, Literal, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvType = Literal["development", "staging", "production"]

_VALID_ENVS = ("development", "staging", "production")


def _resolve_env() -> EnvType:
    """
    从真实环境变量读取并校验 APP_ENV
    :return: 合法的环境标识
    :rtype: EnvType
    :raises RuntimeError: APP_ENV 非法时抛出
    """
    raw = os.getenv("APP_ENV", "development")
    if raw not in _VALID_ENVS:
        valid_envs = "/".join(_VALID_ENVS)
        raise RuntimeError(f"APP_ENV 取值非法: {raw!r}, 必须是 {valid_envs} 之一")
    return raw  # type: ignore[return-value]


# APP_ENV 必须是真实环境变量, 不写进任何 .env 文件
APP_ENV: EnvType = _resolve_env()


class Settings(BaseSettings):
    """
    应用配置
    取值优先级: 真实环境变量 > .env.{APP_ENV} 文件 > 字段默认值
    """

    model_config = SettingsConfigDict(
        env_file=f".env.{APP_ENV}",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    # ---- 应用 ----
    APP_NAME: str = "GMCustomerService"
    ENV: EnvType = APP_ENV
    DEBUG: bool = APP_ENV == "development"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000

    # ---- 数据库 (asyncpg 驱动) ----
    DATABASE_URL: str = Field(default="REDACTED")

    # ---- Redis (分拆注入: host/port 进 ConfigMap, password 进 Secret) ----
    REDIS_HOST: str = "127.0.0.1"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""

    # ---- 安全 ----
    SECRET_KEY: str = Field(...)  # 必填, 无默认值
    JWT_ALGORITHM: str = "HS256"
    # access_token 有效期 (分钟): 30min 限制泄露窗口 (R6: 180→30 BREAKING)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    # refresh_token 绝对超时 (天): 7 天免登, 从 session_created_at 起算, 轮换不延长
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    # refresh 轮换宽限期 (秒): 兼容多标签页/HTTP+WS 并发, 宽限命中复用 active refresh 不增发 jti
    REFRESH_GRACE_SECONDS: int = 60
    # Redis 会话 key 加盐 (必填, .env 注入): HMAC-SHA256 盐, 防 Redis dump 泄露后用户去匿名化
    REFRESH_KEY_SALT: str = Field(...)  # 必填, 无默认值

    # ---- LLM ----
    LLM_API_KEY: str = Field(...)  # 必填, 无默认值
    LLM_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"
    # 单次 LLM 响应 token 上限: 显式约束避免 DeepSeek 默认值截断结构化输出 (chat_analysis_report 多维分析)
    LLM_MAX_TOKENS: int = 8192
    # 单次 LLM 请求超时 (秒): DeepSeek 处理运营分析 (大批量群聊文本) 正常 30-90s, 默认 120s;
    # 配合 LLMClient retry_times=2 最坏 360s 后最终失败, 不会无限 hang 阻塞消费者 worker
    LLM_REQUEST_TIMEOUT: int = 120
    # 聊天分析中不需要回复的客户收尾消息（JSON 数组，可通过 .env.{APP_ENV} 覆盖）
    CHAT_ANALYSIS_ENDING_MESSAGE_TEXTS: List[str] = [
        "好的",
        "找到了",
        "好嘞",
        "收到",
        "好了",
        "可以了",
        "谢谢",
        "哦",
    ]
    # 聊天分析超时阈值（秒）——仅离线脚本使用（scripts/migrate_binding_groups.py 等），
    # 线上日报超时判定走控制中心日报超时独立配置（report_timeout.* 键, spec: chat-reply-timeout-metric）
    CHAT_ANALYSIS_TIMEOUT_SECONDS: int = 900
    # 聊天分析连续重复消息爆发阈值：同一 (sender_type, from_user, content) 连续重复 >= 此值则整段丢弃（不进入分析）
    CHAT_ANALYSIS_DUPLICATE_BURST_THRESHOLD: int = 5
    # 聊天分析报告 LLM 总开关（部署层注入）：False 时定时任务以 skip_llm=True 运行，
    # 跳过意图分类与三维 LLM 分析（配对/KPI/行为数据照常生成），不改代码即可启停大模型调用
    # 默认关闭：定时任务报告当前仅需时效统计，避免无谓的大模型消耗；需要分析维度时置 True
    CHAT_ANALYSIS_LLM_ENABLED: bool = False
    # 意图分类确定性预过滤：短文本命中收尾词表直接归 acknowledgment（不送 LLM）；空内容/图片占位归 noise
    CHAT_ANALYSIS_INTENT_PREFILTER_ENABLED: bool = True
    CHAT_ANALYSIS_INTENT_ACK_WORDS: List[str] = [
        "好的",
        "好嘞",
        "好滴",
        "好哟",
        "嗯",
        "嗯嗯",
        "哦",
        "哦哦",
        "ok",
        "OK",
        "Okay",
        "收到",
        "明白",
        "明白了",
        "了解",
        "知道了",
        "懂了",
        "谢谢",
        "多谢",
        "感谢",
        "辛苦了",
        "谢谢啦",
        "感谢啦",
        "麻烦你了",
        "👍",
        "👌",
    ]
    # LLM 分析限定为消息最多的前 N 个群（None=全量；仅影响 LLM 维度，配对/KPI 不受影响）
    CHAT_ANALYSIS_MAX_LLM_ROOMS: Optional[int] = None
    # 客户视角/问题视角两批合并为单批调用（省一份 transcript 输入；单次输出变长，默认关闭）
    CHAT_ANALYSIS_MERGE_BATCHES: bool = False

    # ---- CORS ----
    CORS_ORIGINS: List[str] = ["http://localhost:5173"]

    # ---- 对话 WebSocket ----
    WELCOME_MESSAGE: str = "您好，我是智能客服，很高兴为您服务，请问有什么可以帮您？"

    # ---- 企微会话存档 ----
    WEWORK_CORPID: str = ""
    # SDK密钥(会话内容存档解密)
    WEWORK_CONTACT_SECRET: str = ""
    # 获取外部群详情的access_token密钥
    WEWORK_CORP_SECRET: str = ""
    WEWORK_RSA_PRIVATE_KEY_PATH: str = ""
    WEWORK_SDK_LIB_PATH: str = "./lib/libWeWorkFinanceSdk_C.so"
    WEWORK_TIMEOUT: int = 30
    WEWORK_TARGET_USERID: str = "maiyun"

    # ---- 企微会话存档增量采集 ----
    # 增量采集轮询间隔（分钟）：interval 触发器周期，注册时 clamp 到下限 1
    CHAT_SYNC_INTERVAL_MINUTES: int = 5
    # 群详情 Redis 跨轮缓存 TTL（秒）：get_group_detail 结果（含失败 False 哨兵）跨采集轮复用
    CHAT_SYNC_ROOM_DETAIL_TTL_SECONDS: int = 86400

    # ---- 统一群绑定 ----
    # 绑定口径读取源：unified=room_bindings 统一绑定（默认）；legacy=绑定组三表（回滚对账用）
    BINDING_SOURCE: str = "unified"

    # ---- 企微应用消息推送（聊天分析报告）----
    WEWORK_BOT_AGENT_ID: str = ""
    WEWORK_BOT_SECRET: str = ""
    # 接收人 userid 列表（JSON 字符串，pydantic-settings 会自动解析）
    WEWORK_BOT_RECEIVERS: List[str] = ["wansilei"]
    # 接收标签 tagid 列表（JSON 字符串，与 RECEIVERS 可同时生效，totag 寻址）
    WEWORK_BOT_TAGS: List[int] = []

    # ---- 报告分享（静态 HTML + COS + Redis token）----
    # 分享 token / COS 文件有效期（天）：Redis 双向键 TTL 与过期清理任务共用此口径
    REPORT_SHARE_TOKEN_TTL_DAYS: int = 30
    # 每日报告批处理完成后自动签发分享链接并企微推送（默认关闭，IP 白名单就绪后开启）
    REPORT_SHARE_AUTO_PUSH: bool = True
    # 分享页渲染接口对外基础 URL（如 https://gmcs.xxx.com/api）：分享链接 = {此值}/share/report/{token}；
    # 必须带 /api 前缀 — nginx 仅将 /api/ 反代到后端并剥离该前缀，裸域名会落入前端 SPA 首页；
    # 为空时签发分享报业务错误（拼出的链接无法被企微浏览器访问）
    REPORT_SHARE_PAGE_BASE_URL: str = ""

    # ---- 知识库 (Qdrant) ----
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION: str = "knowledge"

    # ---- RAG 混合检索 ----
    # 稠密向量检索权重 (与关键词权重之和须为 1.0)
    RAG_DENSE_WEIGHT: float = 0.6
    # 关键词检索权重 (PG jieba 词级 ILIKE)
    RAG_KEYWORD_WEIGHT: float = 0.4
    # 最终返回的 top-K 结果数
    RAG_TOP_K: int = 3
    # 检索结果最低分数阈值
    RAG_SCORE_THRESHOLD: float = 0.4
    # 候选检索数量 (重排序前)
    RAG_CANDIDATE_LIMIT: int = 10

    # ---- 向量化模型 (阿里百炼) ----
    EMBEDDING_API_KEY: str = Field(...)  # 必填, 无默认值
    EMBEDDING_BASE_URL: str = "https://ws-j8rtwq3dnmt08gip.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    EMBEDDING_MODEL: str = "text-embedding-v3"
    EMBEDDING_DIMENSIONS: int = 1024

    # ---- 文件上传 ----
    KNOWLEDGE_MAX_FILE_SIZE_MB: int = 10

    # ---- COS (腾讯云对象存储) ----
    COS_SECRET_ID: str = Field(...)  # 必填, 无默认值
    COS_SECRET_KEY: str = Field(...)  # 必填, 无默认值
    COS_REGION: str = Field(...)  # 必填, 无默认值
    COS_BUCKET: str = Field(...)  # 必填, 无默认值

    # ---- 文件资产兜底清理 (scheduler) ----
    KNOWLEDGE_CLEANUP_INTERVAL_MINUTES: int = 5  # job 扫描间隔 (分钟)
    KNOWLEDGE_CLEANUP_PENDING_TIMEOUT_MINUTES: int = 10  # pending_delete_at 超时阈值 (分钟)

    # ---- Webhook 匿名接入 ----
    # 有机云IP白名单
    WEBHOOK_IP_WHITELIST: List[str] = [
        "47.113.123.70",
        "120.78.7.228",
        "120.77.149.40",
        "47.113.120.80",
        "127.0.0.1",
    ]
    WEBHOOK_ROBOT_CONFIG: Dict[str, Dict[str, Any]] = {
        "3b9784a2c69c4381aa4529612b35bb4f": {
            "agent_id": "customer_service",
            # 1有机云
            "send_source": 1,
            "access_key": "jinsong",
            "access_secret": "Js123456",
            "api_base_url": "https://www.yjiyun.com",
            "robot_name": "麦闪闪2",
            "client": "yjy_wework",
        }
    }

    @property
    def FASTSTREAM_REDIS_URL(self) -> str:
        """
        由 host/port/password + 固定 db=1 用 f-string 拼接, 喂给 FastStream
        :return: FastStream Redis 连接 URL
        :rtype: str
        """
        auth = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/1"

    @field_validator("SECRET_KEY", "REFRESH_KEY_SALT", "LLM_API_KEY", "EMBEDDING_API_KEY")
    @classmethod
    def _check_non_empty(cls, value: str) -> str:
        """
        校验敏感配置不能为空字符串
        :param value: 字段值
        :type value: str
        :return: 校验通过的原值
        :rtype: str
        :raises ValueError: 值为空时抛出
        """
        if not value or not value.strip():
            raise ValueError("不能为空字符串")
        return value


@lru_cache
def get_settings() -> Settings:
    """
    获取全局唯一配置实例 (单例, 整个进程只构造一次)
    :return: Settings 实例
    :rtype: Settings
    """
    return Settings()


settings = get_settings()
