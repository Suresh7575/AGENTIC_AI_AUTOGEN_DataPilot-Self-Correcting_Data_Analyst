"""Creates the OpenAI connection shared by the Planner, Coder and Reviewer."""

import re

from autogen_core.models import ChatCompletionClient, ModelInfo
from autogen_ext.models.openai import OpenAIChatCompletionClient

from config.settings import Settings

# Set explicitly, so an OPENAI_BASE_URL left on the computer cannot redirect the app to another server.
OPENAI_URL = "https://api.openai.com/v1"


def create_model_client(settings: Settings) -> ChatCompletionClient:
    options: dict = {"model": settings.model, "api_key": settings.api_key, "timeout": settings.llm_timeout,
                     "max_retries": 2, "base_url": OPENAI_URL}
    if not re.match(r"o\d|gpt-[5-9]", settings.model):  # reasoning models reject this option
        options["temperature"] = 0
    try:
        return OpenAIChatCompletionClient(**options)
    except ValueError:
        pass  # a model newer than the installed AutoGen: describe it ourselves
    info = ModelInfo(vision=False, function_calling=True, json_output=True, family="unknown", structured_output=False)
    return OpenAIChatCompletionClient(**options, model_info=info)
