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
from functools import reduce
from typing import Any
import re


def get_nested(source: dict, path: Iterable[str]) -> Any:
    return reduce(dict.__getitem__, path, source)


def delete_node_inplace(source: dict, path: Iterable[str]) -> dict:
    if not path:
        return source

    *group_path, node_name = path
    group = get_nested(source, group_path)
    group.pop(node_name)
    return source


def convert_keys_to_camel_case(value: Any) -> Any:
    if isinstance(value, dict):
        return {_to_camel_case(key): convert_keys_to_camel_case(item) for key, item in value.items()}

    if isinstance(value, list):
        return [convert_keys_to_camel_case(item) for item in value]

    return value


def _to_camel_case(value: str) -> str:
    first, *rest = value.split("_")
    return f"{first}{''.join(part.capitalize() for part in rest)}"


_NUMBER_SEQUENCE_RE = re.compile(r"([0-9]+)")


def natural_sort_key(value: Any) -> Any:
    """Return a sort key ordering digit sequences numerically (natural sort)."""
    if not isinstance(value, str):
        return value

    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in _NUMBER_SEQUENCE_RE.split(value))
