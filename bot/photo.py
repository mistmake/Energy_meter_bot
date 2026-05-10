import base64
import logging
from pathlib import Path

from aiogram import Bot
from openai import AsyncOpenAI

from bot.config import settings

logger = logging.getLogger(__name__)

_PROMPT = (
    "На фото счётчик. Извлеки показание — только число без единиц. "
    "Если не можешь определить — ответь null."
)

_client = AsyncOpenAI(api_key=settings.openai_api_key)


async def save_photo(bot: Bot, file_id: str) -> Path:
    path = settings.img_dir / f"{file_id}.jpg"
    await bot.download(file_id, destination=path)
    return path


async def extract_data_from_photo(path: Path) -> float | None:
    image_b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    for attempt in range(1, 3):
        result = await _ask_gpt(image_b64)
        if result is not None:
            logger.debug(f"GPT extracted value: {result}")
            return result
        if attempt == 1:
            logger.warning(f"GPT returned null/invalid for {path.name}, retry #{attempt}")
        else:
            logger.error(f"GPT returned null for {path.name} after retry, giving up")
    return None


async def _ask_gpt(image_b64: str) -> float | None:
    try:
        response = await _client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                    ],
                }
            ],
            max_tokens=20,
        )
    except Exception as e:
        logger.error(f"OpenAI API call failed: {e}")
        return None

    text = response.choices[0].message.content
    logger.debug(f"GPT raw response: {text!r}")
    if not text:
        return None
    text = text.strip().replace(",", ".").lower()
    if text == "null":
        return None
    try:
        return float(text)
    except ValueError:
        return None


if __name__ == "__main__":
    import asyncio
    import sys

    if len(sys.argv) != 2:
        print("Usage: python -m bot.photo <path_to_image>")
        sys.exit(1)
    result = asyncio.run(extract_data_from_photo(Path(sys.argv[1])))
    print(f"Result: {result}")
