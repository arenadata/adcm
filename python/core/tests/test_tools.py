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

from unittest import TestCase

from unittest_parametrize import ParametrizedTestCase, param, parametrize

from core.tools import convert_keys_to_camel_case, delete_node_inplace


class TestConvertKeysToCamelCase(TestCase):
    def test_nested_dicts_and_lists(self) -> None:
        source = {
            "is_blocking": True,
            "cause": None,
            "reason": {
                "placeholder": [
                    {"cluster_id": 1, "service_id": 2},
                ]
            },
        }

        result = convert_keys_to_camel_case(value=source)

        self.assertEqual(
            result,
            {
                "isBlocking": True,
                "cause": None,
                "reason": {
                    "placeholder": [
                        {"clusterId": 1, "serviceId": 2},
                    ]
                },
            },
        )


class TestDeleteNodeInplace(ParametrizedTestCase, TestCase):
    @parametrize(
        ("source", "path", "expected"),
        (
            param({"x": 1, "y": 2}, [], {"x": 1, "y": 2}, id="empty_path"),
            param({"x": 1}, ["x"], {}, id="sole_node"),
            param({"x": 1, "y": 2}, ["x"], {"y": 2}, id="from_root"),
            param(
                {"x": 1, "y": {"i": {"y": "aaa", "x": {}}, "y": 8}},
                ["y", "i", "x"],
                {"x": 1, "y": {"i": {"y": "aaa"}, "y": 8}},
                id="from_nested",
            ),
        ),
    )
    def test_success(self, source: dict, path: list[str], expected: dict) -> None:
        result = delete_node_inplace(source, path)

        self.assertDictEqual(result, expected)
        self.assertIs(result, source)

    def test_fail_path_do_not_exist(self) -> None:
        with self.assertRaises(KeyError):
            delete_node_inplace({"x": 1}, ["y"])
