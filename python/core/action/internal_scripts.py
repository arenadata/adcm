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

"""Arguments of the `host_manage` and `host_group_manage` internal scripts.

Defined once and used in both places that validate them: bundle parsing
(`core.bundle._parsing`) and (re)validation of the arguments stored with an
execution plan (`core.action.types`). Since a `scripts_template` renders
arguments with the action configuration in scope, a mistyped key renders to an
empty string rather than failing, so every name is `min_length=1`: without
that, a typo would quietly mean "the current cluster".

Both scripts address ADCM objects with one vocabulary: `object` names the
owner of a host group the way `config_apply` names the object whose
configuration it writes, and a `source` entry names the hosts to act on.
Every rejection a combination of keys implies is expressed by the variant not
declaring the key, so an unsupported combination is a validation error rather
than a runtime one.
"""

from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypeVar

from pydantic import AfterValidator, ConfigDict, Field


class _NoExtraKeys:
    # an unknown key is a bundle mistake, not something to ignore: every rejection a
    # combination of keys implies is expressed by the variant not declaring the key
    __pydantic_config__ = ConfigDict(extra="forbid")


# names

NonEmptyName = Annotated[str, Field(min_length=1)]
OptionalName = Annotated[str | None, Field(min_length=1, default=None)]

HostGroupType = Literal["config_host_group", "action_host_group"]


@dataclass(slots=True, frozen=True)
class HcAclRule(_NoExtraKeys):
    component: str
    service: str
    action: Literal["add", "remove"]


# object addressing, the vocabulary `config_apply` uses for its targets


@dataclass(slots=True, frozen=True)
class ClusterObjectTarget(_NoExtraKeys):
    type: Literal["cluster"]


@dataclass(slots=True, frozen=True)
class ProviderObjectTarget(_NoExtraKeys):
    type: Literal["provider"]


@dataclass(slots=True, frozen=True)
class ServiceObjectTarget(_NoExtraKeys):
    type: Literal["service"]
    service_name: NonEmptyName


@dataclass(slots=True, frozen=True)
class ComponentObjectTarget(_NoExtraKeys):
    type: Literal["component"]
    service_name: NonEmptyName
    component_name: NonEmptyName


ObjectTarget = Annotated[
    ClusterObjectTarget | ProviderObjectTarget | ServiceObjectTarget | ComponentObjectTarget,
    Field(discriminator="type"),
]

# what an `action_host_group` may be owned by: never a provider, which the
# variant set not declaring one expresses structurally
ActionGroupObjectTarget = Annotated[
    ClusterObjectTarget | ServiceObjectTarget | ComponentObjectTarget,
    Field(discriminator="type"),
]


# `source` entries. A cluster-relative entry may name a foreign cluster;
# `host` and the group types may not, because a group only ever holds hosts of
# its owner's cluster and a host is named within the cluster the entry is
# resolved against.


@dataclass(slots=True, frozen=True)
class ClusterHostSource(_NoExtraKeys):
    type: Literal["cluster"]
    cluster_name: OptionalName = None


@dataclass(slots=True, frozen=True)
class ServiceHostSource(_NoExtraKeys):
    type: Literal["service"]
    service_name: NonEmptyName
    cluster_name: OptionalName = None


@dataclass(slots=True, frozen=True)
class ComponentHostSource(_NoExtraKeys):
    type: Literal["component"]
    service_name: NonEmptyName
    component_name: NonEmptyName
    cluster_name: OptionalName = None


@dataclass(slots=True, frozen=True)
class NamedHostSource(_NoExtraKeys):
    type: Literal["host"]
    host_name: NonEmptyName


@dataclass(slots=True, frozen=True)
class ConfigHostGroupSource(_NoExtraKeys):
    type: Literal["config_host_group"]
    name: NonEmptyName
    object: ObjectTarget


@dataclass(slots=True, frozen=True)
class ActionHostGroupSource(_NoExtraKeys):
    type: Literal["action_host_group"]
    name: NonEmptyName
    object: ObjectTarget


HostSource = Annotated[
    ClusterHostSource
    | ServiceHostSource
    | ComponentHostSource
    | NamedHostSource
    | ConfigHostGroupSource
    | ActionHostGroupSource,
    Field(discriminator="type"),
]


@dataclass(slots=True, frozen=True)
class TargetCluster(_NoExtraKeys):
    cluster_name: NonEmptyName


