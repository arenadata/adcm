# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from abc import ABC, abstractmethod
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Generic, Protocol, TypedDict, TypeVar

T = TypeVar("T")


class Collector(Protocol):
    def __call__(self) -> T:
        pass


class Storage(Generic[T], ABC):
    @abstractmethod
    def add(self, data: T) -> None:
        pass

    @abstractmethod
    def gather(self) -> Path:
        pass


class Sender(Generic[T], ABC):
    @abstractmethod
    def send(self, targets: Collection[T]) -> None:
        pass


class Encoder(Generic[T], ABC):
    @abstractmethod
    def encode(self, data: T) -> T:
        pass

    @abstractmethod
    def decode(self, data: T) -> T:
        pass


@dataclass(slots=True)
class ADCMStatisticsDTO:
    """ADCM instance information sent in the ``adcm`` block of the statistics JSON."""

    uuid: str
    version: str
    is_internal: bool
    is_celery_used: bool
    celery_workers_count: int | None
    is_vault_used: bool
    is_consul_used: bool


# Host Facts Section


class HostDeviceFacts(TypedDict):
    name: str
    removable: bool
    rotational: bool
    size: str
    description: str


class HostOSFacts(TypedDict):
    distribution: str
    version: str
    family: str


class HostFacts(TypedDict):
    """
    Hardware and OS facts collected for a host.

    cpu_vcores: Number of virtual CPU cores
    disk_size: Size of the primary block device in bytes
    os: Operating system facts
    ram: RAM in MiB as reported by Ansible facts
    ram_bytes: RAM in bytes
    devices: Block devices
    """

    cpu_vcores: int
    disk_size: int
    os: HostOSFacts
    ram: int | str
    ram_bytes: int
    devices: list[HostDeviceFacts]
