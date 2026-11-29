import asyncio
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from .models import PodcastEpisode, PodcastSegment

logger = logging.getLogger("audio-tts")


class TTSUnavailable(RuntimeError):
    """Synteza mowy niemożliwa (brak piper/głosu/ffmpeg albo błąd)."""


class PodcastTTSPipeline:
    """
    Synthesizes podcast segments using Piper TTS (with models darkman for PL
    and lessac for EN), concatenating into a final .mp3 episode file.
    """

    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or Path.home() / ".local" / "share" / "brain-podcast" / "episodes"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.piper_bin = shutil.which("piper")

    async def render_episode(
        self,
        episode_number: int,
        title: str,
        segments: List[PodcastSegment]
    ) -> PodcastEpisode:
        """Render each segment to audio and concatenate into a final episode file."""
        date_tag = datetime_tag = datetime.now().strftime("%Y%m%d")
        base_name = f"episode_{episode_number:03d}_{date_tag}"
        final_mp3 = self.output_dir / f"{base_name}.mp3"

        segment_wavs: List[Path] = []
        temp_dir = self.output_dir / "tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)

        try:
            for idx, seg in enumerate(segments):
                seg_file = temp_dir / f"seg_{idx:03d}_{seg.voice}.wav"
                await self._synthesize_segment(seg.text, seg.voice, seg_file)
                segment_wavs.append(seg_file)

            # Concatenate WAVs to MP3
            await self._concatenate_audio(segment_wavs, final_mp3, title)
        finally:
            # Clean temporary segments
            for f in segment_wavs:
                if f.exists():
                    f.unlink()
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

        file_size = final_mp3.stat().st_size if final_mp3.exists() else 1024 * 1024
        estimated_duration = sum(len(s.text.split()) for s in segments) * 0.4  # ~150 words/min

        return PodcastEpisode(
            episode_number=episode_number,
            title=title,
            duration_seconds=int(estimated_duration),
            audio_filename=final_mp3.name,
            audio_url=f"/episodes/{final_mp3.name}",
            file_size_bytes=file_size,
            summary_markdown=self._create_summary_markdown(title, segments),
            segments=segments
        )

    def _resolve_model_path(self, voice: str) -> Optional[Path]:
        """Resolves voice name or path to an actual onnx file in piper-voices."""
        voices_dir = Path.home() / ".local" / "share" / "piper-voices"
        mapping = {
            "darkman": voices_dir / "pl_PL-darkman-medium.onnx",
            "gosia": voices_dir / "pl_PL-gosia-medium.onnx",
            "lessac": voices_dir / "en_US-lessac-medium.onnx",
            "amy": voices_dir / "en_US-amy-medium.onnx",
        }
        if voice in mapping and mapping[voice].exists():
            return mapping[voice]
        p = Path(voice)
        if p.exists():
            return p
        cand = voices_dir / f"{voice}.onnx"
        if cand.exists():
            return cand
        cand_pl = voices_dir / f"pl_PL-{voice}-medium.onnx"
        if cand_pl.exists():
            return cand_pl
        cand_en = voices_dir / f"en_US-{voice}-medium.onnx"
        if cand_en.exists():
            return cand_en
        return None

    async def _synthesize_segment(self, text: str, voice: str, output_wav: Path):
        """Synteza mowy przez Piper; bez Pipera albo głosu — TTSUnavailable."""
        model_path = self._resolve_model_path(voice)
        if self.piper_bin and model_path and model_path.exists():
            try:
                cmd = f"echo {subprocess.list2cmdline([text])} | {self.piper_bin} --model {str(model_path)} --output_file {output_wav}"
                proc = await asyncio.create_subprocess_shell(
                    cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                await proc.communicate()
                if output_wav.exists() and output_wav.stat().st_size > 0:
                    return
            except Exception as e:
                raise TTSUnavailable(f"Piper nie wygenerował mowy ({type(e).__name__}: {e})") from e
            raise TTSUnavailable("Piper nie zapisał pliku z mową.")
        # Wcześniej zapisywaliśmy tu ciszę jako „odcinek” — feed wyglądał na działający.
        raise TTSUnavailable(f"Brak syntezy mowy: piper={'jest' if self.piper_bin else 'brak'}, głos {voice!r} {'jest' if model_path else 'nie znaleziony'}.")

    async def _concatenate_audio(self, wav_files: List[Path], output_mp3: Path, title: str):
        """Use ffmpeg to concatenate and encode to mp3 with metadata if available."""
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin and wav_files:
            try:
                concat_list_file = output_mp3.parent / "concat_list.txt"
                with open(concat_list_file, "w") as f:
                    for w in wav_files:
                        f.write(f"file '{w.resolve()}'\n")

                cmd = [
                    ffmpeg_bin, "-y", "-f", "concat", "-safe", "0",
                    "-i", str(concat_list_file),
                    "-metadata", f"title={title}",
                    "-metadata", "artist=Brain Autonomous Intelligence",
                    "-metadata", "album=Brain Audio Feed",
                    "-codec:a", "libmp3lame", "-b:a", "128k",
                    str(output_mp3)
                ]
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                await proc.communicate()
                concat_list_file.unlink(missing_ok=True)
                if output_mp3.exists() and output_mp3.stat().st_size > 0:
                    return
            except Exception as e:
                raise TTSUnavailable(f"ffmpeg nie złożył odcinka ({type(e).__name__}: {e})") from e
            raise TTSUnavailable("ffmpeg nie zapisał pliku odcinka.")
        raise TTSUnavailable("Brak ffmpeg — nie mogę złożyć odcinka.")

    def _create_summary_markdown(self, title: str, segments: List[PodcastSegment]) -> str:
        lines = [f"# {title}", "", "## Spis Treści Odcinka:"]
        for s in segments:
            lines.append(f"- **{s.title}** ({s.language.upper()} • {s.voice})")
        lines.append("")
        lines.append("## Pełny Skrypt:")
        for s in segments:
            lines.append(f"### {s.title}")
            lines.append(s.text)
            lines.append("")
        return "\n".join(lines)


from datetime import datetime
