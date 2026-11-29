import base64
from abc import ABC, abstractmethod

from app.core.config import get_settings
from app.core.errors import PermanentConfigurationError


class VisionAdapter(ABC):
    @abstractmethod
    def describe_image(self, image: bytes, content_type: str) -> str: ...


class OpenAIVisionAdapter(VisionAdapter):
    def __init__(self, api_key: str, model: str) -> None:
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)
        self.model = model

    def describe_image(self, image: bytes, content_type: str) -> str:
        encoded_image = base64.b64encode(image).decode("ascii")
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Describe this research-paper figure in detail. "
                                "Preserve labels, relationships, trends, and "
                                "important visual evidence. Do not guess unreadable text."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{content_type};base64,{encoded_image}",
                                "detail": "high",
                            },
                        },
                    ],
                }
            ],
            max_completion_tokens=400,
        )
        description = response.choices[0].message.content
        if not description or not description.strip():
            raise RuntimeError("OpenAI returned an empty image description")
        return description.strip()


def get_vision_adapter() -> VisionAdapter:
    settings = get_settings()
    if not settings.openai_api_key:
        raise PermanentConfigurationError(
            "OPENAI_API_KEY is required to describe PDF images"
        )
    return OpenAIVisionAdapter(
        settings.openai_api_key,
        settings.openai_vision_model,
    )
