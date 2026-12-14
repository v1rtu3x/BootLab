"""Typed, local-only configuration for the STM32H755 CM7 bench."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)


class HilConfigError(ValueError):
    """Invalid or unavailable bench configuration."""


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


Seconds = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
ProbeSerial = Annotated[str, Field(pattern=r"^[0-9A-Fa-f]{24}$")]


class HilTimeouts(_Config):
    probe_connect: Seconds = 10
    flash_erase: Seconds = 60
    flash_write: Seconds = 120
    uart_boot_banner: Seconds = 15


class HilTools(_Config):
    st_flash: Path | None = None
    imgtool: Path | None = None

    @field_validator("st_flash", "imgtool")
    @classmethod
    def absolute_path(cls, value: Path | None) -> Path | None:
        if value is not None and not value.is_absolute():
            raise ValueError("tool paths must be absolute")
        return value

    def resolve(self, name: str) -> str:
        tool = {"st-flash": self.st_flash, "imgtool": self.imgtool}[name]
        resolved = shutil.which(name if tool is None else str(tool))
        if resolved is None:
            raise HilConfigError(f"required executable is unavailable: {name}")
        return str(Path(resolved).resolve())


class HilKeys(_Config):
    signing_dir: Path = Path("keys/hil/signing")
    evidence_dir: Path = Path("keys/hil/evidence")


class HilPartitions(_Config):
    """Absolute addresses and sizes for the sole supported board layout."""

    boot: tuple[int, int] = (0x08000000, 0x40000)
    slot0: tuple[int, int] = (0x08040000, 0x80000)
    slot1: tuple[int, int] = (0x08100000, 0x80000)
    scratch: tuple[int, int] = (0x08180000, 0x20000)

    @field_validator("boot", "slot0", "slot1", "scratch")
    @classmethod
    def match_firmware(
        cls, value: tuple[int, int], info: ValidationInfo
    ) -> tuple[int, int]:
        if value != cls.model_fields[info.field_name].default:
            raise ValueError("partition must match the pinned CM7 firmware layout")
        return value

    @property
    def slot0_image_limit(self) -> int:
        return self.slot0[1] - 3 * 0x20000


class HilBoardConfig(_Config):
    board_alias: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    serial_ports: tuple[Path, ...] = Field(min_length=1)
    probe_allowlist: tuple[ProbeSerial, ...] = Field(min_length=1)
    timeouts: HilTimeouts = Field(default_factory=HilTimeouts)
    tools: HilTools = Field(default_factory=HilTools)
    partitions: HilPartitions = Field(default_factory=HilPartitions)
    keys: HilKeys = Field(default_factory=HilKeys)

    @field_validator("serial_ports")
    @classmethod
    def device_paths(cls, values: tuple[Path, ...]) -> tuple[Path, ...]:
        if any(Path("/dev") not in p.parents or ".." in p.parts for p in values):
            raise ValueError("serial ports must be absolute paths under /dev")
        if len(set(values)) != len(values):
            raise ValueError("duplicate serial port")
        return values

    @field_validator("probe_allowlist")
    @classmethod
    def unique_probe_ids(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(value.upper() for value in values)
        if len(set(normalized)) != len(values):
            raise ValueError("duplicate probe ID")
        return normalized

    @classmethod
    def from_file(cls, path: Path) -> HilBoardConfig:
        try:
            data = yaml.safe_load(path.read_text())
        except (OSError, UnicodeError, yaml.YAMLError):
            raise HilConfigError("could not read local HIL configuration") from None
        try:
            return cls.model_validate(data)
        except ValidationError as exc:
            raise HilConfigError(str(exc)) from None
