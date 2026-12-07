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

# NB: version sub-packages (`v_1_0`, `v_2_0`, `v_2_1` etc.) are deliberately NOT imported here.
# They are ~200ms of pydantic model building and are needed only when a bundle is actually parsed,
# while this package is on the import path of every process (Django settings -> core -> ...).
# Import them explicitly at the point of use: `from core.bundle._parsing import v_2_1`.

from core.bundle._contract_version import is_contract_version_supported
from core.bundle._parsing.restrictions import (
    check_adcm_min_version,
    extract_bundle_info,
    extract_parsing_meta,
    pick_suitable_parser,
)
from core.bundle._parsing.types import (
    ActionPropagate,
    BundleParser,
    BundleParsers,
    ParsingMeta,
    RootEntry,
    VersionTag,
)

__all__ = [
    "BundleParser",
    "BundleParsers",
    "ParsingMeta",
    "ActionPropagate",
    "RootEntry",
    "VersionTag",
    "check_adcm_min_version",
    "extract_bundle_info",
    "extract_parsing_meta",
    "is_contract_version_supported",
    "pick_suitable_parser",
]
