"""AirClient giả cho probe cũ (Review 24): từ Review 23, UeRrcConnController bắt buộc air_client có sock.
send() chuyển bản tin cho sink (thay cho send_callback cũ), ghi lại vào .sent.
"""


class FakeAir:
    def __init__(self, sink=None, entity_id="fake"):
        self.entity_id = entity_id
        self.sock = object()
        self.sent = []
        self.on_message_callback = None
        self._sink = sink

    def send(self, msg):
        self.sent.append(msg)
        if self._sink is not None:
            self._sink(msg)

    def close(self):
        pass
