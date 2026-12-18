"""UVR5 人声分离模块

集成 Ultimate Vocal Remover 的音频源分离功能
支持多种模型：Demucs、MDX、VR等
"""

from __future__ import annotations

import gc
import os
import tempfile
import traceback
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable

import numpy as np
from qc.runtime import runtime_paths

# 延迟导入重型依赖
_demucs = None
_librosa = None
_sf = None
_torch = None
_torchaudio = None


def _lazy_torch():
    """Load PyTorch only when a separation operation actually needs it."""
    global _torch, _torchaudio
    if _torch is None or _torchaudio is None:
        import torch as torch_module
        import torchaudio as torchaudio_module

        _torch = torch_module
        _torchaudio = torchaudio_module
    return _torch, _torchaudio


def _lazy_import():
    """延迟导入重型依赖"""
    global _demucs, _librosa, _sf
    if _demucs is None:
        import demucs
        import librosa
        import soundfile as sf
        _demucs = demucs
        _librosa = librosa
        _sf = sf


class SeparationMode(Enum):
    """分离模式"""
    VOCALS = "vocals"           # 仅人声
    NO_VOCALS = "no_vocals"     # 伴奏（无人声）
    DRUMS = "drums"             # 鼓
    BASS = "bass"               # 贝斯
    OTHER = "other"             # 其他
    FULL_SPLIT = "full_split"   # 完整分离（所有音轨）
    KARAOKE = "karaoke"         # 卡拉OK模式（去除人声，保留其他）


@dataclass
class SeparationResult:
    """分离结果"""
    vocals: str | None = None
    no_vocals: str | None = None
    drums: str | None = None
    bass: str | None = None
    other: str | None = None
    error: str | None = None


