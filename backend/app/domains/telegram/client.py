import logging

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://api.telegram.org/bot{token}"


class TelegramClient:
    def __init__(self, token: str):
        self._token = token
        self._base = BASE_URL.format(token=token)
        self._http = httpx.AsyncClient(timeout=10.0)

    async def _post(self, method: str, data: dict) -> dict | bool:
        url = f"{self._base}/{method}"
        response = await self._http.post(url, json=data)
        body = response.json()
        if not body.get("ok"):
            logger.error("Telegram API error method=%s response=%s", method, body)
            return None
        return body.get("result")

    async def send_message(
        self, chat_id: str, text: str, reply_markup: dict | None = None
    ) -> dict | None:
        data = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            data["reply_markup"] = reply_markup
        return await self._post("sendMessage", data)

    async def answer_callback_query(
        self, callback_query_id: str, text: str | None = None
    ) -> bool | None:
        data = {"callback_query_id": callback_query_id}
        if text:
            data["text"] = text
        return await self._post("answerCallbackQuery", data)

    async def edit_message_text(
        self,
        chat_id: str,
        message_id: int,
        text: str,
        reply_markup: dict | None = None,
    ) -> dict | None:
        data = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if reply_markup:
            data["reply_markup"] = reply_markup
        return await self._post("editMessageText", data)

    async def set_webhook(self, url: str, secret_token: str) -> bool | None:
        return await self._post("setWebhook", {"url": url, "secret_token": secret_token})

    async def delete_message(self, chat_id: str, message_id: int) -> bool | None:
        return await self._post("deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    async def get_file(self, file_id: str) -> dict | None:
        return await self._post("getFile", {"file_id": file_id})

    async def download_file(self, file_path: str) -> bytes:
        url = f"https://api.telegram.org/file/bot{self._token}/{file_path}"
        resp = await self._http.get(url)
        resp.raise_for_status()
        return resp.content
