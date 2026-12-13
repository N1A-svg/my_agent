"""模型提供方：内置 DeepSeek / OpenAI，以及可自由配置的 OpenAI 兼容接口。

自定义接口让应用能接任意 OpenAI 兼容后端（vLLM、Ollama、LM Studio、
OpenRouter、公司内网网关等），只要填 base_url、模型名和可选的 Key。
配置存在 .env 里（CUSTOM_BASE_URL / CUSTOM_MODEL / CUSTOM_API_KEY），
每次调用都重新读取，所以改完设置立刻生效，不用重启。
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

DEEPSEEK_LABEL = "DeepSeek"
OPENAI_LABEL = "ChatGPT (OpenAI)"
CUSTOM_LABEL_PREFIX = "自定义接口"

DEEPSEEK_MODEL = "deepseek-chat"
OPENAI_MODEL = "gpt-4o-mini"

# 本地服务（Ollama / LM Studio 之类）通常不校验 Key，但客户端要求非空
CUSTOM_PLACEHOLDER_KEY = "not-needed"

ENV_DEEPSEEK_KEY = "DEEPSEEK_API_KEY"
ENV_OPENAI_KEY = "OPENAI_API_KEY"
ENV_CUSTOM_BASE_URL = "CUSTOM_BASE_URL"
ENV_CUSTOM_MODEL = "CUSTOM_MODEL"
ENV_CUSTOM_API_KEY = "CUSTOM_API_KEY"
ENV_TEMPERATURE = "DEEPSEEK_ASSISTANT_TEMPERATURE"
ENV_MAX_TOKENS = "DEEPSEEK_ASSISTANT_MAX_TOKENS"

MAX_TOKEN_LIMIT = 32768


@dataclass(frozen=True)
class ProviderConfig:
    """一次调用要用的具体配置。base_url 为空表示用官方地址。"""

    kind: str
    label: str
    model: str
    base_url: str = ""
    api_key: str = "..."


def env_file_path() -> Path:
    """找到（或准备创建）.env 的位置：打包版从 exe 向上找，开发时用项目根。

    统一在这里解析，避免各处用 __file__ 拼出 ui/.env 这种错误路径。
    """
    if getattr(sys, "frozen", False):
        application_dir = Path(sys.executable).resolve().parent
        for directory in (application_dir, *application_dir.parents):
            candidate = directory / ".env"
            if candidate.is_file():
                return candidate
        return application_dir / ".env"
    return Path(__file__).resolve().parent / ".env"


def base_url_error(url: str) -> str:
    """校验接口地址；合法返回空串。"""
    target = (url or "").strip()
    if not target:
        return ""
    if not re.match(r"^https?://", target, re.IGNORECASE):
        return "接口地址必须以 http:// 或 https:// 开头"
    if not urlsplit(target).netloc:
        return "接口地址缺少主机名"
    return ""


def custom_config_error(base_url: str, model: str) -> str:
    """自定义接口的必填项校验；通过返回空串。"""
    if not (base_url or "").strip():
        return ""
    error = base_url_error(base_url)
    if error:
        return error
    if not (model or "").strip():
        return "填了接口地址就必须同时填模型名称"
    return ""


def custom_label() -> str:
    model = os.getenv(ENV_CUSTOM_MODEL, "").strip()
    return f"{CUSTOM_LABEL_PREFIX}（{model}）" if model else CUSTOM_LABEL_PREFIX


def custom_config() -> ProviderConfig:
    return ProviderConfig(
        kind="custom",
        label=custom_label(),
        model=os.getenv(ENV_CUSTOM_MODEL, "").strip(),
        base_url=os.getenv(ENV_CUSTOM_BASE_URL, "").strip(),
        api_key=os.getenv(ENV_CUSTOM_API_KEY, "").strip(),
    )


def available_providers() -> list[str]:
    """顶栏下拉框里的可选项：只列出已经配置好的，一个都没有时退回 DeepSeek。"""
    labels: list[str] = []
    if os.getenv(ENV_DEEPSEEK_KEY, "").strip():
        labels.append(DEEPSEEK_LABEL)
    if os.getenv(ENV_OPENAI_KEY, "").strip():
        labels.append(OPENAI_LABEL)
    if os.getenv(ENV_CUSTOM_BASE_URL, "").strip():
        labels.append(custom_label())
    return labels or [DEEPSEEK_LABEL]


def has_configured_provider() -> bool:
    return bool(
        os.getenv(ENV_DEEPSEEK_KEY, "").strip()
        or os.getenv(ENV_OPENAI_KEY, "").strip()
        or os.getenv(ENV_CUSTOM_BASE_URL, "").strip()
    )


def resolve(provider: str) -> ProviderConfig:
    """把下拉框里的显示名解析成配置；缺 Key 或配置不完整时抛 ValueError。"""
    label = (provider or "").strip()

    if label == DEEPSEEK_LABEL:
        api_key = os.getenv(ENV_DEEPSEEK_KEY, "").strip()
        if not api_key:
            raise ValueError(
                "还没有配置 DEEPSEEK_API_KEY：请在「⚙️ 设置」里填写，或写进 .env 文件。"
            )
        return ProviderConfig("deepseek", DEEPSEEK_LABEL, DEEPSEEK_MODEL, "", api_key)

    if label == OPENAI_LABEL:
        api_key = os.getenv(ENV_OPENAI_KEY, "").strip()
        if not api_key:
            raise ValueError(
                "还没有配置 OPENAI_API_KEY：请在「⚙️ 设置」里填写，或写进 .env 文件。"
            )
        return ProviderConfig("openai", OPENAI_LABEL, OPENAI_MODEL, "", api_key)

    if label.startswith(CUSTOM_LABEL_PREFIX):
        config = custom_config()
        error = custom_config_error(config.base_url, config.model)
        if error:
            raise ValueError(f"自定义接口配置有问题：{error}")
        return config

    raise ValueError(f"不支持的模型提供方：{label or '（空）'}")


def parse_generation_options(temperature: str = "", max_tokens: str = "") -> dict:
    """校验并组装生成参数；留空的项不传，交给模型默认值。"""
    options: dict = {}

    raw_temperature = (temperature or "").strip()
    if raw_temperature:
        try:
            value = float(raw_temperature)
        except ValueError as error:
            raise ValueError("温度必须是数字，例如 0.7。") from error
        if not 0 <= value <= 2:
            raise ValueError("温度必须在 0 到 2 之间。")
        options["temperature"] = value

    raw_tokens = (max_tokens or "").strip()
    if raw_tokens:
        try:
            value = int(raw_tokens)
        except ValueError as error:
            raise ValueError("最大输出 token 必须是整数。") from error
        if not 1 <= value <= MAX_TOKEN_LIMIT:
            raise ValueError(f"最大输出 token 必须在 1 到 {MAX_TOKEN_LIMIT} 之间。")
        options["max_tokens"] = value

    return options


def generation_options() -> dict:
    """从 .env 读取生成参数；每次调用重新读，改完设置立刻生效。"""
    return parse_generation_options(
        os.getenv(ENV_TEMPERATURE, ""), os.getenv(ENV_MAX_TOKENS, "")
    )


def build_chat_model(config: ProviderConfig, options: dict | None = None):
    """按配置造出 LangChain 的聊天模型；options 是温度、最大 token 等生成参数。"""
    extra = generation_options() if options is None else dict(options)

    if config.kind == "deepseek":
        from langchain_deepseek import ChatDeepSeek

        return ChatDeepSeek(model=config.model, api_key=config.api_key, **extra)

    try:
        from langchain_openai import ChatOpenAI
    except ImportError as error:
        raise ValueError(
            "OpenAI 兼容接口组件未安装，请运行 pip install langchain-openai。"
        ) from error

    return ChatOpenAI(
        model=config.model,
        api_key=config.api_key or CUSTOM_PLACEHOLDER_KEY,
        base_url=config.base_url or None,
        **extra,
    )
