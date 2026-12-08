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

from core.config import _files as files  # noqa
from core.config import _spec as spec  # noqa
from core.config import _names as names
from core.config import _operations as operations
from core.config import _pattern as pattern
from core.config import _yspec as yspec
from core.config._errors import DefaultFileMissingError, ConfigOperationError
from core.config._operations import decode_ansible_json_special_values
from core.config._config import (
    flat_to_nested,
    get_by_full_name,
    get_by_full_name_or_none,
    nested_to_flat,
    set_by_full_name,
    change_by_full_name,
    change_by_full_name_skip_missing,
)
from core.config._types import (
    Attributes,
    Change,
    ChangeType,
    ChangeRequest,
    CompareCandidate,
    CompareCandidateConfig,
    CompareCandidateSource,
    ConfigAttrs,
    ConfigCoreObjectWithPrototype,
    ConfigDict,
    ConfigFlatValues,
    ConfigOwner,
    FullDisplayName,
    HostGroupConfigOwner,
    ConfigValues,
    Configuration,
    ConfigurationWithInfo,
    RevisionDiff,
    Defaults,
    FlatConfiguration,
    ParameterFullName,
    ParameterLevelName,
    RelatedConfigs,
    EncryptFunc,
    DecryptFunc,
    ConfigurationExtraInfo,
)
from core.config import _secrets as secrets
from core.config._validate import PatternValidator, Validators, VariantValidator, Violations, MainConfigVariantResolver
from core.config._service import ConfigService, RevisionDiffSource, VariantValidators
from core.config._repo import ConfigRepoI, ObjectWithoutConfigError, NoConfigError, ObjectDiscoveryError

__all__ = [
    "Attributes",
    "Change",
    "ChangeRequest",
    "ChangeType",
    "ConfigAttrs",
    "ConfigCoreObjectWithPrototype",
    "ConfigDict",
    "ConfigFlatValues",
    "ConfigOperationError",
    "CompareCandidate",
    "CompareCandidateConfig",
    "CompareCandidateSource",
    "ConfigOwner",
    "ConfigRepoI",
    "ConfigService",
    "ConfigValues",
    "Configuration",
    "ConfigurationExtraInfo",
    "ConfigurationWithInfo",
    "DecryptFunc",
    "DefaultFileMissingError",
    "Defaults",
    "EncryptFunc",
    "FlatConfiguration",
    "FullDisplayName",
    "HostGroupConfigOwner",
    "MainConfigVariantResolver",
    "NoConfigError",
    "ObjectDiscoveryError",
    "ObjectWithoutConfigError",
    "ParameterFullName",
    "ParameterLevelName",
    "PatternValidator",
    "RelatedConfigs",
    "RevisionDiff",
    "RevisionDiffSource",
    "Validators",
    "VariantValidator",
    "VariantValidators",
    "Violations",
    "change_by_full_name",
    "change_by_full_name_skip_missing",
    "decode_ansible_json_special_values",
    "files",
    "flat_to_nested",
    "get_by_full_name",
    "get_by_full_name_or_none",
    "names",
    "nested_to_flat",
    "operations",
    "pattern",
    "secrets",
    "set_by_full_name",
    "spec",
    "yspec",
]
