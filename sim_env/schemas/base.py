from __future__ import annotations

import base64
from enum import StrEnum

from pydantic import BaseModel, Field


class PayloadEncoding(StrEnum):
    Utf8 = "utf-8"
    Base64 = "base64"
    Hex = "hex"


class Payload(BaseModel):
    data: str = Field(description="载荷内容")
    encoding: PayloadEncoding = Field(
        PayloadEncoding.Utf8,
        description="载荷编码方式",
    )

    def to_bytes(self) -> bytes:
        if self.encoding == PayloadEncoding.Utf8:
            return self.data.encode("utf-8")
        if self.encoding == PayloadEncoding.Base64:
            return base64.b64decode(self.data)
        if self.encoding == PayloadEncoding.Hex:
            return bytes.fromhex(self.data)
        raise NotImplementedError(f"unsupported payload encoding: {self.encoding}")

    @classmethod
    def from_bytes(
        cls,
        payload: bytes,
        encoding: PayloadEncoding = PayloadEncoding.Base64,
    ) -> "Payload":
        if encoding == PayloadEncoding.Utf8:
            return cls(data=payload.decode("utf-8"), encoding=encoding)
        if encoding == PayloadEncoding.Base64:
            return cls(data=base64.b64encode(payload).decode("ascii"), encoding=encoding)
        if encoding == PayloadEncoding.Hex:
            return cls(data=payload.hex(), encoding=encoding)
        raise NotImplementedError(f"unsupported payload encoding: {encoding}")