@dataclass(slots=True, frozen=True)
class HostGroupReference(_NoExtraKeys):
    name: NonEmptyName
    type: HostGroupType
    # owner of the group; the task owner when not given
    object: ObjectTarget | None = None


@dataclass(slots=True, frozen=True)
class HostGroupParameter(_NoExtraKeys):
    key: str
    value: Any


# `host_group_manage` entries. A configuration group and an action group
# accept different keys, which their variants declare; a removal names a group
# by its address alone, so everything else is refused as an unknown key.


@dataclass(slots=True, frozen=True)
class ConfigHostGroupEntry(_NoExtraKeys):
    type: Literal["config_host_group"]
    name: NonEmptyName
    object: ObjectTarget
    description: str | None = None
    # three states: absent leaves membership alone, a list replaces it, an empty list empties it
    hosts: list[NonEmptyName] | None = None
    parameters: list[HostGroupParameter] | None = None


@dataclass(slots=True, frozen=True)
class ActionHostGroupEntry(_NoExtraKeys):
    type: Literal["action_host_group"]
    name: NonEmptyName
    object: ActionGroupObjectTarget
    description: str | None = None
    hosts: list[NonEmptyName] | None = None


@dataclass(slots=True, frozen=True)
class HostGroupRemoval(_NoExtraKeys):
    name: NonEmptyName
    type: HostGroupType
    object: ObjectTarget


# validators


GroupEntryT = TypeVar("GroupEntryT", ConfigHostGroupEntry, ActionHostGroupEntry, HostGroupRemoval)


def ensure_unique_source_entries(source: list[HostSource]) -> list[HostSource]:
    seen = set()
    for entry in source:
        if entry in seen:
            message = f"Duplicate `source` entry: {entry}"
            raise ValueError(message)
        seen.add(entry)

    return source


def ensure_unique_group_addresses(entries: list[GroupEntryT]) -> list[GroupEntryT]:
    seen = set()
    for entry in entries:
        address = (entry.type, entry.name, entry.object)
        if address in seen:
            message = f'Duplicate {entry.type} "{entry.name}" of the same object in `groups`'
            raise ValueError(message)
        seen.add(address)

    return entries


# script params, discriminated so that each operation declares exactly the
# arguments it accepts

HostSourceSelection = Annotated[list[HostSource], Field(min_length=1), AfterValidator(ensure_unique_source_entries)]
HostGroupEntryList = Annotated[
    list[ConfigHostGroupEntry | ActionHostGroupEntry],
    Field(min_length=1),
    AfterValidator(ensure_unique_group_addresses),
]
HostGroupRemovalList = Annotated[
    list[HostGroupRemoval], Field(min_length=1), AfterValidator(ensure_unique_group_addresses)
]


@dataclass(slots=True, frozen=True)
class AddDuplicatesParams(_NoExtraKeys):
    operation: Literal["add_duplicates"]
    source: HostSourceSelection
    # where the duplicates are created; the current cluster when not given
    target: list[TargetCluster] | None = None
    # written to the task's mapping delta, not committed - `hc_apply` commits
    mapping_rules: list[HcAclRule] | None = None
    # membership only: every group must already exist
    groups: list[HostGroupReference] | None = None


@dataclass(slots=True, frozen=True)
class RemoveDuplicatesParams(_NoExtraKeys):
    operation: Literal["remove_duplicates"]
    source: HostSourceSelection


@dataclass(slots=True, frozen=True)
class AddToGroupsParams(_NoExtraKeys):
    operation: Literal["add_to_groups"]
    source: HostSourceSelection
    groups: Annotated[list[HostGroupReference], Field(min_length=1)]


HostManageScriptParams = Annotated[
    AddDuplicatesParams | RemoveDuplicatesParams | AddToGroupsParams,
    Field(discriminator="operation"),
]


@dataclass(slots=True, frozen=True)
class AddHostGroupsParams(_NoExtraKeys):
    operation: Literal["add"]
    groups: HostGroupEntryList


@dataclass(slots=True, frozen=True)
class RemoveHostGroupsParams(_NoExtraKeys):
    operation: Literal["remove"]
    groups: HostGroupRemovalList


HostGroupManageScriptParams = Annotated[
    AddHostGroupsParams | RemoveHostGroupsParams,
    Field(discriminator="operation"),
]
