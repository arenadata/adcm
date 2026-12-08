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

from collections.abc import Iterable
from typing import Literal, Protocol, TypeAlias, overload

from core.config import spec
from core.config._types import (
    CompareCandidateSource,
    Configuration,
    ConfigurationExtraInfo,
    ConfigurationWithInfo,
    Defaults,
    EncryptFunc,
    RelatedConfigs,
)
from core.types import (
    ActionDescriptor,
    ADCMCoreType,
    ADCMHostGroupType,
    ConfigHostGroupDesc,
    ConfigID,
    CoreObjectDescriptor,
    Descriptor,
    HostGroupDescriptor,
    ObjectID,
    PrototypeID,
)

# todo improve


class RepoError(Exception): ...


class NoConfigError(RepoError): ...


class ObjectWithoutConfigError(RepoError): ...


class ObjectDiscoveryError(RepoError): ...


ObjectOrGroup: TypeAlias = CoreObjectDescriptor | HostGroupDescriptor | Descriptor[Literal[ADCMHostGroupType.CONFIG]]


class ConfigRepoI(Protocol):
    # retrieve

    def get_config(self, owner: ObjectOrGroup) -> ConfigurationWithInfo: ...

    @overload
    def get_spec(
        self,
        owner: CoreObjectDescriptor | ActionDescriptor,
        *,
        defaults: Literal[False],
        only_for: Iterable[type[spec.p.SimpleParameter] | type[spec.p.ParameterGroup]] | None = None,
    ) -> spec.FullSpec: ...

    @overload
    def get_spec(
        self,
        owner: CoreObjectDescriptor | ActionDescriptor,
        *,
        defaults: EncryptFunc,
        only_for: Iterable[type[spec.p.SimpleParameter] | type[spec.p.ParameterGroup]] | None = None,
    ) -> tuple[spec.FullSpec, Defaults]: ...

    def get_spec(
        self,
        owner: CoreObjectDescriptor | ActionDescriptor,
        *,
        defaults: Literal[False] | EncryptFunc = False,
        only_for: Iterable[type[spec.p.SimpleParameter] | type[spec.p.ParameterGroup]] | None = None,
    ) -> spec.FullSpec | tuple[spec.FullSpec, Defaults]:
        """
        Retrieve specification for owner or action of this owner (owner-action relation may not be checked).
        If specification is missing, an error will be raised (except some cases, see `only_for`).

        Specifying `defautls` with encryption func will resolve defaults for specification.

        Specifying `only_for` allows to retrieve partial spec (with parameters/groups only matching ones specified),
        BUT it's not guaranteed that only them will be included
        (implementation may ignore that optimization for some or all types)
        AND specifying this argument as non empty iterable will silence object configuration missing error.
        """
        ...

    def find_configs_by_ids(self, ids: Iterable[ConfigID]) -> dict[ConfigID, Configuration]: ...

    @overload
    def find_specs_by_prototype_ids(
        self, ids: Iterable[PrototypeID], with_defaults: Literal[False], encrypt: None = None
    ) -> dict[PrototypeID, spec.FullSpec]: ...

    @overload
    def find_specs_by_prototype_ids(
        self, ids: Iterable[PrototypeID], with_defaults: Literal[True], encrypt: EncryptFunc
    ) -> dict[PrototypeID, tuple[spec.FullSpec, Defaults]]: ...

    def find_specs_by_prototype_ids(
        self, ids: Iterable[PrototypeID], with_defaults: bool, encrypt: EncryptFunc | None = None
    ) -> dict[PrototypeID, spec.FullSpec] | dict[PrototypeID, tuple[spec.FullSpec, Defaults]]: ...

    # todo: shouldn't be here, see service for more info
    def find_host_group_configurations(
        self, owner: CoreObjectDescriptor
    ) -> dict[HostGroupDescriptor, Configuration]: ...

    def retrieve_primary_configs(self, objects: dict[ADCMCoreType, set[ObjectID]]) -> list[RelatedConfigs]: ...

    def retrieve_configs_with_revision(
        self, objects: dict[ADCMCoreType, set[ObjectID]]
    ) -> dict[CoreObjectDescriptor, ConfigID]: ...

    def retrieve_compare_candidates(
        self, target: CoreObjectDescriptor | ConfigHostGroupDesc
    ) -> list[CompareCandidateSource]: ...

    # change

    def set_new_config_for_object(
        self, config: Configuration, config_extra_info: ConfigurationExtraInfo, owner: ObjectOrGroup
    ) -> ConfigID: ...
