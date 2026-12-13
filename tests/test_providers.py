import os
import unittest
from unittest.mock import patch

import providers
from providers import (
    CUSTOM_LABEL_PREFIX,
    DEEPSEEK_LABEL,
    OPENAI_LABEL,
)


def env(**values):
    """清掉相关变量后套上一组新值，保证用例之间互不影响。"""
    base = {
        "DEEPSEEK_API_KEY": "",
        "OPENAI_API_KEY": "",
        "CUSTOM_BASE_URL": "",
        "CUSTOM_MODEL": "",
        "CUSTOM_API_KEY": "",
    }
    base.update(values)
    return patch.dict(os.environ, base, clear=False)


class AvailableProvidersTests(unittest.TestCase):
    def test_falls_back_to_deepseek_when_nothing_configured(self):
        with env():
            self.assertEqual(providers.available_providers(), [DEEPSEEK_LABEL])

    def test_lists_only_configured_providers(self):
        with env(DEEPSEEK_API_KEY="sk-x"):
            self.assertEqual(providers.available_providers(), [DEEPSEEK_LABEL])

        with env(OPENAI_API_KEY="sk-y", CUSTOM_BASE_URL="https://api.example.com/v1", CUSTOM_MODEL="m1"):
            labels = providers.available_providers()
            self.assertIn(OPENAI_LABEL, labels)
            self.assertTrue(any(label.startswith(CUSTOM_LABEL_PREFIX) for label in labels))
            self.assertNotIn(DEEPSEEK_LABEL, labels)

    def test_has_configured_provider(self):
        with env():
            self.assertFalse(providers.has_configured_provider())
        with env(CUSTOM_BASE_URL="http://localhost:11434/v1", CUSTOM_MODEL="qwen"):
            self.assertTrue(providers.has_configured_provider())


class ResolveTests(unittest.TestCase):
    def test_deepseek_requires_key(self):
        with env():
            with self.assertRaises(ValueError) as raised:
                providers.resolve(DEEPSEEK_LABEL)
            self.assertIn("DEEPSEEK_API_KEY", str(raised.exception))

    def test_deepseek_config(self):
        with env(DEEPSEEK_API_KEY="sk-deepseek"):
            config = providers.resolve(DEEPSEEK_LABEL)

        self.assertEqual(config.kind, "deepseek")
        self.assertEqual(config.model, providers.DEEPSEEK_MODEL)
        self.assertEqual(config.base_url, "")
        self.assertEqual(config.api_key, "sk-deepseek")

    def test_custom_config(self):
        with env(
            CUSTOM_BASE_URL="https://api.example.com/v1",
            CUSTOM_MODEL="my-model",
            CUSTOM_API_KEY="sk-custom",
        ):
            label = providers.custom_label()
            config = providers.resolve(label)

        self.assertEqual(config.kind, "custom")
        self.assertEqual(config.model, "my-model")
        self.assertEqual(config.base_url, "https://api.example.com/v1")
        self.assertEqual(config.api_key, "sk-custom")
        self.assertIn("my-model", label)

    def test_custom_without_model_is_rejected(self):
        with env(CUSTOM_BASE_URL="https://api.example.com/v1"):
            with self.assertRaises(ValueError) as raised:
                providers.resolve(CUSTOM_LABEL_PREFIX)
            self.assertIn("模型名称", str(raised.exception))

    def test_unknown_provider_is_rejected(self):
        with self.assertRaises(ValueError):
            providers.resolve("不存在的模型")


class ValidationTests(unittest.TestCase):
    def test_base_url_error(self):
        self.assertEqual(providers.base_url_error(""), "")
        self.assertEqual(providers.base_url_error("https://api.example.com/v1"), "")
        self.assertEqual(providers.base_url_error("http://localhost:11434/v1"), "")
        self.assertIn("http", providers.base_url_error("api.example.com/v1"))
        self.assertIn("http", providers.base_url_error("ftp://api.example.com"))
        self.assertIn("主机名", providers.base_url_error("https://"))

    def test_custom_config_error(self):
        self.assertEqual(providers.custom_config_error("", ""), "")
        self.assertEqual(
            providers.custom_config_error("https://api.example.com/v1", "m"), ""
        )
        self.assertIn("模型名称", providers.custom_config_error("https://x/v1", ""))


class BuildChatModelTests(unittest.TestCase):
    def test_custom_endpoint_builds_openai_client_with_base_url(self):
        with env(
            CUSTOM_BASE_URL="https://api.example.com/v1",
            CUSTOM_MODEL="my-model",
            CUSTOM_API_KEY="sk-custom",
        ):
            config = providers.resolve(providers.custom_label())
            model = providers.build_chat_model(config)

        self.assertEqual(model.openai_api_base, "https://api.example.com/v1")
        self.assertEqual(model.model_name, "my-model")

    def test_custom_endpoint_without_key_uses_placeholder(self):
        with env(
            CUSTOM_BASE_URL="http://localhost:11434/v1",
            CUSTOM_MODEL="qwen2.5",
        ):
            config = providers.resolve(providers.custom_label())
            model = providers.build_chat_model(config)

        self.assertTrue(model.openai_api_key.get_secret_value())


if __name__ == "__main__":
    unittest.main()
