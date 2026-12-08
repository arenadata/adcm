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

"""
Context that must be provided for parsing of objects and dynamic object parts.
Base on pydantic context for validator:
- Provide context to validate:
  https://pydantic.dev/docs/validation/latest/concepts/validators/#validation-context
- Update context:
  https://pydantic.dev/docs/validation/latest/examples/custom_validators/#validating-nested-model-fields

Note that it may be tricky to set/update it and provide for fields without values,
so test per case introduced, preffering model validators over field ones.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(slots=True)
class ConfigContext:
    # In future, the exact distinction may be of use (action-like -> action/wizard), but for now (non)object is enough.
    of: Literal["object", "action-like"]


@dataclass(slots=True)
class ParsingContext:
    config: ConfigContext
