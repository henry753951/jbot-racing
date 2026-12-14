import asyncio
import io
import time
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

from jbot_racing_wire import Frame


class SimulatedCamera:
    """A `Camera` that draws a moving pattern with its frame number and the wall-clock time on
    it, so a viewer can see that frames are live and how late they arrive."""

    def __init__(self, width: int, height: int, fps: int) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self._seq = 0
        self._started = time.monotonic()
        self._font = ImageFont.load_default(size=max(12, height // 12))

    async def read(self) -> Frame:
        due = self._started + self._seq / self.fps
        await asyncio.sleep(max(0.0, due - time.monotonic()))
        self._seq += 1
        jpeg = await asyncio.to_thread(self._render, self._seq)
        return Frame(self._seq, time.time(), jpeg)

    async def close(self) -> None:
        pass

    def _render(self, seq: int) -> bytes:
        w, h = self.width, self.height
        image = Image.new("RGB", (w, h), (40, 44, 52))
        draw = ImageDraw.Draw(image)
        stripe = w // 8
        offset = seq * 4 % (2 * stripe)
        for x in range(-2 * stripe + offset, w, 2 * stripe):
            draw.rectangle((x, h // 2, x + stripe, h), fill=(70, 76, 90))
        x = seq * 6 % w
        draw.ellipse(
            (x - h // 10, h // 3 - h // 10, x + h // 10, h // 3 + h // 10), fill=(230, 160, 40)
        )
        clock = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        draw.text((h // 20, h // 20), f"#{seq}  {clock}", font=self._font, fill=(255, 255, 255))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=80)
        return out.getvalue()
