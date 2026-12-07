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

from core.config._errors import SecretsError
from core.config._secrets import AnsibleSecrets

SECRET = "some-secret"


class TestAnsibleSecrets(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.secrets = AnsibleSecrets(secret=SECRET)

    def test_decrypt_plain_value_returns_as_is(self) -> None:
        self.assertEqual(self.secrets.decrypt("plain text"), "plain text")

    def test_decrypt_corrupted_ciphertext_raises_secrets_error(self) -> None:
        # odd-length hex after the header fails on unhexlify
        corrupted = "$ANSIBLE_VAULT;1.1;AES256\n0"

        with self.assertRaises(SecretsError) as err:
            self.secrets.decrypt(corrupted)

        self.assertEqual(str(err.exception), "Failed to decrypt secret value")
