import os
import unittest
from unittest.mock import patch

from providers import (
    ENV_MAX_TOKENS,
    ENV_TEMPERATURE,
    ProviderConfig,
    build_chat_model,
    generation_options,
    parse_generation_options,
)


class ParseGenerationOptionsTests(unittest.TestCase):
    def test_blank_means_model_default(self):
        self.assertEqual(parse_generation_options(), {})
        self.assertEqual(parse_generation_options("", "   "), {})

    def test_temperature_and_tokens(self):
        options = parse_generation_options("0.3", "2048")

        self.assertEqual(options, {"temperature": 0.3, "max_tokens": 2048})

    def test_invalid_temperature_is_rejected(self):
        for value in ("abc", "-0.1", "2.1"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_generation_options(value, "")

    def test_invalid_tokens_are_rejected(self):
        for value in ("abc", "0", "999999", "3.5"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_generation_options("", value)


class GenerationOptionsEnvTests(unittest.TestCase):
    def test_reads_environment_each_call(self):
        with patch.dict(os.environ, {ENV_TEMPERATURE: "0.5", ENV_MAX_TOKENS: "512"}):
            self.assertEqual(
                generation_options(), {"temperature": 0.5, "max_tokens": 512}
            )

            os.environ[ENV_TEMPERATURE] = "0.9"
            self.assertEqual(generation_options()["temperature"], 0.9)

    def test_defaults_when_unset(self):
        with patch.dict(os.environ, {ENV_TEMPERATURE: "", ENV_MAX_TOKENS: ""}):
            self.assertEqual(generation_options(), {})


class BuildChatModelTests(unittest.TestCase):
    def test_accepts_generation_options(self):
        config = ProviderConfig("deepseek", "DeepSeek", "deepseek-chat", "", "sk-test")

        model = build_chat_model(config, {"temperature": 0.3, "max_tokens": 256})

        self.assertEqual(model.temperature, 0.3)
        self.assertEqual(model.max_tokens, 256)


if __name__ == "__main__":
    unittest.main()
