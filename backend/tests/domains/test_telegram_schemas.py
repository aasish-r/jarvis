def test_message_parses_photo_and_reply():
    from app.domains.telegram.schemas import TelegramUpdate

    update = TelegramUpdate.model_validate(
        {
            "update_id": 1,
            "message": {
                "message_id": 42,
                "date": 0,
                "chat": {"id": 123, "type": "private"},
                "photo": [
                    {
                        "file_id": "small",
                        "file_unique_id": "u1",
                        "width": 90,
                        "height": 90,
                        "file_size": 1000,
                    },
                    {
                        "file_id": "large",
                        "file_unique_id": "u2",
                        "width": 1280,
                        "height": 720,
                        "file_size": 50000,
                    },
                ],
                "caption": "receipt",
                "reply_to_message": {
                    "message_id": 99,
                    "date": 0,
                    "chat": {"id": 123, "type": "private"},
                },
            },
        }
    )
    msg = update.message
    assert msg.photo and msg.photo[-1].file_id == "large"
    assert msg.caption == "receipt"
    assert msg.reply_to_message and msg.reply_to_message.message_id == 99