class VocalSeparator:
    """UVR5 人声分离器"""

    def __init__(self, device: str | None = None):
        torch, _ = _lazy_torch()
        if device is None:
            self.device = 'cuda' if torch.cuda.is_available() else 'cpu'
        else:
            self.device = device

        self.model = None
        self.model_name = None

        # 模型路径
        self.model_dir = runtime_paths().models / "demucs"
        self.model_dir.mkdir(parents=True, exist_ok=True)

    def load_model(self, model_name: str = "htdemucs"):
        torch, _ = _lazy_torch()
        """加载分离模型"""
        if self.model is not None and self.model_name == model_name:
            return

        _lazy_import()

        from demucs.pretrained import get_model
        from demucs.apply import apply_model

        print(f"Loading model: {model_name} on {self.device}")

        # 清理旧模型
        if self.model is not None:
            del self.model
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        # 加载新模型
        self.model = get_model(model_name)
        self.model.to(self.device)
        self.model.eval()
        self.model_name = model_name

        print(f"Model loaded: {model_name}")

    def separate(
        self,
        audio_path: str,
        output_dir: str,
        mode: SeparationMode = SeparationMode.FULL_SPLIT,
        model_name: str = "htdemucs",
        progress_callback: Callable[[float, str], None] | None = None,
    ) -> SeparationResult:
        """
        分离音频

        Args:
            audio_path: 输入音频/视频路径
            output_dir: 输出目录
            mode: 分离模式
            progress_callback: 进度回调函数 (progress, message)

        Returns:
            SeparationResult
        """
        torch, torchaudio = _lazy_torch()
        _lazy_import()

        import librosa
        import soundfile as sf
        from demucs.apply import apply_model

        result = SeparationResult()
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        try:
            # 加载模型
            if progress_callback:
                progress_callback(0.1, "正在加载模型...")

            self.load_model(model_name)

            # 加载音频
            if progress_callback:
                progress_callback(0.2, "正在加载音频...")

            wav, sr = torchaudio.load(audio_path)

            # 重采样到44100Hz
            if sr != 44100:
                if progress_callback:
                    progress_callback(0.25, "正在重采样...")
                wav = torchaudio.transforms.Resample(sr, 44100)(wav)

            # 确保是双声道
            if wav.shape[0] == 1:
                wav = wav.repeat(2, 1)

            # 添加batch维度
            wav = wav.unsqueeze(0).to(self.device)

            # 执行分离
            if progress_callback:
                progress_callback(0.3, "正在分离音频...")

            with torch.no_grad():
                sources = apply_model(
                    self.model,
                    wav,
                    shifts=1,
                    overlap=0.25,
                    progress=True,
                    device=self.device,
                )

            # sources shape: (1, num_sources, channels, samples)
            sources = sources[0]  # 移除batch维度

            # 获取源名称
            source_names = self.model.sources
            print(f"Separated sources: {source_names}")

            # 保存结果
            if progress_callback:
                progress_callback(0.8, "正在保存结果...")

            # 服务层可能以字符串形式传入 mode，归一化为枚举
            if not isinstance(mode, SeparationMode):
                mode = SeparationMode(mode)

            stem_files = {}
            for i, name in enumerate(source_names):
                source_audio = sources[i].cpu()
                save_path = output_path / f"{name}.wav"
                torchaudio.save(str(save_path), source_audio, 44100)
                stem_files[name] = str(save_path)

                if progress_callback:
                    progress_callback(0.8 + 0.05 * i, f"已保存: {name}")

            # 生成伴奏（所有人声以外的源合并）
            no_vocals_path: Path | None = None
            if 'vocals' in source_names:
                no_vocals_idx = [i for i, n in enumerate(source_names) if n != 'vocals']
                no_vocals = sources[no_vocals_idx].sum(dim=0).cpu()
                no_vocals_path = output_path / "no_vocals.wav"
                torchaudio.save(str(no_vocals_path), no_vocals, 44100)

            # 按 mode 保留对应产物，删除未请求的声部文件。
            # 计算始终全量（demucs 单次输出全部声部），但输出/返回只给用户
            # 请求的那一个：此前 mode 参数从未被使用，任何模式都返回全部文件。
            if mode == SeparationMode.FULL_SPLIT:
                keep = {"vocals", "no_vocals", "drums", "bass", "other"}
            elif mode in (SeparationMode.NO_VOCALS, SeparationMode.KARAOKE):
                keep = {"no_vocals"}
            elif mode == SeparationMode.VOCALS:
                keep = {"vocals"}
            else:
                keep = {mode.value}
            for name, path in stem_files.items():
                if name not in keep:
                    Path(path).unlink(missing_ok=True)
            if no_vocals_path is not None and "no_vocals" not in keep:
                no_vocals_path.unlink(missing_ok=True)
                no_vocals_path = None

            result.vocals = stem_files.get('vocals') if 'vocals' in keep else None
            result.no_vocals = str(no_vocals_path) if no_vocals_path is not None else None
            result.drums = stem_files.get('drums') if 'drums' in keep else None
            result.bass = stem_files.get('bass') if 'bass' in keep else None
            result.other = stem_files.get('other') if 'other' in keep else None

            if progress_callback:
                progress_callback(1.0, "分离完成！")

        except Exception as e:
            result.error = str(e)
            traceback.print_exc()

        finally:
            # 清理GPU内存
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        return result

    def separate_with_mdx(
        self,
        audio_path: str,
        output_dir: str,
        model_name: str = "mdx_extra",
        progress_callback: Callable[[float, str], None] | None = None,
    ) -> SeparationResult:
        """
        使用MDX模型分离音频

        Args:
            audio_path: 输入音频路径
            output_dir: 输出目录
            model_name: MDX模型名称
            progress_callback: 进度回调

        Returns:
            SeparationResult
        """
        torch, torchaudio = _lazy_torch()
        _lazy_import()

        import librosa
        import soundfile as sf

        result = SeparationResult()
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        try:
            # 加载模型
            if progress_callback:
                progress_callback(0.1, "正在加载MDX模型...")

            from demucs.pretrained import get_model
            model = get_model(model_name)
            model.to(self.device)
            model.eval()

            # 加载音频
            if progress_callback:
                progress_callback(0.2, "正在加载音频...")

            wav, sr = torchaudio.load(audio_path)

            if sr != 44100:
                wav = torchaudio.transforms.Resample(sr, 44100)(wav)

            if wav.shape[0] == 1:
                wav = wav.repeat(2, 1)

            wav = wav.unsqueeze(0).to(self.device)

            # 分离
            if progress_callback:
                progress_callback(0.3, "正在分离...")

            from demucs.apply import apply_model

            with torch.no_grad():
                sources = apply_model(
                    model,
                    wav,
                    shifts=1,
                    overlap=0.25,
                    device=self.device,
                )

            sources = sources[0]
            source_names = model.sources

            # 保存
            if progress_callback:
                progress_callback(0.8, "正在保存...")

            for i, name in enumerate(source_names):
                source_audio = sources[i].cpu()
                save_path = output_path / f"{name}.wav"
                torchaudio.save(str(save_path), source_audio, 44100)

                if name == 'vocals':
                    result.vocals = str(save_path)
                elif name == 'drums':
                    result.drums = str(save_path)
                elif name == 'bass':
                    result.bass = str(save_path)
                elif name == 'other':
                    result.other = str(save_path)

            # 生成伴奏
            no_vocals_idx = [i for i, n in enumerate(source_names) if n != 'vocals']
            no_vocals = sources[no_vocals_idx].sum(dim=0).cpu()
            no_vocals_path = output_path / "no_vocals.wav"
            torchaudio.save(str(no_vocals_path), no_vocals, 44100)
            result.no_vocals = str(no_vocals_path)

            if progress_callback:
                progress_callback(1.0, "完成！")

            del model
            gc.collect()
            torch.cuda.empty_cache()

        except Exception as e:
            result.error = str(e)
            traceback.print_exc()

        return result

    def get_available_models(self) -> list[dict[str, Any]]:
        """获取可用的模型列表"""
        return [
            {
                "name": "htdemucs_ft",
                "description": "Hybrid Transformer Demucs (微调版)",
                "stems": 4,
                "quality": "最高",
                "speed": "慢",
                "recommended": True,
                "badge": "最佳质量",
            },
            {
                "name": "htdemucs",
                "description": "Hybrid Transformer Demucs",
                "stems": 4,
                "quality": "高",
                "speed": "中",
                "recommended": False,
                "badge": "推荐平衡",
            },
            {
                "name": "htdemucs_6s",
                "description": "Hybrid Transformer Demucs (6轨)",
                "stems": 6,
                "quality": "高",
                "speed": "慢",
                "recommended": False,
                "badge": "6轨分离",
            },
            {
                "name": "mdx_extra",
                "description": "MDX-Net Extra",
                "stems": 4,
                "quality": "高",
                "speed": "快",
                "recommended": False,
                "badge": "快速处理",
            },
        ]

    def get_gpu_info(self) -> dict[str, Any]:
        """获取GPU信息"""
        torch, _ = _lazy_torch()
        info = {
            "cuda_available": torch.cuda.is_available(),
            "device": self.device,
        }

        if torch.cuda.is_available():
            info["gpu_name"] = torch.cuda.get_device_name(0)
            info["gpu_memory_gb"] = round(
                torch.cuda.get_device_properties(0).total_memory / 1024**3, 1
            )
            info["gpu_memory_used_gb"] = round(
                torch.cuda.memory_allocated(0) / 1024**3, 1
            )

        return info


# 全局实例
_separator = None


def get_separator() -> VocalSeparator:
    """获取全局分离器实例"""
    global _separator
    if _separator is None:
        _separator = VocalSeparator()
    return _separator


def separate_audio(
    audio_path: str,
    output_dir: str,
    mode: str = "full_split",
    progress_callback: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    """
    分离音频的便捷函数

    Args:
        audio_path: 输入音频路径
        output_dir: 输出目录
        mode: 分离模式 (vocals, no_vocals, drums, bass, other, full_split)
        progress_callback: 进度回调

    Returns:
        分离结果字典
    """
    separator = get_separator()
    mode_enum = SeparationMode(mode)

    result = separator.separate(
        audio_path=audio_path,
        output_dir=output_dir,
        mode=mode_enum,
        progress_callback=progress_callback,
    )

    return {
        "vocals": result.vocals,
        "no_vocals": result.no_vocals,
        "drums": result.drums,
        "bass": result.bass,
        "other": result.other,
        "error": result.error,
    }
