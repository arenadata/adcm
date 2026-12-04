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

from dataclasses import dataclass, field
from functools import partial
from typing import Any, Literal, Protocol, TypeAlias

from core import config
from core.action.types import JobSpecV1, RunOptions
from core.bundle._types import BundleDefinitionKey, ContractVersionTag
from core.templates import Template


class GeneralObjectDescription(Protocol):
    type: str
    name: str
    version: str


# EXTERNAL SECTION START

ParameterKey: TypeAlias = tuple[config.ParameterLevelName, ...]


# copied from cm.legacy.services.config.spec for ADCM-6355
# should be removed later
@dataclass(slots=True)
class ConfigParamPlainSpec:
    # Identification
    key: ParameterKey
    type: str

    # Description
    display_name: str = ""
    description: str = ""

    # Properties
    required: bool = True
    # it feels wrong to set it to None, yet it's the "default" value
    group_customization: bool | None = None
    limits: dict = field(default_factory=dict)
    ui_options: dict = field(default_factory=dict)
    ansible_options: dict = field(default_factory=partial(dict, unsafe=False))

    # the problem is that here default is anything at all
    # yet after save-load to/from db it's str / None
    # => should be unified for both cases
    #    (IMO defaults should be stored separately)
    default: Any = None  # str

    @property
    def name(self) -> str:
        return self.key[-1]


@dataclass(slots=True)
class ConfigDefinition:
    parameters: dict[ParameterKey, ConfigParamPlainSpec]
    # values that were directly set as defaults by bundle developer
    default_values: dict[ParameterKey, Any]
    # detected from options like group customization
    # and active fields of groups
    default_attrs: dict[ParameterKey, Any]


# this action stuff may be reused in future repos for Action/Task/Script


@dataclass(slots=True)
class OnCompletion:
    set_state: str | None = None
    set_multi_state: list = field(default_factory=list)
    unset_multi_state: list = field(default_factory=list)


@dataclass(slots=True)
class ActionAvailability:
    states: Literal["any"] | list[str]
    multi_states: Literal["any"] | list[str]


@dataclass(slots=True)
class ActionDefinition:
    # Identification
    name: str

    # Details
    display_name: str = ""
    description: str = ""
    ui_options: dict = field(default_factory=dict)

    # Specifics
    is_host_action: bool = False
    venv: Literal["2.16", "2.21"] = "2.16"

    # Allowed operations
    # `allow_to_terminate` is deprecated and defaults to `True`
    allow_to_terminate: bool = True
    allow_for_action_host_group: bool = False
    allow_in_maintenance_mode: bool = False

    # For propagation in dynamic scripts
    run_options: RunOptions = field(default_factory=RunOptions)

    # Availability
    available_at: ActionAvailability = field(
        default_factory=lambda: ActionAvailability(states="any", multi_states="any")
    )
    unavailable_at: ActionAvailability = field(default_factory=lambda: ActionAvailability(states=[], multi_states=[]))

    # Task settings
    scripts: JobSpecV1 | None = None
    scripts_template: Template | None = None

    config: ConfigDefinition | None = None
    config_template: Template | None = None

    # `None` means `hc_acl` isn't declared at all, which is told apart from an empty declaration
    # (e.g. `hc_apply` requires `hc_acl` to be declared, yet empty one is enough).
    # NOTE: kept this way to not change existing behavior, whether such a distinction is required is yet to be decided.
    #       Storage doesn't tell them apart: both are saved as an empty list.
    hostcomponentmap: list | None = None
    wizard_template: Template | None = None

    # Task completion
    on_success: OnCompletion = field(default_factory=OnCompletion)
    on_fail: OnCompletion = field(default_factory=OnCompletion)


@dataclass(slots=True)
class VersionBound:
    value: str = ""
    is_strict: bool = False


@dataclass(slots=True)
class ImportDefinition:
    name: str
    is_required: bool = False
    is_multibind_allowed: bool = False
    min_version: VersionBound = field(default_factory=lambda: VersionBound(value="", is_strict=False))
    max_version: VersionBound = field(default_factory=lambda: VersionBound(value="", is_strict=False))
    default: list[str] | None = None


@dataclass(slots=True)
class UpgradeRestrictions:
    min_version: VersionBound = field(default_factory=lambda: VersionBound(value="", is_strict=False))
    max_version: VersionBound = field(default_factory=lambda: VersionBound(value="", is_strict=False))
    from_editions: list[str] = field(default_factory=partial(list, ("community",)))


@dataclass(slots=True)
class UpgradeDefinition:
    # Description
    name: str
    display_name: str = ""
    description: str = ""

    # Details
    # should be set, defaults are tricky
    restrictions: UpgradeRestrictions = field(default_factory=UpgradeRestrictions)
    # improve typing here, it should be similar/the same as with action
    # ;; also how is it calculated??
    state_available: str | list = field(default_factory=list)
    state_on_success: str = ""

    # Related objects
    action: ActionDefinition | None = None


@dataclass(slots=True)
class License:
    status: Literal["absent", "accepted", "unaccepted"] = "absent"
    # if no license, path expected to be None
    path: str | None = None
    # if no license, hash expected to be None
    hash: str | None = None


@dataclass(slots=True)
class PrototypeMetaInfo:
    contract_version: ContractVersionTag
    license: License


# EXTERNAL SECTION END
@dataclass(slots=True)
class Definition(GeneralObjectDescription):
    # Essentials
    type: str
    # how version is defined in component since it's non-nullable char field in db?
    version: str
    name: str

    # Details
    display_name: str = ""
    description: str = ""
    edition: str = "community"
    license: License = field(default_factory=partial(License))
    monitoring: Literal["active", "passive"] = "active"
    allow_maintenance_mode: bool = False
    config_group_customization: bool = False
    flag_autogeneration: dict = field(
        default_factory=lambda: {"enable_outdated_config": {"enabled": False, "ignore": []}}
    )

    # Dependencies
    required: bool = False
    requires: list[dict] = field(default_factory=list)
    constraint: list = field(default_factory=partial(list, (0, "+")))
    exports: list[str] = field(default_factory=list)
    imports: list[ImportDefinition] = field(default_factory=list)

    # Related Objects
    config: ConfigDefinition | None = None
    actions: list[ActionDefinition] = field(default_factory=list)
    upgrades: list[UpgradeDefinition] = field(default_factory=list)

    # Misc
    path: str = "."
    adcm_min_version: str | None = None
    venv: Literal["2.16", "2.21"] = "2.16"
    shared: bool = False


DefinitionsMap: TypeAlias = dict[BundleDefinitionKey, Definition]
