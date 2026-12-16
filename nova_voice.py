import asyncio
import edge_tts
import pygame
import os
import uuid
import tempfile

from PySide6.QtCore import QThread, Signal


class NovaVoice(QThread):

    finished_audio = Signal(str)
    error = Signal(str)

    def __init__(self, text):
        super().__init__()

        self.text = text

    def run(self):

        try:

            filename = os.path.join(
                tempfile.gettempdir(),
                f"nova_{uuid.uuid4().hex}.mp3"
            )

            asyncio.run(self.generate(filename))

            self.finished_audio.emit(filename)

        except Exception as e:

            self.error.emit(str(e))

    async def generate(self, filename):

        communicate = edge_tts.Communicate(
            self.text,
            "lt-LT-OnaNeural",
            rate="-8%",
            pitch="-2Hz",
            volume="+0%"
        )

        await communicate.save(filename)


class NovaAudioPlayer:

    def __init__(self):

        pygame.mixer.init()

    def play(self, filename):

        pygame.mixer.music.load(filename)

        pygame.mixer.music.play()

    def stop(self):

        pygame.mixer.music.stop()

    def close(self):

        pygame.mixer.music.stop()

        pygame.mixer.quit()
